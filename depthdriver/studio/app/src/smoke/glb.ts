// MeshStage — the studio's one shared mesh renderer (issue #708,
// ported into the app as a unit at the Smoke step, SPA design §2.4).
//
// This is the old tree's glb.js carried across unchanged in
// behaviour: a minimal GLB viewer (no library) — triangles, node
// transforms, base color factor/texture, orbit and pinch — with ONE
// shared stage serving every mesh on the surface. Each viewer() is
// a lightweight stand-in holding no model data; the single
// canvas/context/program moves into the stand-in that claims it —
// opened, tapped, or scrolled into view — and claiming releases the
// previous model's buffers and parsed arrays. A surface can hold a
// hundred stand-ins; exactly one context and one loaded model ever
// exist. Frames are drawn when the model is claimed, moved or
// resized — never in a perpetual loop. Surfaces never create their
// own renderer or context: this module is the only door, which is
// what makes it the single-owner MeshStage the design names.

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  cls?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

const COMP: Record<number, typeof Int8Array | typeof Uint8Array | typeof Int16Array | typeof Uint16Array | typeof Uint32Array | typeof Float32Array> = {
  5120: Int8Array,
  5121: Uint8Array,
  5122: Int16Array,
  5123: Uint16Array,
  5125: Uint32Array,
  5126: Float32Array,
};
const SIZE: Record<string, number> = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 };
const NORM: Record<number, number> = { 5120: 127, 5121: 255, 5122: 32767, 5123: 65535 };

interface GlbJson {
  accessors: { bufferView?: number; byteOffset?: number; componentType: number; count: number; type: string; normalized?: boolean }[];
  bufferViews: { byteOffset?: number; byteLength: number; byteStride?: number }[];
  meshes?: { primitives: { mode?: number; attributes: Record<string, number>; indices?: number; material?: number }[] }[];
  nodes?: { mesh?: number; children?: number[]; matrix?: number[]; translation?: number[]; rotation?: number[]; scale?: number[] }[];
  scenes?: { nodes: number[] }[];
  scene?: number;
  materials?: { pbrMetallicRoughness?: { baseColorFactor?: number[]; baseColorTexture?: { index: number } } }[];
  textures?: { source?: number }[];
  images?: { bufferView?: number; mimeType?: string; uri?: string }[];
  extensionsRequired?: string[];
  asset?: { generator?: string };
}

function parseGlb(buf: ArrayBuffer): { json: GlbJson; bin: ArrayBuffer } {
  const dv = new DataView(buf);
  if (dv.getUint32(0, true) !== 0x46546c67) throw new Error("not a GLB file");
  let off = 12;
  let json: GlbJson | null = null;
  let bin: ArrayBuffer | null = null;
  while (off < buf.byteLength) {
    const len = dv.getUint32(off, true);
    const type = dv.getUint32(off + 4, true);
    const chunk = buf.slice(off + 8, off + 8 + len);
    if (type === 0x4e4f534a) json = JSON.parse(new TextDecoder().decode(chunk)) as GlbJson;
    else if (type === 0x004e4942) bin = chunk;
    off += 8 + len;
  }
  if (!json) throw new Error("GLB has no JSON chunk");
  return { json, bin: bin as ArrayBuffer };
}

interface AccessorData {
  data: Float32Array | Int8Array | Uint8Array | Int16Array | Uint16Array | Uint32Array;
  n: number;
  count: number;
}

function readAccessor(g: GlbJson, bin: ArrayBuffer, index: number): AccessorData {
  const acc = g.accessors[index]!;
  const n = SIZE[acc.type]!;
  const count = acc.count;
  const Arr = COMP[acc.componentType]!;
  if (acc.bufferView === undefined) return { data: new Float32Array(count * n), n, count };
  const bv = g.bufferViews[acc.bufferView]!;
  const base = (bv.byteOffset || 0) + (acc.byteOffset || 0);
  const stride = bv.byteStride || n * Arr.BYTES_PER_ELEMENT;
  // Fast path: a tightly packed, unnormalized accessor is a typed-array
  // view over the chunk — the old per-scalar DataView loop spent
  // seconds of main thread on a dense mesh before a frame could draw.
  if (!acc.normalized && stride === n * Arr.BYTES_PER_ELEMENT && base % Arr.BYTES_PER_ELEMENT === 0) {
    return { data: new Arr(bin, base, count * n), n, count };
  }
  const out = new Float32Array(count * n);
  const dv = new DataView(bin);
  const getters = {
    5120: "getInt8",
    5121: "getUint8",
    5122: "getInt16",
    5123: "getUint16",
    5125: "getUint32",
    5126: "getFloat32",
  } as const;
  const fn = getters[acc.componentType as keyof typeof getters]!;
  const scale = acc.normalized ? (NORM[acc.componentType] ?? 0) : 0;
  for (let i = 0; i < count; i++) {
    for (let k = 0; k < n; k++) {
      let v = dv[fn](base + i * stride + k * Arr.BYTES_PER_ELEMENT, true);
      if (scale) v = Math.max(v / scale, -1);
      out[i * n + k] = v;
    }
  }
  return { data: out, n, count };
}

function readIndices(g: GlbJson, bin: ArrayBuffer, index: number): Uint32Array {
  const acc = g.accessors[index]!;
  const bv = g.bufferViews[acc.bufferView as number]!;
  const Arr = COMP[acc.componentType]!;
  const off = (bv.byteOffset || 0) + (acc.byteOffset || 0);
  return Uint32Array.from(new Arr(bin.slice(off, off + acc.count * Arr.BYTES_PER_ELEMENT)) as ArrayLike<number>);
}

// 4x4 column-major helpers. A Mat4 is a fixed 16-tuple, so element
// reads are numbers, not maybe-undefined — the matrices are built
// whole, here, and never indexed out of range.
type Mat4 = [
  number, number, number, number, number, number, number, number,
  number, number, number, number, number, number, number, number,
];
const ident = (): Mat4 => [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
function mul(a: Mat4, b: Mat4): Mat4 {
  const o = new Array(16).fill(0) as number[];
  for (let c = 0; c < 4; c++)
    for (let r = 0; r < 4; r++)
      for (let k = 0; k < 4; k++) o[c * 4 + r] = (o[c * 4 + r] ?? 0) + a[k * 4 + r]! * b[c * 4 + k]!;
  return o as Mat4;
}
function trs(node: NonNullable<GlbJson["nodes"]>[number]): Mat4 {
  if (node.matrix) return node.matrix.slice() as Mat4;
  const [tx = 0, ty = 0, tz = 0] = node.translation || [];
  const [x = 0, y = 0, z = 0, w = 1] = node.rotation || [];
  const [sx = 1, sy = 1, sz = 1] = node.scale || [];
  return [
    (1 - 2 * (y * y + z * z)) * sx, (2 * (x * y + z * w)) * sx, (2 * (x * z - y * w)) * sx, 0,
    (2 * (x * y - z * w)) * sy, (1 - 2 * (x * x + z * z)) * sy, (2 * (y * z + x * w)) * sy, 0,
    (2 * (x * z + y * w)) * sz, (2 * (y * z - x * w)) * sz, (1 - 2 * (x * x + y * y)) * sz, 0,
    tx, ty, tz, 1,
  ];
}
function perspective(fovy: number, aspect: number, near: number, far: number): Mat4 {
  const f = 1 / Math.tan(fovy / 2);
  const nf = 1 / (near - far);
  return [f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (far + near) * nf, -1, 0, 0, 2 * far * near * nf, 0];
}
function lookAt(eye: number[], c: number[], up: number[]): Mat4 {
  const [ex = 0, ey = 0, ez = 0] = eye;
  const [cx = 0, cy = 0, cz = 0] = c;
  const [ux = 0, uy = 0, uz = 0] = up;
  let zx = ex - cx, zy = ey - cy, zz = ez - cz;
  let l = Math.hypot(zx, zy, zz); zx /= l; zy /= l; zz /= l;
  let xx = uy * zz - uz * zy, xy = uz * zx - ux * zz, xz = ux * zy - uy * zx;
  l = Math.hypot(xx, xy, xz); xx /= l; xy /= l; xz /= l;
  const yx = zy * xz - zz * xy, yy = zz * xx - zx * xz, yz = zx * xy - zy * xx;
  return [xx, yx, zx, 0, xy, yy, zy, 0, xz, yz, zz, 0,
    -(xx * ex + xy * ey + xz * ez), -(yx * ex + yy * ey + yz * ez), -(zx * ex + zy * ey + zz * ez), 1];
}

async function loadImage(g: GlbJson, bin: ArrayBuffer, texIndex: number): Promise<ImageBitmap | null> {
  const tex = g.textures && g.textures[texIndex];
  if (!tex || tex.source === undefined) return null;
  const img = (g.images || [])[tex.source];
  if (!img) return null;
  let blob: Blob;
  if (img.bufferView !== undefined) {
    const bv = g.bufferViews[img.bufferView]!;
    blob = new Blob([bin.slice(bv.byteOffset || 0, (bv.byteOffset || 0) + bv.byteLength)], {
      type: img.mimeType || "image/png",
    });
  } else if (img.uri && img.uri.startsWith("data:")) {
    blob = await (await fetch(img.uri)).blob();
  } else return null;
  return createImageBitmap(blob, { imageOrientation: "none" });
}

interface SceneItem {
  P: Float32Array;
  N: Float32Array;
  UV: Float32Array | Int8Array | Uint8Array | Int16Array | Uint16Array | Uint32Array | null;
  C: Float32Array | null;
  idx: Uint32Array;
  color: number[];
  image: ImageBitmap | null;
}

// Flatten the default scene into draw items with world-space positions and normals.
async function buildScene(buf: ArrayBuffer): Promise<{ items: SceneItem[]; generator: string }> {
  const { json: g, bin } = parseGlb(buf);
  const used = (g.extensionsRequired || []).filter((e) => /draco|meshopt|quantiz/i.test(e));
  if (used.length) throw new Error("compressed GLB (" + used.join(", ") + ") is not supported by this viewer");
  const items: SceneItem[] = [];
  const addPrim = async (
    prim: NonNullable<GlbJson["meshes"]>[number]["primitives"][number],
    m: Mat4,
  ): Promise<void> => {
    if (prim.mode !== undefined && prim.mode !== 4) return;
    const pos = readAccessor(g, bin, prim.attributes.POSITION!);
    const nrm = prim.attributes.NORMAL !== undefined ? readAccessor(g, bin, prim.attributes.NORMAL) : null;
    const uv = prim.attributes.TEXCOORD_0 !== undefined ? readAccessor(g, bin, prim.attributes.TEXCOORD_0) : null;
    const col = prim.attributes.COLOR_0 !== undefined ? readAccessor(g, bin, prim.attributes.COLOR_0) : null;
    const idx = prim.indices !== undefined
      ? readIndices(g, bin, prim.indices)
      : Uint32Array.from({ length: pos.count }, (_, i) => i);
    const P = new Float32Array(pos.count * 3);
    const N = new Float32Array(pos.count * 3);
    // The loops below index by the accessors' own counts — every
    // read is in range by construction, which the assertions record.
    for (let i = 0; i < pos.count; i++) {
      const x = pos.data[i * 3]!, y = pos.data[i * 3 + 1]!, z = pos.data[i * 3 + 2]!;
      P[i * 3] = m[0] * x + m[4] * y + m[8] * z + m[12];
      P[i * 3 + 1] = m[1] * x + m[5] * y + m[9] * z + m[13];
      P[i * 3 + 2] = m[2] * x + m[6] * y + m[10] * z + m[14];
      if (nrm) {
        const a = nrm.data[i * 3]!, b = nrm.data[i * 3 + 1]!, c = nrm.data[i * 3 + 2]!;
        const nx = m[0] * a + m[4] * b + m[8] * c, ny = m[1] * a + m[5] * b + m[9] * c, nz = m[2] * a + m[6] * b + m[10] * c;
        const l = Math.hypot(nx, ny, nz) || 1;
        N[i * 3] = nx / l; N[i * 3 + 1] = ny / l; N[i * 3 + 2] = nz / l;
      }
    }
    if (!nrm) {
      for (let t = 0; t < idx.length; t += 3) {
        const [a, b, c] = [idx[t]! * 3, idx[t + 1]! * 3, idx[t + 2]! * 3];
        const ux = P[b]! - P[a]!, uy = P[b + 1]! - P[a + 1]!, uz = P[b + 2]! - P[a + 2]!;
        const vx = P[c]! - P[a]!, vy = P[c + 1]! - P[a + 1]!, vz = P[c + 2]! - P[a + 2]!;
        const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
        for (const k of [a, b, c]) { N[k] = N[k]! + nx; N[k + 1] = N[k + 1]! + ny; N[k + 2] = N[k + 2]! + nz; }
      }
      for (let i = 0; i < N.length; i += 3) {
        const l = Math.hypot(N[i]!, N[i + 1]!, N[i + 2]!) || 1;
        N[i] = N[i]! / l; N[i + 1] = N[i + 1]! / l; N[i + 2] = N[i + 2]! / l;
      }
    }
    const mat = prim.material !== undefined && g.materials ? g.materials[prim.material] ?? {} : {};
    const pbr = mat.pbrMetallicRoughness || {};
    const image = pbr.baseColorTexture
      ? await loadImage(g, bin, pbr.baseColorTexture.index).catch(() => null)
      : null;
    let C: Float32Array | null = null;
    if (col) {
      C = new Float32Array(pos.count * 4);
      for (let i = 0; i < pos.count; i++)
        for (let k = 0; k < 4; k++) C[i * 4 + k] = k < col.n ? col.data[i * col.n + k]! : 1;
    }
    items.push({
      P, N,
      UV: uv ? uv.data : null,
      C, idx,
      color: pbr.baseColorFactor || [0.8, 0.8, 0.8, 1],
      image,
    });
  };
  const scene = g.scenes?.[g.scene || 0] ?? { nodes: (g.nodes || []).map((_, i) => i) };
  const walk = async (ni: number, parent: Mat4): Promise<void> => {
    const node = (g.nodes || [])[ni];
    if (!node) return;
    const m = mul(parent, trs(node));
    if (node.mesh !== undefined && g.meshes) {
      for (const prim of g.meshes[node.mesh]?.primitives ?? []) await addPrim(prim, m);
    }
    for (const c of node.children || []) await walk(c, m);
  };
  for (const ni of scene.nodes || []) await walk(ni, ident());
  if (!items.length && !(g.nodes && g.nodes.length)) {
    // No scene graph at all (DepthDriver's own GLB writer makes these):
    // draw every mesh in the file, untransformed — the same reading
    // depthdriver.mesh.glb.load gives such a file.
    for (const mesh of g.meshes || []) {
      for (const prim of mesh.primitives) await addPrim(prim, ident());
    }
  }
  if (!items.length) throw new Error("GLB has no triangle mesh");
  return { items, generator: (g.asset && g.asset.generator) || "" };
}

const VS = `attribute vec3 aP; attribute vec3 aN; attribute vec2 aUV; attribute vec4 aC;
uniform mat4 uMVP; varying vec3 vN; varying vec2 vUV; varying vec4 vC;
void main(){ vN=aN; vUV=aUV; vC=aC; gl_Position=uMVP*vec4(aP,1.0); }`;
const FS = `precision mediump float; varying vec3 vN; varying vec2 vUV; varying vec4 vC;
uniform vec4 uColor; uniform sampler2D uTex; uniform float uHasTex; uniform float uLit; uniform vec3 uLight;
void main(){ vec4 base=uColor*vC; if(uHasTex>0.5) base*=texture2D(uTex,vUV);
 vec3 n=normalize(vN); float d=max(dot(n,normalize(uLight)),0.0); float hemi=0.5+0.5*n.y;
 vec3 c = uLit>0.5 ? base.rgb*(0.35+0.25*hemi+0.6*d) : base.rgb; gl_FragColor=vec4(c,1.0); }`;

// ---- the shared stage ------------------------------------------------------
// One canvas, one context, one program for the whole surface. The
// stage's cluster (canvas + hud + chips) is a single DOM node that
// moves into whichever stand-in currently holds it; every other
// stand-in shows its face. A stand-in's angle and lit choice are kept
// on the stand-in itself, so swapping away and back restores the view
// a person left.

interface MeshView {
  yaw: number;
  pitch: number;
  dist: number;
  lit: boolean;
}

interface MeshHandle {
  url: string;
  onStats: ((stats: string) => void) | null;
  face: HTMLDivElement;
  stats: string;
  view: MeshView | null;
}

interface DrawItem {
  p: WebGLBuffer | null;
  n: WebGLBuffer | null;
  uv: WebGLBuffer | null;
  c: WebGLBuffer | null;
  i: WebGLBuffer | null;
  tex: WebGLTexture | null;
  color: number[];
  count: number;
  type: number;
}

interface Stage {
  cluster: HTMLDivElement | null;
  canvas: HTMLCanvasElement | null;
  hud: HTMLDivElement | null;
  litBtn: HTMLButtonElement | null;
  gl: WebGLRenderingContext | null;
  prog: WebGLProgram | null;
  A: { P: number; N: number; UV: number; C: number } | null;
  loc: ((n: string) => WebGLUniformLocation | null) | null;
  u32: boolean;
  failed: string;
  owner: HTMLElement | null;
  url: string;
  draws: DrawItem[];
  center: number[];
  radius: number;
  view: MeshView | null;
  token: number;
  stats: string;
}

const stage: Stage = {
  cluster: null, canvas: null, hud: null, litBtn: null, gl: null, prog: null, A: null, loc: null,
  u32: false, failed: "", owner: null, url: "", draws: [], center: [0, 0, 0],
  radius: 1, view: null, token: 0, stats: "",
};
const freshView = (): MeshView => ({ yaw: 0.6, pitch: 0.15, dist: 3, lit: true });
const fetches = new Map<string, Promise<ArrayBuffer>>(); // url -> fetch, last few only

function meshOf(elm: HTMLElement): MeshHandle {
  return (elm as HTMLElement & { _mesh: MeshHandle })._mesh;
}

function fetchBuf(url: string): Promise<ArrayBuffer> {
  const held = fetches.get(url);
  if (held) return held;
  const p = (async () => {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.arrayBuffer();
  })();
  fetches.set(url, p);
  if (fetches.size > 3) fetches.delete(fetches.keys().next().value as string);
  p.catch(() => {
    if (fetches.get(url) === p) fetches.delete(url);
  });
  return p;
}

function ensureStage(): void {
  if (stage.cluster || stage.failed) return;
  const canvas = el("canvas");
  const hud = el("div", "hud", "Loading mesh...");
  const litBtn = el("button", "chip", "Lit");
  litBtn.addEventListener("click", () => {
    if (stage.view) {
      stage.view.lit = !stage.view.lit;
      litBtn.textContent = stage.view.lit ? "Lit" : "Flat";
      drawStage();
    }
  });
  const resetBtn = el("button", "chip", "Reset");
  resetBtn.addEventListener("click", () => {
    resetStageView();
    drawStage();
  });
  const hudR = el("div", "hud-r");
  hudR.append(litBtn, resetBtn);
  const cluster = el("div", "stage");
  cluster.append(canvas, hud, hudR);
  const gl = canvas.getContext("webgl", { antialias: true });
  if (!gl) {
    stage.failed = "WebGL is not available in this browser.";
    return;
  }
  const sh = (type: number, src: string): WebGLShader | null => {
    const s = gl.createShader(type);
    if (!s) return null;
    gl.shaderSource(s, src);
    gl.compileShader(s);
    return s;
  };
  const prog = gl.createProgram();
  if (!prog) {
    stage.failed = "WebGL is not available in this browser.";
    return;
  }
  gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS) as WebGLShader);
  gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS) as WebGLShader);
  gl.linkProgram(prog);
  Object.assign(stage, {
    cluster, canvas, hud, gl, prog, litBtn,
    u32: !!gl.getExtension("OES_element_index_uint"),
    A: {
      P: gl.getAttribLocation(prog, "aP"),
      N: gl.getAttribLocation(prog, "aN"),
      UV: gl.getAttribLocation(prog, "aUV"),
      C: gl.getAttribLocation(prog, "aC"),
    },
    loc: (n: string) => gl.getUniformLocation(prog, n),
  });

  // Orbit with one finger, pinch or wheel to zoom — on the one canvas.
  const pts = new Map<number, [number, number]>();
  let pinch = 0;
  canvas.addEventListener("pointerdown", (e) => {
    canvas.setPointerCapture(e.pointerId);
    pts.set(e.pointerId, [e.clientX, e.clientY]);
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!pts.has(e.pointerId) || !stage.view) return;
    const [px, py] = pts.get(e.pointerId) as [number, number];
    pts.set(e.pointerId, [e.clientX, e.clientY]);
    if (pts.size === 1) {
      stage.view.yaw -= (e.clientX - px) * 0.01;
      stage.view.pitch = Math.max(-1.5, Math.min(1.5, stage.view.pitch + (e.clientY - py) * 0.01));
    } else if (pts.size === 2) {
      const [a, b] = [...pts.values()];
      if (a && b) {
        const d = Math.hypot(a[0]! - b[0]!, a[1]! - b[1]!);
        if (pinch) stage.view.dist = Math.max(stage.radius * 0.3, Math.min(stage.radius * 10, (stage.view.dist * pinch) / d));
        pinch = d;
      }
    }
    drawStage();
  });
  const up = (e: PointerEvent): void => {
    pts.delete(e.pointerId);
    if (pts.size < 2) pinch = 0;
  };
  canvas.addEventListener("pointerup", up);
  canvas.addEventListener("pointercancel", up);
  canvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      if (stage.view) {
        stage.view.dist = Math.max(stage.radius * 0.3, Math.min(stage.radius * 10, stage.view.dist * (e.deltaY > 0 ? 1.1 : 0.9)));
        drawStage();
      }
    },
    { passive: false },
  );
  canvas.addEventListener("dblclick", () => {
    resetStageView();
    drawStage();
  });
  new ResizeObserver(() => drawStage()).observe(cluster);
}

function resetStageView(): void {
  if (!stage.view) stage.view = freshView();
  stage.view.yaw = 0.6;
  stage.view.pitch = 0.15;
  stage.view.dist = stage.radius * 2.6;
}

function freeModel(): void {
  const gl = stage.gl;
  if (gl)
    for (const d of stage.draws) {
      for (const b of [d.p, d.n, d.uv, d.c, d.i]) if (b) gl.deleteBuffer(b);
      if (d.tex) gl.deleteTexture(d.tex);
    }
  stage.draws = [];
  stage.url = "";
  stage.stats = "";
}

function drawStage(): void {
  const gl = stage.gl;
  const canvas = stage.canvas;
  if (!gl || !canvas || !stage.draws.length || !stage.view || !canvas.isConnected) return;
  const ratio = Math.min(window.devicePixelRatio || 1, 2);
  const w = Math.round(canvas.clientWidth * ratio);
  const hgt = Math.round(canvas.clientHeight * ratio);
  if (!w || !hgt) return;
  if (canvas.width !== w || canvas.height !== hgt) {
    canvas.width = w;
    canvas.height = hgt;
  }
  const view = stage.view;
  const center = stage.center;
  const radius = stage.radius;
  const [ccx = 0, ccy = 0, ccz = 0] = center;
  gl.viewport(0, 0, w, hgt);
  gl.clearColor(0.06, 0.05, 0.075, 1);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  gl.enable(gl.DEPTH_TEST);
  gl.useProgram(stage.prog);
  const ex = ccx + view.dist * Math.cos(view.pitch) * Math.sin(view.yaw);
  const ey = ccy + view.dist * Math.sin(view.pitch);
  const ez = ccz + view.dist * Math.cos(view.pitch) * Math.cos(view.yaw);
  const eye = [ex, ey, ez];
  const mvp = mul(perspective(0.8, w / Math.max(1, hgt), radius * 0.01, radius * 20), lookAt(eye, center, [0, 1, 0]));
  gl.uniformMatrix4fv((stage.loc as (n: string) => WebGLUniformLocation | null)("uMVP"), false, new Float32Array(mvp));
  gl.uniform1f((stage.loc as (n: string) => WebGLUniformLocation | null)("uLit"), view.lit ? 1 : 0);
  gl.uniform3f(
    (stage.loc as (n: string) => WebGLUniformLocation | null)("uLight"),
    ex - ccx + radius,
    ey - ccy + radius * 2,
    ez - ccz,
  );
  const A = stage.A as { P: number; N: number; UV: number; C: number };
  for (const d of stage.draws) {
    const bind = (a: number, buf: WebGLBuffer | null, n: number): void => {
      if (a < 0) return;
      if (buf) {
        gl.bindBuffer(gl.ARRAY_BUFFER, buf);
        gl.enableVertexAttribArray(a);
        gl.vertexAttribPointer(a, n, gl.FLOAT, false, 0, 0);
      } else gl.disableVertexAttribArray(a);
    };
    bind(A.P, d.p, 3);
    bind(A.N, d.n, 3);
    bind(A.UV, d.uv, 2);
    bind(A.C, d.c, 4);
    if (!d.uv && A.UV >= 0) gl.vertexAttrib2f(A.UV, 0, 0);
    if (!d.c && A.C >= 0) gl.vertexAttrib4f(A.C, 1, 1, 1, 1);
    gl.uniform4fv((stage.loc as (n: string) => WebGLUniformLocation | null)("uColor"), d.color);
    gl.uniform1f((stage.loc as (n: string) => WebGLUniformLocation | null)("uHasTex"), d.tex ? 1 : 0);
    if (d.tex) {
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, d.tex);
      gl.uniform1i((stage.loc as (n: string) => WebGLUniformLocation | null)("uTex"), 0);
    }
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, d.i);
    gl.drawElements(gl.TRIANGLES, d.count, d.type, 0);
  }
}

async function loadIntoStage(elm: HTMLElement): Promise<void> {
  const gl = stage.gl as WebGLRenderingContext;
  const token = ++stage.token;
  const url = meshOf(elm).url;
  if (stage.hud) stage.hud.textContent = "Loading mesh...";
  try {
    const { items, generator } = await buildScene(await fetchBuf(url));
    if (token !== stage.token || stage.owner !== elm) return; // superseded while loading
    const min: [number, number, number] = [Infinity, Infinity, Infinity];
    const max: [number, number, number] = [-Infinity, -Infinity, -Infinity];
    let verts = 0;
    let tris = 0;
    for (const it of items) {
      for (let i = 0; i < it.P.length; i += 3)
        for (let k = 0; k < 3; k++) {
          const k3 = k as 0 | 1 | 2;
          min[k3] = Math.min(min[k3], it.P[i + k]!);
          max[k3] = Math.max(max[k3], it.P[i + k]!);
        }
      verts += it.P.length / 3;
      tris += it.idx.length / 3;
      const buf = (data: ArrayBufferView<ArrayBufferLike> | ArrayBuffer, target: number = gl.ARRAY_BUFFER): WebGLBuffer | null => {
        const b = gl.createBuffer();
        gl.bindBuffer(target, b);
        // The arrays handed here are built fresh over real
        // ArrayBuffers by buildScene; the lib types want that said.
        gl.bufferData(target, data as ArrayBufferView<ArrayBuffer>, gl.STATIC_DRAW);
        return b;
      };
      const big = it.P.length / 3 > 65535;
      if (big && !stage.u32) throw new Error("mesh needs 32-bit indices, which this browser lacks");
      const d: DrawItem = {
        p: buf(it.P), n: buf(it.N), uv: it.UV ? buf(it.UV) : null, c: it.C ? buf(it.C) : null,
        color: it.color, count: it.idx.length,
        i: buf(big ? it.idx : Uint16Array.from(it.idx), gl.ELEMENT_ARRAY_BUFFER),
        type: big ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT, tex: null,
      };
      if (it.image) {
        d.tex = gl.createTexture();
        gl.bindTexture(gl.TEXTURE_2D, d.tex);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, it.image);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      }
      stage.draws.push(d);
    }
    stage.center = [0, 1, 2].map((k) => (min[k as 0 | 1 | 2] + max[k as 0 | 1 | 2]) / 2);
    stage.radius = Math.max(1e-3, Math.hypot(max[0] - min[0], max[1] - min[1], max[2] - min[2]) / 2);
    stage.url = url;
    const handle = meshOf(elm);
    if (!handle.view) {
      handle.view = freshView();
      handle.view.dist = stage.radius * 2.6;
    }
    stage.view = handle.view;
    if (stage.litBtn) stage.litBtn.textContent = stage.view.lit ? "Lit" : "Flat";
    const stats =
      `${verts.toLocaleString()} verts - ${tris.toLocaleString()} tris - height ${(max[1] - min[1]).toFixed(3)}` +
      (/SIMULATED/.test(generator) ? " - SIMULATED" : "");
    stage.stats = stats;
    handle.stats = stats;
    if (handle.onStats) handle.onStats(stats);
    if (stage.hud) stage.hud.textContent = "";
    elm.dataset.loaded = "1";
    drawStage();
  } catch (e) {
    if (token !== stage.token || stage.owner !== elm) return;
    if (stage.hud) stage.hud.textContent = "Could not show this mesh: " + (e as Error).message;
    elm.dataset.error = (e as Error).message;
  }
}

function claim(elm: HTMLElement): void {
  ensureStage();
  if (stage.failed) {
    meshOf(elm).face.textContent = stage.failed;
    return;
  }
  if (stage.owner === elm) {
    drawStage();
    return;
  }
  // An owner the surface has since re-rendered away can never release
  // the stage itself — its element is disconnected and the observer
  // has stopped reporting it. Drop its model where it stands, or
  // every stand-in would wait on a ghost forever.
  if (stage.owner && !stage.owner.isConnected) {
    stage.owner = null;
    stage.view = null;
    stage.token++;
    freeModel();
    if (stage.cluster && stage.cluster.parentNode) stage.cluster.remove();
  }
  releaseStage(false);
  stage.owner = elm;
  const handle = meshOf(elm);
  handle.face.style.display = "none";
  elm.append(stage.cluster as HTMLDivElement);
  if (stage.url && stage.url === handle.url && stage.draws.length) {
    if (!handle.view) {
      handle.view = freshView();
      handle.view.dist = stage.radius * 2.6;
    }
    stage.view = handle.view;
    if (stage.litBtn) stage.litBtn.textContent = stage.view.lit ? "Lit" : "Flat";
    if (!handle.stats && stage.stats) {
      handle.stats = stage.stats;
      if (handle.onStats) handle.onStats(stage.stats);
    }
    elm.dataset.loaded = "1";
    drawStage();
  } else {
    freeModel();
    stage.view = handle.view || null;
    void loadIntoStage(elm);
  }
}

// The stand-ins currently in view, most recently arrived last. When
// the stage frees up it is offered to the one a person is looking at
// now — without this, a stand-in that scrolled in while the stage was
// owned would wait forever: the observer only speaks on changes.
const inView = new Set<HTMLElement>();

function offerStage(): void {
  if (stage.owner || stage.failed) return;
  for (const elm of [...inView].reverse()) {
    if (elm.isConnected && meshOf(elm)) {
      claim(elm);
      return;
    }
  }
}

function releaseStage(offer = true): void {
  const elm = stage.owner;
  if (!elm) return;
  const handle = meshOf(elm);
  if (stage.view) handle.view = stage.view;
  stage.owner = null;
  stage.view = null;
  stage.token++; // a load still in flight for the old owner is stale now
  freeModel();
  if (stage.cluster && stage.cluster.parentNode) stage.cluster.remove();
  handle.face.style.display = "";
  handle.face.textContent = handle.stats
    ? handle.stats + " — tap to look again"
    : "Tap to look at the mesh";
  if (offer) offerStage();
}

const visibility = new IntersectionObserver(
  (entries) => {
    for (const en of entries) {
      const elm = en.target as HTMLElement;
      if (en.isIntersecting) {
        inView.delete(elm);
        inView.add(elm);
        // A stand-in claims the stage when it scrolls into view and the
        // stage is free, or is already its own — never by stealing it
        // from another mesh a person is looking at; a tap claims then.
        // A disconnected owner counts as free (see claim).
        if (!stage.owner || !stage.owner.isConnected || stage.owner === elm) claim(elm);
      } else {
        inView.delete(elm);
        if (stage.owner === elm) releaseStage();
      }
    }
  },
  { threshold: 0.05 },
);

// The viewer shows the model and nothing else: its measurements (verts, tris,
// height) are reported through onStats so the surface can keep them in
// Details, off the artwork. The element itself is a stand-in: until it
// holds the shared stage it is a labelled face, and it holds no model data.
export function viewer(url: string, onStats?: (stats: string) => void): HTMLDivElement {
  const face = el("div", "viewer-face", "Tap to look at the mesh");
  const elm = el("div", "viewer");
  elm.append(face);
  (elm as unknown as HTMLElement & { _mesh: MeshHandle })._mesh = {
    url,
    onStats: onStats || null,
    face,
    stats: "",
    view: null,
  };
  face.addEventListener("click", () => claim(elm));
  elm.addEventListener(
    "pointerdown",
    () => {
      if (stage.owner !== elm) claim(elm);
    },
    true,
  );
  visibility.observe(elm);
  return elm;
}

// Opening a mesh's fold is the clearest "show me this one" there is:
// the surface calls this when a fold opens, and the stage moves to
// the fold's stand-in even if another mesh is still on screen — a
// scroll past never opens a fold, so nothing is stolen by passing
// traffic.
export function present(elm: HTMLElement | null): void {
  if (elm && meshOf(elm)) claim(elm);
}

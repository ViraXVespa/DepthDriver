# How DepthDriver Works

DepthDriver is an agent-native operations layer for media production, and it hangs together around one centre: the subject store — one record per subject, carrying its features, style lock, references, and approval state. Everything else is a way of working on that store or a way of proving the work: agents reach it through the MCP surface, humans and scripts through the CLI, and the human who stays in charge reviews and approves through the Studio. The imaging toolkit and the two generation routes produce new work into the store, smoke checks the whole pipeline and records the verdicts, and export carries approved work out into game projects — while brand, golden sets and benchmarks, and health marks stand behind the rest, keeping each project's identity stated, its generation setups measured, and its broken pieces named.

**[The subject store](how/subject-store.md)** — The centre. One record per subject — features, style lock, references, approval state — stored in the project repo, so a subject stays the same subject across every image and video made from it.

**[The MCP server](how/mcp.md)** — The agent surface: the tool surface an agent calls directly instead of improvising scripts. It fronts the store, imaging, smoke, and generation for agent callers.

**[The CLI](how/cli.md)** — The command-line surface over the same operations, for humans and scripts. Its named tool families — `dd img`, `dd clip`, `dd mesh`, `dd brand` — are the sibling faces of what the MCP surface offers agents.

**[The Studio](how/studio.md)** — The human's surface over the same store: plain-words, phone-first review — look at the work, approve it, leave marks, answer "Did that work?" It also hosts the benchmark and smoke review views.

**[The imaging toolkit & ops](how/imaging.md)** — Deterministic image operations — crop, trim, stack, key, tiles, Wang masks, OCR check — callable as tools, and as named pipeline steps the generation routes compose into recipes.

**[Generation backends — the two routes](how/generation.md)** — The pipeline takes its work by two routes: your agent driving it with its own tools, a route proved in daily production; or DepthDriver's local AI generating on your own GPU through saved workflows, whose results are the arriving proof, not the premise. Both write into the subject store.

**[Smoke](how/smoke.md)** — The verification system: case-based, end-to-end checks of the pipeline with recorded verdicts. Its verdicts are the proof the front-door claims cite.

**[Clip, video & audio](how/clip.md)** — Video assembly and export, audio ingest, transcription and diarization, and dialogue records. Story scenes are authored as records in the store, and `dd clip` is this system's CLI face.

**[Mesh / 3D](how/mesh.md)** — Picture-to-3D, refine, and proportion checks. It has its own CLI face in `dd mesh`, and it feeds the Godot export path.

**[Export](how/export.md)** — How approved work leaves: packed into a game repo, Godot first. Its contract with the consuming repo is the build list in that repo, with a CI staleness check.

**[The brand system](how/brand.md)** — A project's brand declaration — palette and type — derived into lockups and checked. The system stands in this repo; a declaration itself is per-project data.

**[Golden & benchmarks](how/golden.md)** — Scored model and workflow setups, and golden-set comparisons. This is how the generation backends are measured; the results surface in the Studio.

**[Health marks & telemetry](how/health.md)** — Every model and workflow marked Working, Broken, or Untested, with run telemetry kept. This is the machinery behind "it tells you what's broken": the marks are read by the Studio and by the claims checks that keep the front door honest.

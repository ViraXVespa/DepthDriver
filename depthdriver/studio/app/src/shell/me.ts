// Your name — the one written on the marks, notes and reports you leave.
// It lives in the PC's host file ([me] name), shared with the CLI and the
// MCP server; /info carries it as `me`. When it is empty, the first action
// in a session that would record something asks for it in a sheet, instead
// of the record silently carrying no name (issue #577). Saving writes it
// through POST /me (the host file's shared writer); "Not now" goes ahead
// unnamed — the record then says "no name" where the byline goes — and
// the studio does not ask again this session.
//
// The legacy studio's me.js is this module's prior art; the #2477
// cutover missed its re-expression and #2516 restores it in the app's
// own shape: the sheet is a React surface the shell mounts (NameSheet),
// driven through this module's session state the way the legacy sheet
// was driven through the module's `asked` flag and promise.

import { post } from "../api";

export interface MeState {
  name: string | null;
  sheetOpen: boolean;
}

let state: MeState = { name: null, sheetOpen: false };
// This session: the sheet has been shown (saved or dismissed). The
// flag rides sessionStorage — the tab session is the session the
// ruling names, and it outlives the page loads a session can carry
// (a refresh, the export's full navigation) the way the legacy
// studio's module flag outlived its view swaps.
const ASKED_KEY = "dd.nameAsked";
let asked = false;
try {
  asked = sessionStorage.getItem(ASKED_KEY) === "1";
} catch {
  asked = false;
}

function markAsked(): void {
  asked = true;
  try {
    sessionStorage.setItem(ASKED_KEY, "1");
  } catch {
    // A storage that refuses (privacy modes) leaves the module flag
    // standing for the page's own life, as the legacy module's did.
  }
}
let pending: ((saved: boolean) => void) | null = null;
const listeners = new Set<() => void>();

function set(next: Partial<MeState>): void {
  state = { ...state, ...next };
  listeners.forEach((l) => l());
}

export function subscribeMe(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function meSnapshot(): MeState {
  return state;
}

/** The shell seeds the name from its /info read; the sheet's save
 * reseeds it from POST /me's answer, so the two never disagree. */
export function seedMe(name: string | null): void {
  if (state.name !== name) set({ name });
}

export function myName(): string | null {
  return state.name;
}

/** Attach the name to a request body that records who did it. */
export function sign<B extends object>(body: B): B & { by?: string } {
  return state.name ? { ...body, by: state.name } : body;
}

/** Resolves true when a name is on record, false when the person went
 * ahead without one. Never blocks the action it guards: it resolves
 * either way. */
export function ensureName(): Promise<boolean> {
  if (state.name || asked) return Promise.resolve(!!state.name);
  markAsked();
  set({ sheetOpen: true });
  return new Promise<boolean>((resolve) => {
    pending = resolve;
  });
}

function settle(saved: boolean): void {
  set({ sheetOpen: false });
  const resolve = pending;
  pending = null;
  if (resolve) resolve(saved);
}

/** Save the entered name through POST /me (the host file's shared
 * writer). On success the sheet closes and the guarded action proceeds
 * signed; a failure throws, and the sheet stays open with the error
 * showing — the legacy sheet's shape exactly. */
export async function saveName(name: string): Promise<void> {
  const res = await post<{ me: string | null }>("/me", { name });
  seedMe(res.me);
  settle(true);
}

/** "Not now": the guarded action goes ahead unnamed, and the studio
 * does not ask again this session. The backdrop dismisses the same
 * way, as the legacy sheet's did. */
export function dismissNameSheet(): void {
  settle(false);
}

/** A record post in the legacy module's shape: the guard first, then
 * the post with the byline attached. The app's record-post wrappers
 * (the marks, feedback, data and worked posts) ride this; posts that
 * leave no record keep the plain post. */
export async function recordPost<T, B extends object>(path: string, body: B): Promise<T> {
  await ensureName();
  return post<T>(path, sign(body));
}

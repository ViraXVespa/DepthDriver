// The studio's complete map (design §5.1): the primary bar carries the
// daily loop — Home, Build, Smoke — and the menu lists every
// destination. The SPA rebuild lands surface by surface (SPA design
// §4); a destination that has not landed in the app yet points at the
// current studio, which still serves it at its existing address, and
// becomes an in-app route the step it lands.
export interface Destination {
  key: string;
  word: string;
  desc?: string;
  /** In-app route (TanStack Router path) once landed; otherwise the
   * current studio's address for the same destination. */
  appPath?: string;
  oldHref?: string;
}

export const PRIMARY: Destination[] = [
  { key: "home", word: "Home", appPath: "/" },
  { key: "build", word: "Build", oldHref: "/#/build" },
  { key: "smoke", word: "Smoke", oldHref: "/#/smoke" },
];

export const REST: Destination[] = [
  {
    key: "verify",
    word: "Verify",
    desc: "Clear what only a person can confirm",
    oldHref: "/#/verify",
  },
  {
    key: "coverage",
    word: "Coverage",
    desc: "Which of the game's slots are filled",
    oldHref: "/#/coverage",
  },
  {
    key: "bench",
    word: "Benchmarks",
    desc: "Model setups, measured against each other",
    oldHref: "/#/bench",
  },
  {
    key: "hardware",
    word: "Hardware",
    desc: "Profiles and models for this PC",
    oldHref: "/#/hardware",
  },
  {
    key: "setups",
    word: "Model setups",
    desc: "Which model makes what",
    oldHref: "/#/build?show=setups",
  },
  {
    key: "jobs",
    word: "Jobs",
    desc: "What the machine is doing for you",
    oldHref: "/#/jobs",
  },
  {
    key: "feedback",
    word: "Feedback",
    desc: "Reports you have filed",
    oldHref: "/#/feedback",
  },
];

export const ALL: Destination[] = [...PRIMARY, ...REST];

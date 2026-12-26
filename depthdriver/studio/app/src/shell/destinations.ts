// The studio's complete map (design §5.1): the primary bar carries the
// daily loop — Home, Build, Smoke — and the menu lists every
// destination. Since the cutover (issue #2477) every destination is an
// in-app route: the legacy tree is retired, no destination points out
// of the app, and the not-built page answers only addresses nobody
// owns.
export interface Destination {
  key: string;
  word: string;
  desc?: string;
  /** In-app route (TanStack Router path). */
  appPath: string;
}

export const PRIMARY: Destination[] = [
  { key: "home", word: "Home", appPath: "/" },
  { key: "build", word: "Build", appPath: "/build" },
  { key: "smoke", word: "Smoke", appPath: "/smoke" },
];

export const REST: Destination[] = [
  {
    key: "verify",
    word: "Verify",
    desc: "Clear what only a person can confirm",
    appPath: "/verify",
  },
  {
    key: "coverage",
    word: "Coverage",
    desc: "Which of the project's slots are filled",
    appPath: "/coverage",
  },
  {
    key: "bench",
    word: "Benchmarks",
    desc: "Model setups, measured against each other",
    appPath: "/bench",
  },
  {
    key: "hardware",
    word: "Hardware",
    desc: "Profiles and models for this PC",
    appPath: "/hardware",
  },
  {
    key: "setups",
    word: "Model setups",
    desc: "Which model makes what",
    appPath: "/setups",
  },
  {
    key: "jobs",
    word: "Jobs",
    desc: "What the machine is doing for you",
    appPath: "/jobs",
  },
  {
    key: "feedback",
    word: "Feedback",
    desc: "Reports you have filed",
    appPath: "/feedback",
  },
];

export const ALL: Destination[] = [...PRIMARY, ...REST];

import { createRootRoute, createRoute, createRouter } from "@tanstack/react-router";
import { AppShell } from "./shell/AppShell";
import { Home } from "./surfaces/Home";
import { NotBuilt } from "./surfaces/NotBuilt";
import { Smoke } from "./surfaces/Smoke";

// Routes carry the header's words as static data: a surface names its
// title (and its parent, for drill-downs) where it is declared, and
// the shell's header reads them off the deepest match. The eyebrow
// defaults to the game's name.
declare module "@tanstack/react-router" {
  interface StaticDataRouteOption {
    title?: string;
    eyebrow?: string;
    backTo?: string;
    backLabel?: string;
  }
}

const rootRoute = createRootRoute({
  component: AppShell,
  notFoundComponent: NotBuilt,
});

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: Home,
  staticData: { title: "Home" },
});

const smokeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/smoke",
  component: Smoke,
  staticData: { title: "Smoke" },
});

// The header's own controls live at these addresses (issue #939): the
// jobs indicator and the feedback button point in-app from the start,
// so they never eject the user into the old studio mid-production.
// No surface owns them yet — NotBuilt answers in plain words — and the
// surfaces take the same addresses over the steps they land (Jobs is
// step 2, Feedback rides the utility band, step 6).
const jobsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/jobs",
  component: NotBuilt,
  staticData: { title: "Jobs" },
});

const jobRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/job/$jobId",
  component: NotBuilt,
  staticData: { title: "Job", backTo: "/jobs", backLabel: "Jobs" },
});

const feedbackRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/feedback",
  component: NotBuilt,
  staticData: { title: "Feedback" },
});

const routeTree = rootRoute.addChildren([
  indexRoute,
  smokeRoute,
  jobsRoute,
  jobRoute,
  feedbackRoute,
]);

export const router = createRouter({
  routeTree,
  basepath: "/app",
  defaultNotFoundComponent: NotBuilt,
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}

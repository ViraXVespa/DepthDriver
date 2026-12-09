import { createRootRoute, createRoute, createRouter } from "@tanstack/react-router";
import { AppShell } from "./shell/AppShell";
import { Home } from "./surfaces/Home";
import { NotBuilt } from "./surfaces/NotBuilt";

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

const routeTree = rootRoute.addChildren([indexRoute]);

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

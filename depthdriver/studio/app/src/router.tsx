import { createRootRoute, createRoute, createRouter } from "@tanstack/react-router";
import { AppShell } from "./shell/AppShell";
import { Benchmarks } from "./surfaces/Benchmarks";
import { Build } from "./surfaces/Build";
import { Coverage } from "./surfaces/Coverage";
import { Feedback } from "./surfaces/Feedback";
import { Hardware } from "./surfaces/Hardware";
import { Home, NewCatalogue, NewSubject } from "./surfaces/Home";
import { JobDetail, Jobs } from "./surfaces/Jobs";
import { NotBuilt } from "./surfaces/NotBuilt";
import { Picture } from "./surfaces/Picture";
import { Scenarios } from "./surfaces/Scenarios";
import { Setups } from "./surfaces/Setups";
import { Smoke } from "./surfaces/Smoke";
import { StepWorkbench } from "./surfaces/StepWorkbench";
import { Subject } from "./surfaces/Subject";
import { Verify } from "./surfaces/Verify";

// Routes carry the header's words as static data: a surface names its
// title (and its parent, for drill-downs) where it is declared, and
// the shell's header reads them off the deepest match. The eyebrow
// defaults to the project's name. Since the cutover (issue #2477) the app
// is the whole studio: every destination in the map is a route here,
// and the not-built page answers only addresses nobody owns.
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

const buildRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/build",
  component: Build,
  staticData: { title: "Build" },
});

const smokeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/smoke",
  component: Smoke,
  staticData: { title: "Smoke" },
});

const verifyRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/verify",
  component: Verify,
  staticData: { title: "Verify" },
});

const coverageRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/coverage",
  component: Coverage,
  staticData: { title: "Coverage" },
});

const benchRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/bench",
  component: Benchmarks,
  staticData: { title: "Benchmarks" },
});

const hardwareRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/hardware",
  component: Hardware,
  staticData: { title: "Hardware" },
});

const setupsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/setups",
  component: Setups,
  staticData: { title: "Model setups" },
});

const jobsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/jobs",
  component: Jobs,
  staticData: { title: "Jobs" },
});

const jobRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/jobs/$jobId",
  component: () => {
    const { jobId } = jobRoute.useParams();
    return <JobDetail jobId={jobId} />;
  },
  staticData: { title: "Job", backTo: "/jobs", backLabel: "Jobs" },
});

const feedbackRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/feedback",
  component: Feedback,
  staticData: { title: "Feedback" },
});

const newRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/new",
  component: NewCatalogue,
  staticData: { title: "Start something new", backTo: "/", backLabel: "Home" },
});

const newTypeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/new/$type",
  component: () => {
    const { type } = newTypeRoute.useParams();
    return <NewSubject type={type} />;
  },
  staticData: { title: "New", backTo: "/new", backLabel: "Start something new" },
});

const scenariosRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/scenarios",
  component: Scenarios,
  staticData: { title: "Start from a scenario", backTo: "/new", backLabel: "Start something new" },
});

const subjectRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/subject/$subjectId",
  component: () => {
    const { subjectId } = subjectRoute.useParams();
    return <Subject subjectId={subjectId} />;
  },
  staticData: { title: "Subject", backTo: "/", backLabel: "Home" },
});

const stepRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/subject/$subjectId/step/$stepId",
  component: () => {
    const { subjectId, stepId } = stepRoute.useParams();
    return <StepWorkbench subjectId={subjectId} stepId={stepId} />;
  },
  staticData: { title: "Step" },
});

const pictureRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/picture",
  component: Picture,
  staticData: { title: "Picture" },
});

const routeTree = rootRoute.addChildren([
  indexRoute,
  buildRoute,
  smokeRoute,
  verifyRoute,
  coverageRoute,
  benchRoute,
  hardwareRoute,
  setupsRoute,
  jobsRoute,
  jobRoute,
  feedbackRoute,
  newRoute,
  newTypeRoute,
  scenariosRoute,
  subjectRoute,
  stepRoute,
  pictureRoute,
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

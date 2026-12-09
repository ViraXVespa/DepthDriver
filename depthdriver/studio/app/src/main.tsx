import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { router } from "./router";
import "./theme.css";

// One QueryClient for the app (SPA design §2.5): the standard data
// layer every surface reads through — caching, refetch-on-focus and
// loading states uniform, replacing the old tree's hand-rolled
// fetch-and-hold. The live store joins it when the Jobs step lands.
const queryClient = new QueryClient();

const root = document.getElementById("root");
if (!root) throw new Error("the app's root element is missing");

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
);

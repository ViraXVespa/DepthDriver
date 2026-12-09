import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The studio SPA (issue #714, step 0 is #757). Built on the VM only
// (`npm ci && npm run build`); the finished dist/ is committed beside the
// source and the laptop deploy chain carries it unchanged — the laptop
// never runs Node. base "/app/" is the app's address space in the studio:
// the FastAPI shell serves dist/ there, beside the old pages at theirs.
export default defineConfig({
  base: "/app/",
  plugins: [react(), tailwindcss()],
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});

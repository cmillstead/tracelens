import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../packages/tracelens-server/src/tracelens_server/static",
    emptyOutDir: true,
  },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:9090", ws: true },
      "/v1": "http://127.0.0.1:9090",
    },
  },
});

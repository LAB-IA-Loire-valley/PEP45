import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => {
  const { PEP45_API_TARGET } = loadEnv(mode, ".", "PEP45_");
  const target = PEP45_API_TARGET ?? "http://127.0.0.1:8000";
  const proxy = {
    "/api": {
      target,
      rewrite: (path: string) => path.replace(/^\/api\//, "/"),
    },
    "/openapi.json": { target },
  };

  return {
    plugins: [react()],
    server: { proxy, strictPort: true },
    preview: { proxy },
    test: { environment: "jsdom" },
  };
});

import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

export default defineConfig(({ mode }) => {
  // Vite inlines every VITE_* variable into the public JavaScript bundle. A Mapbox *secret* token
  // (sk.) must never end up there, so refuse to build rather than ship it.
  const env = loadEnv(mode, ".", "VITE_");
  if ((env.VITE_MAPBOX_TOKEN ?? "").trim().startsWith("sk.")) {
    throw new Error(
      "VITE_MAPBOX_TOKEN is a secret Mapbox token (sk.). Browser bundles are public: use a public " +
        "token (pk.) here and keep the secret token on the backend as MAPBOX_TOKEN.",
    );
  }
  return {
    plugins: [react()],
    build: { chunkSizeWarningLimit: 2200 }, // mapbox-gl is large by nature
    test: { environment: "node", include: ["src/**/*.test.ts"] },
  };
});

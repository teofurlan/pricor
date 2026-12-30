// @ts-check
import react from "@astrojs/react";
import { defineConfig } from "astro/config";

// In development the site runs on :4321 and forwards API calls to the FastAPI
// server (`pricor serve --no-browser`, port 8000 by default).
const API = process.env.PRICOR_API ?? "http://127.0.0.1:8000";
const API_PATHS = [
  "/activity",
  "/assistant",
  "/compared-products",
  "/config",
  "/events",
  "/imports",
  "/memories",
  "/output-format",
  "/preferences",
  "/samples",
  "/sheets",
  "/suppliers",
  "/usage",
  "/warm-up",
  "/workspace",
];

export default defineConfig({
  // Public origin, used for absolute link-preview URLs (og:image, og:url).
  site: "https://pricor.com.ar",
  integrations: [react()],
  // FastAPI serves this folder: `/` -> index.html, `/app` -> app/index.html (see web_app.py).
  outDir: "../src/pricor/web_dist",
  build: { format: "directory" },
  vite: {
    server: {
      proxy: Object.fromEntries(API_PATHS.map((path) => [path, { target: API, changeOrigin: false }])),
    },
  },
});

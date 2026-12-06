import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The dev server proxies /api to the backend so the browser needs no CORS setup.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": { target: process.env.AIGOV_API ?? "http://localhost:8000", rewrite: (p) => p.replace(/^\/api/, "") } } },
});

import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The dev server forwards /api to the backend, so no CORS setup is needed.
const api = process.env.API_URL || "http://127.0.0.1:8001";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": api } },
  preview: { port: 5173, proxy: { "/api": api } },
});

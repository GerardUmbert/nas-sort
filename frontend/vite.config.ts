import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// En desarrollo, la API corre aparte (uvicorn en 8737) y Vite le reenvía /api y /health.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8737",
      "/health": "http://127.0.0.1:8737",
    },
  },
});

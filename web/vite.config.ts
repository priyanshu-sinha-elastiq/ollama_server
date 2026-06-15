import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/admin/ws": { target: "ws://localhost:11435", ws: true },
      "/admin": "http://localhost:11435",
      "/v1": "http://localhost:11435",
    },
  },
});

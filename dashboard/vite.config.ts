import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5273,
    // The Python API serves the same routes in production, so proxying in dev
    // keeps fetch paths identical in both environments.
    proxy: {
      "/api": {
        target: process.env.VITE_API_TARGET ?? "http://127.0.0.1:8787",
        changeOrigin: true,
        // The API refuses POSTs whose Origin is not its own. Only the dev
        // server's own pages are presented as the API's origin; any other
        // origin, including other loopback sites, is passed through and refused.
        configure: (proxy, options) => {
          proxy.on("proxyReq", (proxyReq, req) => {
            const origin = req.headers.origin;
            if (!origin) return;
            const host = req.headers.host;
            if (host && (origin === `http://${host}` || origin === `https://${host}`)) {
              proxyReq.setHeader("origin", new URL(String(options.target)).origin);
            }
          });
        },
      },
    },
  },
  build: { outDir: "dist", sourcemap: false },
});

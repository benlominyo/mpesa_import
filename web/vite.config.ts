import { defineConfig } from "vitest/config";

// e2e runs its synthetic API on another loopback port so it never touches a
// real API on 8765. Only the port can change; the host stays 127.0.0.1.
const apiPort = Number(process.env.FINANCE_API_PORT ?? 8765);
if (!Number.isInteger(apiPort) || apiPort < 1024 || apiPort > 65535) {
  throw new Error("FINANCE_API_PORT must be an integer port from 1024 to 65535.");
}

// The API checks Host and Origin on every /api request. changeOrigin must stay
// false so the proxied Host stays 127.0.0.1:5173, which the API accepts with the
// fixed dev Origin http://127.0.0.1:5173.
export default defineConfig({
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": { target: `http://127.0.0.1:${apiPort}`, changeOrigin: false },
    },
  },
  build: { outDir: "dist" },
  test: {
    include: ["tests/**/*.test.ts"],
    environment: "jsdom",
  },
});

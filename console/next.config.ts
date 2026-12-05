import type { NextConfig } from "next";

const backend = process.env.DW_BACKEND_URL || "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  // Standalone server bundle for the production image (docker/Dockerfile.web).
  output: "standalone",
  // The sandbox preview gateway reaches the dev server through a different
  // host header; allow it (plus loopback) so HMR and dev resources load.
  allowedDevOrigins: ["localhost", "127.0.0.1", "*.space-z.ai"],
  // The floating dev-tools badge overlaps the sidebar in this layout.
  devIndicators: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return {
      // Real route handlers (/api/demo-token, /api/simulate-release) win over
      // these; the proxy only forwards what nothing else answers.
      afterFiles: [
        { source: "/api/v1/:path*", destination: `${backend}/api/v1/:path*` },
        { source: "/docs", destination: `${backend}/docs` },
        { source: "/openapi.json", destination: `${backend}/openapi.json` },
        { source: "/health", destination: `${backend}/health` },
        { source: "/ready", destination: `${backend}/ready` },
        { source: "/metrics", destination: `${backend}/metrics` },
      ],
      fallback: [],
    };
  },
};

export default nextConfig;

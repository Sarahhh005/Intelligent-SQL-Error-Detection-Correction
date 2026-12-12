import type { NextConfig } from "next";

const apiTarget = (process.env.API_PROXY_TARGET ?? "http://localhost:8000").replace(/\/$/, "");

const nextConfig: NextConfig = {
  output: "standalone",
  // web/ is self-contained; don't let Next guess a parent folder as the tracing root.
  outputFileTracingRoot: process.cwd(),
  reactStrictMode: true,
  poweredByHeader: false,
  // The browser always calls the API at /api. In production nginx routes /api/ to FastAPI
  // and strips the prefix; for `npm run dev` this rewrite does the same job.
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${apiTarget}/:path*`,
      },
    ];
  },
};

export default nextConfig;

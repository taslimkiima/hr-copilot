import type { NextConfig } from "next";

// On Vercel there is no backend, so the build serves the precomputed demo (web/public/demo)
// unless an API address is configured. Locally the UI talks to the FastAPI server.
const demo = process.env.NEXT_PUBLIC_DEMO ?? (process.env.VERCEL && !process.env.NEXT_PUBLIC_API_URL ? "1" : "0");

const nextConfig: NextConfig = {
  env: { NEXT_PUBLIC_DEMO: demo },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;

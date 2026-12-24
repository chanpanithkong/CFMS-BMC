import type { NextConfig } from "next";

const backendInternal = process.env.BACKEND_INTERNAL_URL || "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
  eslint: {
    ignoreDuringBuilds: true,
  },
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*",
        destination: `${backendInternal}/api/v1/:path*`,
      },
      {
        source: "/health/:path*",
        destination: `${backendInternal}/health/:path*`,
      },
      {
        source: "/en/:path*",
        destination: "/:path*",
      },
      {
        source: "/km/:path*",
        destination: "/:path*",
      },
      {
        source: "/en",
        destination: "/",
      },
      {
        source: "/km",
        destination: "/",
      },
    ];
  },
};

export default nextConfig;

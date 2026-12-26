import type { NextConfig } from 'next';

// /frontoffice when nginx serves the app under a path; empty when it runs on its own port.
const basePath = process.env.NEXT_PUBLIC_BASE_PATH ?? '';

// Only for `npm run dev`: behind nginx the browser reaches /api/v1 directly.
const apiOrigin = (process.env.API_ORIGIN ?? 'http://127.0.0.1:8081').replace(/\/$/, '');

const nextConfig: NextConfig = {
  ...(basePath ? { basePath } : {}),
  ...(process.env.NEXT_OUTPUT === 'standalone' ? { output: 'standalone' as const } : {}),
  poweredByHeader: false,
  async rewrites() {
    return [{ source: '/api/v1/:path*', destination: `${apiOrigin}/api/v1/:path*`, basePath: false as const }];
  },
};

export default nextConfig;

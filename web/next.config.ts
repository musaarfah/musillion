import type { NextConfig } from 'next';

const BACKEND_URL = process.env.BACKEND_URL ?? 'http://localhost:8010';

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  // The game API lives in the FastAPI backend; proxying keeps it same-origin for the player cookie.
  async rewrites() {
    return [{ source: '/api/:path*', destination: `${BACKEND_URL}/api/:path*` }];
  },
};

export default nextConfig;

import type { NextConfig } from 'next';
const config: NextConfig = {
  devIndicators: false,
  output: process.env.NODE_ENV === 'production' ? 'export' : undefined,
  images: { unoptimized: true },
  // Regional route searches can exceed Next's default 30-second rewrite timeout.
  // The browser's route deadline is shorter, so failures retain a useful message.
  experimental: { proxyTimeout: 180_000 },
  async rewrites() {
    return [
      { source: '/api/:path*', destination: 'http://127.0.0.1:8000/api/:path*' },
      { source: '/ws', destination: 'http://127.0.0.1:8000/ws' },
    ];
  },
};
export default config;

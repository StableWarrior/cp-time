import type { NextConfig } from 'next';
import path from 'node:path';
const config: NextConfig = {
  basePath: '/management',
  output: 'standalone',
  poweredByHeader: false,
  // Django API URLs end in '/'; do not redirect them before the development proxy.
  skipTrailingSlashRedirect: true,
  devIndicators: false,
  outputFileTracingRoot: path.resolve(import.meta.dirname, '../..'),
  transpilePackages: ['@cp-time/ui', '@cp-time/shared', '@cp-time/api-client'],
  ...(process.env.CP_TIME_API_PROXY
    ? {
        async rewrites() {
          return [
            {
              source: '/api/v1/:path*',
              destination: `${process.env.CP_TIME_API_PROXY}/api/v1/:path*/`,
              basePath: false as const,
            },
          ];
        },
      }
    : {}),
};
export default config;

import type { NextConfig } from "next";
const config: NextConfig = {
  poweredByHeader: false,
  output: "standalone",
  experimental: { proxyClientMaxBodySize: "42mb" },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination:
          (process.env.API_INTERNAL_URL || "http://127.0.0.1:8000") +
          "/api/:path*",
      },
    ];
  },
};
export default config;

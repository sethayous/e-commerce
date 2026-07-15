import type { NextConfig } from "next";

const serverApiUrl = process.env.API_URL ?? "http://localhost:8000/api/v1";
const backendOrigin = new URL(serverApiUrl).origin;

const nextConfig: NextConfig = {
  output: "standalone",
  // typedRoutes removed — requires explicit route type declarations
  // which aren't set up yet. Re-enable after adding route manifests.
  images: {
    remotePatterns: [
      {
        protocol: "http",
        hostname: "127.0.0.1",
        port: "8000",
        pathname: "/static/**",
      },
      {
        protocol: "http",
        hostname: "localhost",
        port: "8000",
        pathname: "/static/**",
      },
      { protocol: "https", hostname: "**.amazonaws.com" },
      { protocol: "https", hostname: "images.unsplash.com" },
    ],
  },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${serverApiUrl}/:path*`,
      },
      {
        source: "/static/:path*",
        destination: `${backendOrigin}/static/:path*`,
      },
    ];
  },
};

export default nextConfig;

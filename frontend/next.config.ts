import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // typedRoutes removed — requires explicit route type declarations
  // which aren't set up yet. Re-enable after adding route manifests.
  images: {
    remotePatterns: [
      { protocol: "https", hostname: "**.amazonaws.com" },
      { protocol: "https", hostname: "images.unsplash.com" },
    ],
  },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1"}/:path*`,
      },
    ];
  },
};

export default nextConfig;

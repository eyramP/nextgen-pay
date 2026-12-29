import type { NextConfig } from "next";

import { API_URL } from "./src/lib/config";

const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
];

const nextConfig: NextConfig = {
  cacheComponents: true,
  // For make phone. The development server only answers localhost otherwise
  allowedDevOrigins: process.env.SITE_URL
    ? [new URL(process.env.SITE_URL).hostname]
    : [],
  partialPrefetching: true,
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  headers: async () => [{ source: "/:path*", headers: securityHeaders }],
  // The browser only talks to this site, so sign-in cookies stay first-party.
  // On a real server the web server in front must send /api/v1 to the API
  // itself: Next.js passes on any visitor address the browser claims to have.
  rewrites: async () => [
    { source: "/api/v1/:path*", destination: `${API_URL}/api/v1/:path*` },
  ],
};

export default nextConfig;

import type { NextConfig } from "next";
import { staticSecurityHeaders } from "./src/lib/security/headers";

// The in-memory mock API (src/lib/api/mock: fixtures for every module, switched-off ones included) is for development,
// tests and the mock walks. A production build ships it only when built with NEXT_PUBLIC_API_MOCK=1; otherwise the
// flag below is inlined as "0" and the bundler drops every `import("./mock/...")` behind it (src/lib/api/mockBuild.ts).
const shipMock = process.env.NODE_ENV !== "production" || ["1", "true"].includes(process.env.NEXT_PUBLIC_API_MOCK ?? "");

const nextConfig: NextConfig = {
  env: { AGORA_MOCK_BUILD: shipMock ? "1" : "0" },
  reactStrictMode: true,
  poweredByHeader: false,
  // Non-CSP security headers on every response, static files included. The CSP itself is per request (src/proxy.ts).
  // The feed engine's own "View source code" link (SOURCE_BASE_URL, infra/docker-compose.yml) may carry /tree/<tag>.
  async redirects() {
    return [{ source: "/licences/feed/:path*", destination: "/licences#feed", permanent: false }];
  },
  async headers() {
    return [
      { source: "/:path*", headers: staticSecurityHeaders(process.env.NODE_ENV === "production") },
      // Public files that are not content-hashed. Fonts change only under a new file name; icons and the manifest are
      // checked again after a day; the push worker every time, so a fix reaches members at once. (Pages are never
      // cached; /_next/static is hashed and Next marks it immutable.)
      { source: "/fonts/:path*", headers: [{ key: "Cache-Control", value: "public, max-age=31536000, immutable" }] },
      { source: "/:file(favicon.ico|icon.svg|icon-192.png|icon-512.png|icon-maskable-192.png|icon-maskable-512.png|apple-touch-icon.png|manifest.webmanifest)",
        headers: [{ key: "Cache-Control", value: "public, max-age=86400, stale-while-revalidate=604800" }] },
      { source: "/push-sw.js", headers: [{ key: "Cache-Control", value: "no-cache" }] },
      // The share image is made to be shown by other sites (link previews), so it alone may be loaded cross-origin.
      { source: "/share/:path*", headers: [{ key: "Cross-Origin-Resource-Policy", value: "cross-origin" }] },
    ];
  },
};

export default nextConfig;

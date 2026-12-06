import type { Metadata, Viewport } from "next";
import "./globals.css";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { RuntimeConfig } from "./RuntimeConfig";

export const metadata: Metadata = {
  title: { default: "Agora", template: "%s · Agora" },
  description: "Agora: find collaborators across fields, connect, and keep talking in groups.",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: [
      { url: "/favicon.ico", sizes: "48x48" },
      { url: "/icon.svg", type: "image/svg+xml" },
      { url: "/icon-192.png", sizes: "192x192", type: "image/png" },
    ],
    apple: [{ url: "/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
};

export const viewport: Viewport = {
  themeColor: "#15111e",
};

/** Applies the stored theme (ThemeToggle, key "agora.theme") before first paint, so the page never flashes Dusk. */
const THEME_SCRIPT = `try{var t=localStorage.getItem("agora.theme");if(t==="dusk")t="dark";if(t==="dark"||t==="light"||t==="sumi")document.documentElement.setAttribute("data-theme",t)}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script id="agora-theme" dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
        <RuntimeConfig />
      </head>
      <body>
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}

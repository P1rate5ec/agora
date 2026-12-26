import type { Metadata, Viewport } from "next";
import "./globals.css";
import "../styles/shell.css";
import "../styles/kit.css";
import "../styles/kit-controls.css";
import "../styles/kit-tools.css";
import "../styles/questions.css";
import "../styles/staff.css";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { headers } from "next/headers";
import { ErrorReporting } from "@/components/ErrorReporting";
import { ThemeColor } from "@/components/ThemeColor";
import { RuntimeConfig } from "./RuntimeConfig";
import { I18nProvider } from "@/lib/i18n/I18nProvider";
import { LANG_BOOT_SCRIPT, requestLang } from "@/lib/i18n/lang";
import { siteMetadata } from "@/lib/seo";
import { LANDING_BOOT_SCRIPT } from "@/components/waitlist/landingBoot";
import { A11Y_BOOT_SCRIPT } from "@/components/a11y/prefs";

/** Title, preview card and noindex for every page (src/lib/seo.ts); read per request, so one image fits any domain. */
export function generateMetadata(): Metadata {
  return {
    ...siteMetadata(),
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
}

export const viewport: Viewport = {
  // The device setting until ThemeColor reads the member's own theme.
  themeColor: [{ media: "(prefers-color-scheme: light)", color: "#faf7fd" }, { media: "(prefers-color-scheme: dark)", color: "#15111e" }],
  // Lets the shell pad the fixed bars with env(safe-area-inset-*) on notched phones (redesign 4.4).
  viewportFit: "cover",
};

/** Applies the stored theme (ThemeToggle, key "agora.theme") before first paint, so the page never flashes Dusk. */
const THEME_SCRIPT = `try{var t=localStorage.getItem("agora.theme");if(t==="dusk")t="dark";if(t==="dark"||t==="light"||t==="sumi")document.documentElement.setAttribute("data-theme",t)}catch(e){}`;

/** Stored theme, interface language (<html lang>) and accessibility preferences (<html data-*>), all before paint. */
const BOOT_SCRIPT = [THEME_SCRIPT, LANG_BOOT_SCRIPT, A11Y_BOOT_SCRIPT, LANDING_BOOT_SCRIPT].join(";");

/** The theme script needs the per-request CSP nonce (src/proxy.ts); without it the browser blocks it and the stored
 * theme only applies after hydration (a visible flash). */
async function ThemeScript() {
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return <script id="agora-theme" nonce={nonce} dangerouslySetInnerHTML={{ __html: BOOT_SCRIPT }} />;
}

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const lang = requestLang((await headers()).get("accept-language"));
  return (
    <html lang={lang} suppressHydrationWarning>
      <head>
        <ThemeScript />
        <RuntimeConfig />
      </head>
      <body>
        <ThemeColor />
        <ErrorReporting />
        <I18nProvider initial={lang}><AuthProvider>{children}</AuthProvider></I18nProvider>
      </body>
    </html>
  );
}

/**
 * What search engines and link previews may see. Server side only (reads the environment at request time).
 *
 * Off by default: every page says noindex. With AGORA_WEB_INDEXING=1 the landing, help, privacy, terms and rules pages may
 * be indexed; everything else never is, whatever the setting. A shared link always has a title, a description and the
 * Agora image; a member page shows the same general card as any other, never what is on it.
 */
import type { Metadata } from "next";

type Env = Record<string, string | undefined>;

export const SITE_TITLE = "Agora: a private place for researchers to find each other";
export const SITE_DESCRIPTION = "Find the researcher who is working on what you are working on. "
  + "Agora is a private place for researchers to find each other across fields and keep talking.";
/** Built by scripts/share-image.mjs from the logo and font in infra/branding. */
export const SHARE_IMAGE = { url: "/share/agora-1200x630.png", width: 1200, height: 630, type: "image/png",
  alt: "The Agora logo with the words: Find the researcher who is working on what you are working on." };

const PUBLIC_PATHS = ["/", "/help", "/privacy", "/terms", "/rules"];

/** The five kinds of page a search engine may ever list (help articles count as help). */
export function mayIndex(pathname: string): boolean {
  const p = pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
  return PUBLIC_PATHS.includes(p) || /^\/help\/[a-z0-9-]+$/.test(p);
}

export function indexingOn(env: Env = process.env): boolean {
  return ["1", "true"].includes((env["AGORA_WEB_INDEXING"] ?? "").trim().toLowerCase());
}

/** The web app's own public address: AGORA_WEB_URL, else api.<domain> -> app.<domain> (as services/agora/core/meetings.py),
 * else the local one. Never the Host header: a visitor chooses that. */
export function webOrigin(env: Env = process.env): string {
  for (const raw of [env["AGORA_WEB_URL"], (env["NEXT_PUBLIC_API_URL"] ?? "").replace("://api.", "://app.")]) {
    if (!raw || (raw === env["NEXT_PUBLIC_API_URL"] && raw !== env["AGORA_WEB_URL"])) continue;
    try {
      const u = new URL(raw);
      if (u.protocol === "https:" || u.protocol === "http:") return u.origin;
    } catch { /* not an address: try the next one */ }
  }
  return "http://localhost:3000";
}

/** Value of X-Robots-Tag for a page, or null when it may be indexed. */
export function robotsHeader(pathname: string, env: Env = process.env): string | null {
  return indexingOn(env) && mayIndex(pathname) ? null : "noindex, nofollow";
}

/** Defaults for every page (root layout). */
export function siteMetadata(env: Env = process.env): Metadata {
  return {
    metadataBase: new URL(webOrigin(env)),
    title: { default: "Agora", template: "%s · Agora" },
    description: SITE_DESCRIPTION,
    robots: { index: false, follow: false },
    openGraph: { type: "website", siteName: "Agora", title: SITE_TITLE, description: SITE_DESCRIPTION, images: [SHARE_IMAGE] },
    twitter: { card: "summary_large_image", title: SITE_TITLE, description: SITE_DESCRIPTION, images: [SHARE_IMAGE] },
  };
}

/** One of the public pages: its own title and address in previews, and indexable when the setting allows it. */
export function publicMetadata(page: { path: string; title: string; description: string; home?: boolean }, env: Env = process.env): Metadata {
  const { path, title, description, home = false } = page;
  const index = indexingOn(env) && mayIndex(path);
  const shown = home ? title : `${title} · Agora`;
  return {
    title: home ? { absolute: title } : title,
    description,
    alternates: { canonical: path },
    robots: { index, follow: index },
    openGraph: { type: "website", siteName: "Agora", url: path, title: shown, description, images: [SHARE_IMAGE] },
    twitter: { card: "summary_large_image", title: shown, description, images: [SHARE_IMAGE] },
  };
}

import type { MetadataRoute } from "next";
import { HELP_ARTICLES } from "@/content/help";
import { indexingOn, webOrigin } from "@/lib/seo";

export const dynamic = "force-dynamic";

/** Empty while indexing is off. Articles about a feature that may be switched off are left out. */
export default function sitemap(): MetadataRoute.Sitemap {
  if (!indexingOn()) return [];
  const help = HELP_ARTICLES.filter((a) => !a.module).map((a) => `/help/${a.slug}`);
  return ["/", "/help", ...help, "/help/whats-new", "/privacy", "/terms", "/rules"].map((p) => ({ url: `${webOrigin()}${p}` }));
}

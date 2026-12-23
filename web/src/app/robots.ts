import type { MetadataRoute } from "next";
import { indexingOn, webOrigin } from "@/lib/seo";

export const dynamic = "force-dynamic"; // the setting is read per request, not at build time

/** Services that fetch a page only to show a card for a link somebody shared. They may read any page: a page nobody is
 * signed in to holds nothing private, and each one also says noindex. */
const LINK_PREVIEWS = ["Twitterbot", "facebookexternalhit", "LinkedInBot", "Slackbot-LinkExpanding", "Discordbot", "TelegramBot", "WhatsApp"];

/** The public pages stay readable for crawlers while indexing is off: they have to read the noindex to obey it. */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      { userAgent: LINK_PREVIEWS, allow: "/" },
      { userAgent: "*", allow: ["/$", "/help", "/privacy", "/terms", "/rules", "/share/", "/_next/static/"], disallow: "/" },
    ],
    ...(indexingOn() ? { sitemap: `${webOrigin()}/sitemap.xml` } : {}),
  };
}

import { ACTION_GLYPHS, type GlyphName } from "@/lib/glyphs";
import type { MessageKey } from "@/lib/i18n";

/** Settings sections (M10): one route each, /settings/<id>. Phones see an index list at /settings; desktop a rail. */
export const SECTION_IDS = ["account", "papers", "privacy", "feed", "notifications", "appearance", "safety", "data", "help"] as const;
export type SectionId = (typeof SECTION_IDS)[number];

export interface SettingsSectionDef { id: SectionId; glyph: GlyphName; label: MessageKey; summary: MessageKey }

export const SECTIONS: SettingsSectionDef[] = [
  { id: "account", glyph: ACTION_GLYPHS["settings.account"]!, label: "settings.sec.account", summary: "settings.sec.account.sum" },
  { id: "papers", glyph: "publish", label: "settings.sec.papers", summary: "settings.sec.papers.sum" },
  { id: "privacy", glyph: ACTION_GLYPHS["settings.privacy"]!, label: "settings.sec.privacy", summary: "settings.sec.privacy.sum" },
  { id: "feed", glyph: ACTION_GLYPHS["settings.feed"]!, label: "settings.sec.feed", summary: "settings.sec.feed.sum" },
  { id: "notifications", glyph: ACTION_GLYPHS["settings.notifications"]!, label: "settings.sec.notifications", summary: "settings.sec.notifications.sum" },
  { id: "appearance", glyph: ACTION_GLYPHS["settings.appearance"]!, label: "settings.sec.appearance", summary: "settings.sec.appearance.sum" },
  { id: "safety", glyph: ACTION_GLYPHS["settings.safety"]!, label: "settings.sec.safety", summary: "settings.sec.safety.sum" },
  { id: "data", glyph: ACTION_GLYPHS["settings.data"]!, label: "settings.sec.data", summary: "settings.sec.data.sum" },
  { id: "help", glyph: ACTION_GLYPHS["settings.help"]!, label: "settings.sec.help", summary: "settings.sec.help.sum" },
];

export function isSectionId(v: string | undefined | null): v is SectionId {
  return !!v && (SECTION_IDS as readonly string[]).includes(v);
}

/** Old one-page anchors (#security, #ai-h, #support-h ...) and section ids: the section that now holds them. */
const ANCHORS: Record<string, SectionId> = {
  "set-account": "account", security: "account", "security-h": "account", "feed-link-h": "account",
  "vault-recovery": "account", "vault-recovery-h": "account",
  import: "papers", papers: "papers", orcid: "papers",
  "set-privacy": "privacy", privacy: "privacy", "privacy-h": "privacy", "privacy-checkup": "privacy", "checkup-h": "privacy",
  "rep-h": "privacy", "set-rank-vis": "privacy", "recognition-h": "privacy", recognition: "privacy", reputation: "privacy",
  "set-feed": "feed", feed: "feed", "feed-h": "feed", ai: "feed", "ai-h": "feed",
  "set-notifications": "notifications", notifications: "notifications", "notif-h": "notifications",
  "notification-extras": "notifications", "notif-extras-h": "notifications", "quiet-h": "notifications",
  newfit: "notifications", "newfit-h": "notifications",
  "set-appearance": "appearance", appearance: "appearance", "theme-h": "appearance", accessibility: "appearance",
  "a11y-h": "appearance", language: "appearance", "lang-h": "appearance", "code-h": "appearance", "code-font": "appearance",
  "set-safety": "safety", safety: "safety", "safety-h": "safety", "filtered-requests": "safety", "safety-words-h": "safety",
  "contact-outside": "safety",
  "set-data": "data", data: "data", "data-h": "data",
  "set-help": "help", help: "help", "support-h": "help", support: "help",
};

/** Where an old /settings link lands: `/settings#ai-h` -> `/settings/feed#ai-h`, `/settings?feed=linked` -> the account
 * section with the query kept. Null: no redirect (the index). */
export function legacyTarget(search: string, hash: string): string | null {
  const anchor = hash.replace(/^#/, "");
  const q = new URLSearchParams(search);
  const section = ANCHORS[anchor] ?? (q.has("feed") || q.has("security") ? "account" : null);
  if (!section) return null;
  const keepHash = anchor && anchor !== section && !anchor.startsWith("set-") ? `#${anchor}` : "";
  return `/settings/${section}${search}${keepHash}`;
}

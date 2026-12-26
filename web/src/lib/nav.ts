/**
 * Navigation map (Kimi V1 plan Phase 2 item 7; agora-ui-redesign-v1.md information architecture).
 *
 * Tier 1 (`primary`): the six daily workflows, always shown (desktop sidebar top, mobile bottom bar). Questions (the
 * open-questions forum) joined the launch core by the founder's decision of 2026-12-10.
 * Tier 2 (`secondary`): other destinations; an entry with a `module` is shown only when GET /v1/features lists it.
 * Tier 3: tools (src/lib/features.ts), search-first through /tools, each shown only when its module is enabled and
 * labelled with its release state (Labs, Alpha, Beta). `account` and `staff` entries sit at the bottom.
 * Navigation is never a release endorsement: the server answers 404 for anything not enabled for the member.
 */
import type { NavGroup } from "./features";
import { FEATURE_INDEX, NAV_GROUPS } from "./features-index";
import { isEnabled, type FeatureSet } from "./release";
import { QUEUE_MODULES } from "./staffModules";

export type NavTier = "primary" | "secondary" | "account" | "staff";
export interface NavItem {
  href: string;
  label: string;
  status: "live" | "later";
  tier?: NavTier;
  /** Backend module the destination needs (absent: a core page). */
  module?: string;
  staffOnly?: boolean;
  /** Shown when at least one of these modules is enabled. */
  anyModule?: readonly string[];
  description?: string;
}

export const MAIN_NAV: NavItem[] = [
  { href: "/home", label: "Home", status: "live", tier: "primary" },
  { href: "/discover", label: "Discover", status: "live", tier: "primary" },
  { href: "/requests", label: "Requests", status: "live", tier: "primary" },
  { href: "/questions", label: "Q&A", status: "live", tier: "primary", description: "Ask the network: Reddit-style questions and threads" },
  { href: "/chats", label: "Chats", status: "live", tier: "primary" },
  { href: "/notifications", label: "Alerts", status: "live", tier: "primary" },
  { href: "/profile", label: "Profile", status: "live", tier: "secondary" },
  { href: "/surveys", label: "Surveys & polls", status: "live", tier: "secondary", module: "surveys" },
  { href: "/secure", label: "Secure messages", status: "live", tier: "secondary", module: "securemsg" },
  { href: "/business", label: "Startups & business", status: "live", tier: "secondary", module: "business" },
  { href: "/reputation", label: "Reputation", status: "live", tier: "secondary", module: "reputation", description: "Your rank, Radiants and awards" },
  { href: "/approvals", label: "AI drafts", status: "live", tier: "secondary", module: "agents" },
  { href: "/connect-ai", label: "Connect your AI", status: "live", tier: "secondary", module: "byoagent" },
  { href: "/settings", label: "Settings", status: "live", tier: "account" },
  { href: "/account-status", label: "Account status", status: "live", tier: "account" },
  { href: "/help", label: "Help", status: "live", tier: "account" },
  { href: "/moderation", label: "Moderation", status: "live", tier: "staff", staffOnly: true },
  { href: "/support-queue", label: "Support queue", status: "live", tier: "staff", staffOnly: true },
  { href: "/operations", label: "Operations", status: "live", tier: "staff", staffOnly: true },
  { href: "/waitlist-staff", label: "Waitlist", status: "live", tier: "staff", staffOnly: true },
  { href: "/escrow-staff", label: "Escrow decisions", status: "live", tier: "staff", staffOnly: true, module: "escrow" },
  { href: "/feature-queues", label: "Feature queues", status: "live", tier: "staff", staffOnly: true, anyModule: QUEUE_MODULES },
];

export const PRIMARY_NAV = MAIN_NAV.filter((n) => n.tier === "primary");

/** Main-nav entries this member may see, in order (primary first). */
export function visibleMainNav(set: FeatureSet | undefined, isStaff: boolean): NavItem[] {
  return MAIN_NAV.filter((n) => (!n.staffOnly || isStaff) && isEnabled(set, n.module)
    && (!n.anyModule || n.anyModule.some((m) => isEnabled(set, m))));
}

/** The staff consoles this person may open (account menu, drawer). */
export function visibleStaffNav(set: FeatureSet | undefined): NavItem[] {
  return visibleMainNav(set, true).filter((n) => n.tier === "staff");
}

/** Tools nav, grouped (Discover, Groups, Research tools, Trust and deals, AI, Publishing, Settings). Built from
 * the index of the feature registry (src/lib/features-index.ts, kept equal to features.ts by a test); every entry has a real screen. */
export interface ToolNavGroup {
  group: NavGroup;
  items: (NavItem & { flagged?: boolean; module: string })[];
}
export const TOOL_NAV: ToolNavGroup[] = NAV_GROUPS.map((group) => ({
  group,
  items: FEATURE_INDEX.filter((f) => f.group === group).map((f) => ({ href: `/${f.slug}`, label: f.label, status: "live" as const, description: f.description, flagged: f.flagged, module: f.module })),
})).filter((g) => g.items.length > 0);

/** Tool groups with only the tools this member may use (empty groups dropped). */
export function visibleToolNav(set: FeatureSet | undefined): ToolNavGroup[] {
  return TOOL_NAV.map((g) => ({ ...g, items: g.items.filter((n) => isEnabled(set, n.module)) })).filter((g) => g.items.length > 0);
}

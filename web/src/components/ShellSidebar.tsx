"use client";
/**
 * The sidebar (desktop, > 860px) and the slide-in drawer (phones and tablets): the same element, styled per width.
 * Desktop: brand, the six destinations, "More" (profile, reputation, enabled modules), Settings and Help, the tool
 * groups folded away, All tools, Sign out. Staff items and Account status live in the account menu (M58).
 * Drawer: the member card, then only secondary destinations (the six daily ones are in the bottom nav / rail, M80),
 * account and staff items, tools, the help and legal links (S13) and Sign out. One type scale for every row.
 */
import Link from "next/link";
import type { RefObject } from "react";
import { visibleMainNav, visibleToolNav, type NavItem } from "@/lib/nav";
import { ROUTE_GLYPHS } from "@/lib/glyphs";
import { isMessageKey, useT, type T } from "@/lib/i18n";
import { useNewTools } from "@/lib/newTools";
import { channelOf, releaseLabel, type FeatureSet } from "@/lib/release";
import { isMock } from "@/lib/api/http";
import { AgoraMark } from "./AgoraMark";
import { Glyph } from "./Glyph";
import { MOTTO } from "./ui";
import { Avatar } from "./kit/Avatar";
import { LEGAL_LINKS } from "./help/LegalFooter";

export const isCurrent = (pathname: string, href: string) => pathname === href || pathname.startsWith(`${href}/`);
/** Main nav labels are translated by href ("nav./home"); items without a translation keep their English label. */
export const navLabel = (t: T, href: string, fallback: string) => {
  const key = `nav.${href}`;
  return isMessageKey(key) ? t(key) : fallback;
};
const TIER_LABEL = { secondary: "shell.tier.secondary", account: "shell.tier.account", staff: "shell.tier.staff" } as const;
/** Desktop shows these account-tier items in the sidebar; the rest (Account status) and staff go to the account menu. */
const DESKTOP_ACCOUNT = new Set(["/settings", "/help"]);

export function ShellSidebar({ pathname, features, isStaff, hidden, myName, userId, unread, chatUnread, onClose, onSignOut,
  closeRef, navRef, handlers, style }: {
  pathname: string; features: FeatureSet | undefined; isStaff: boolean; hidden: string[]; myName: string; userId: string | null;
  unread: number; chatUnread: number; onClose: () => void; onSignOut: () => void;
  closeRef: RefObject<HTMLButtonElement | null>; navRef: RefObject<HTMLElement | null>;
  handlers?: Record<string, unknown>; style?: React.CSSProperties;
}) {
  const t = useT();
  const main = visibleMainNav(features, isStaff);
  const toolNav = visibleToolNav(features);
  const fresh = new Set(useNewTools(features).fresh.map((x) => `/${x.slug}`).filter((h) => !hidden.includes(h)));
  return (
    <nav id="app-drawer" ref={navRef} className="sidebar" aria-label={t("shell.mainNav")} {...handlers} style={style}>
      <div className="side-head">
        <button ref={closeRef} type="button" className="icon-btn drawer-close" aria-label={t("shell.closeMenu")} onClick={onClose}>
          <span aria-hidden="true">×</span>
        </button>
        <Link href="/home" className="brand">
          <AgoraMark size={28} title="" className="mark" />
          <span className="word">Agora</span>
        </Link>
      </div>
      {userId && (
        <Link href="/profile" className="drawer-me drawer-only">
          <Avatar name={myName} userId={userId} size="md" />
          <span className="drawer-me-name">{myName}<span className="lbl">{t("shell.viewProfile")}</span></span>
        </Link>
      )}
      {(["primary", "secondary", "account", "staff"] as const).map((tier) => {
        const items = main.filter((n) => (n.tier ?? "secondary") === tier);
        if (!items.length) return null;
        return (
          <ul key={tier} className={`nav nav-${tier}`} aria-label={tier === "primary" ? undefined : t(TIER_LABEL[tier])}>
            {items.map((n) => (
              <NavLink key={n.href} n={n} pathname={pathname} features={features} label={navLabel(t, n.href, n.label)}
                desktopHidden={(tier === "account" && !DESKTOP_ACCOUNT.has(n.href)) || tier === "staff"}
                isNew={fresh.has(n.href)}
                unread={n.href === "/notifications" ? unread : n.href === "/chats" ? chatUnread : 0} />
            ))}
          </ul>
        );
      })}
      {/* Tool groups fold away; only tools enabled for this member are listed, with their release state. */}
      {toolNav.map((g) => {
        const items = g.items.filter((n) => !hidden.includes(n.href));
        if (!items.length) return null;
        const here = items.some((n) => isCurrent(pathname, n.href));
        return (
          <details key={`${g.group}-${here}`} className="nav-group" open={here}>
            <summary className="nav-heading">
              <span>{g.group}{!here && items.some((n) => fresh.has(n.href)) && <><span className="new-dot" aria-hidden="true" /><span className="sr-only"> (new)</span></>}</span><span className="nav-count" aria-hidden="true">{items.length}</span>
            </summary>
            <ul className="nav nav-later">
              {items.map((n) => <NavLink key={n.href} n={n} pathname={pathname} features={features} label={n.label} unread={0} isNew={fresh.has(n.href)} />)}
            </ul>
          </details>
        );
      })}
      <ul className="nav nav-all">
        <li>
          <Link href="/tools" aria-current={pathname === "/tools" ? "page" : undefined}>
            <NavGlyph href="/tools" /><span className="nav-label">{t("shell.allTools")}</span><span className="arrow" aria-hidden="true">→</span>
          </Link>
        </li>
      </ul>
      <div className="side-foot">
        <ul className="side-legal drawer-only" aria-label={t("shell.legal")}>
          {LEGAL_LINKS.filter((l) => l.href !== "/help").map((l) => <li key={l.href}><Link href={l.href}>{l.label}</Link></li>)}
        </ul>
        <span className="motto-sm muted" lang="ja">{MOTTO}</span>
        {isMock() && <span className="tag drawer-only">{t("shell.mockData")}</span>}
        <button type="button" className="btn btn-sm btn-ghost side-out" onClick={onSignOut}>{t("shell.signOut")}</button>
      </div>
    </nav>
  );
}

/** The nav item's icon (decorative: the visible label names the link). */
export function NavGlyph({ href }: { href: string }) {
  const k = ROUTE_GLYPHS[href];
  return k ? <Glyph k={k} size="sm" className="nav-g" /> : <span className="nav-g" aria-hidden="true" />;
}

/** One nav link with its icon, unread badge and release-state label (Labs, Alpha, Beta). */
function NavLink({ n, pathname, features, label, unread, desktopHidden = false, isNew = false }: {
  n: NavItem; pathname: string; features: FeatureSet | undefined; label: string; unread: number; desktopHidden?: boolean; isNew?: boolean;
}) {
  const t = useT();
  const stage = releaseLabel(channelOf(features, n.module));
  return (
    <li className={desktopHidden ? "drawer-only-row" : undefined}>
      <Link href={n.href} aria-current={isCurrent(pathname, n.href) ? "page" : undefined}>
        <NavGlyph href={n.href} />
        <span className="nav-label">{label}</span>
        {isNew && <span className="tag tag-new-tool">New</span>}
        {stage && <span className="tag tag-stage" data-stage={stage.toLowerCase()}>{stage}</span>}
        {unread > 0 && <><span className="badge" aria-hidden="true">{unread}</span><span className="sr-only">, {t("shell.unread", { n: unread })}</span></>}
      </Link>
    </li>
  );
}

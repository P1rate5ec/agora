"use client";
/**
 * Mobile shell (audit Kimi M7, redesign 2.2): a fixed 56px top bar (menu, centred page title, search, account avatar)
 * and a fixed 56px bottom bar
 * with the six daily destinations. Everything else (the full main nav, every tool group, theme, shortcuts, sign-out)
 * stays in the sidebar, which the shell turns into a slide-in drawer below 860px. Both bars are hidden by CSS on
 * wider screens, where the sidebar is always visible.
 */
import Link from "next/link";
import type { ReactNode, RefObject } from "react";
import { useTopBarTitleValue } from "./kit/topBar";
import { Glyph } from "./Glyph";
import { ROUTE_GLYPHS } from "@/lib/glyphs";
import { isMessageKey, useT, type MessageKey } from "@/lib/i18n";

/** The six primary destinations (redesign Tier 1). Labels are short so they fit six across at 320px. */
export const BOTTOM_NAV: { href: string; label: MessageKey }[] = [
  { href: "/home", label: "nav./home" },
  { href: "/discover", label: "nav./discover" },
  { href: "/requests", label: "nav./requests" },
  { href: "/questions", label: "shell.tabQuestions" },
  { href: "/chats", label: "shell.tabChats" },
  { href: "/notifications", label: "shell.tabAlerts" },
];

const isCurrent = (pathname: string, href: string) => pathname === href || pathname.startsWith(`${href}/`);

/** Phone top app bar: menu on the left, the page title centred (set by the screen through PageHeader or
 * useTopBarTitle, else the section name), search and the account avatar on the right. */
export function MobileBar({ title, open, onMenu, menuRef, account }: {
  title: string; open: boolean; onMenu: () => void; menuRef: RefObject<HTMLButtonElement | null>; account?: ReactNode;
}) {
  const t = useT();
  const claimed = useTopBarTitleValue();
  return (
    <header className="mobile-bar">
      <div className="mobile-bar-side">
        <button ref={menuRef} type="button" className="icon-btn" aria-label={t("shell.menu")} aria-expanded={open}
          aria-controls="app-drawer" onClick={onMenu}>
          <span className="burger" aria-hidden="true"><span /><span /><span /></span>
        </button>
      </div>
      <span className="mobile-title">{claimed ?? title}</span>
      <div className="mobile-bar-side mobile-bar-end">
        <Link href="/search" className="icon-btn" aria-label={t("nav./search")}>
          <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true" focusable="false">
            <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="2" />
            <path d="M12.5 12.5 L17 17" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
          </svg>
        </Link>
        {account}
      </div>
    </header>
  );
}

export function BottomNav({ pathname, unread, chatUnread = 0 }: { pathname: string; unread: number; chatUnread?: number }) {
  const t = useT();
  return (
    <nav className="bottom-nav" aria-label={t("shell.primaryNav")}>
      <ul>
        {BOTTOM_NAV.map((n) => {
          const k = ROUTE_GLYPHS[n.href];
          const label = isMessageKey(n.label) ? t(n.label) : n.href;
          const count = n.href === "/notifications" ? unread : n.href === "/chats" ? chatUnread : 0;
          const showDot = count > 0;
          return (
            <li key={n.href}>
              <Link href={n.href} aria-current={isCurrent(pathname, n.href) ? "page" : undefined}>
                <span className="tab-icon">
                  <span className="tab-pill" aria-hidden="true" />
                  {k ? <Glyph k={k} size="md" /> : null}
                  {showDot && <span className="tab-dot" aria-hidden="true" />}
                </span>
                <span className="tab-label">{label}</span>
                {/* The name stays "<label>, N unread" from visible + hidden text (no aria-label that hides the label). */}
                {showDot && <span className="sr-only">, {t("shell.unread", { n: count })}</span>}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

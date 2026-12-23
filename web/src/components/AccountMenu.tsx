"use client";
/**
 * Account menu (redesign 2.3): the avatar at the right of the top bar opens a small popover with the member's name,
 * Settings, Account status, Help, the staff consoles (staff only; M58), keyboard shortcuts, the theme switch and Sign out. Non-modal: Escape, a tap outside
 * or navigating closes it, and focus goes back to the avatar.
 */
import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { useT } from "@/lib/i18n";
import { navLabel } from "./ShellSidebar";
import { visibleStaffNav } from "@/lib/nav";
import type { FeatureSet } from "@/lib/release";
import { Avatar } from "./kit/Avatar";
import { ThemeToggle } from "./ThemeToggle";
import { OPEN_SHORTCUTS_EVENT } from "./a11y/Shortcuts";

export function AccountMenu({ name, userId, pathname, onSignOut, isStaff = false, features }: {
  name: string; userId: string; pathname: string; onSignOut: () => void; isStaff?: boolean; features?: FeatureSet;
}) {
  const t = useT();
  const id = useId();
  const [openOn, setOpenOn] = useState<string | null>(null);
  const open = openOn === pathname; // navigating closes it
  const wrap = useRef<HTMLDivElement>(null);
  const btn = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpenOn(null);
      btn.current?.focus();
    };
    const onDown = (e: PointerEvent) => { if (!wrap.current?.contains(e.target as Node)) setOpenOn(null); };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onDown);
    return () => { document.removeEventListener("keydown", onKey); document.removeEventListener("pointerdown", onDown); };
  }, [open]);

  return (
    <div className="acct" ref={wrap}>
      <button ref={btn} type="button" className="acct-btn" aria-label={t("shell.account")} aria-expanded={open} aria-controls={`${id}-pop`}
        onClick={() => setOpenOn(open ? null : pathname)}>
        <Avatar name={name} userId={userId} size="sm" />
      </button>
      {open && (
        <div id={`${id}-pop`} className="acct-pop" role="group" aria-label={t("shell.account")}>
          <Link href="/profile" className="acct-head">
            <Avatar name={name} userId={userId} size="md" />
            <span className="acct-who"><span className="acct-name">{name}</span><span className="lbl">{t("shell.viewProfile")}</span></span>
          </Link>
          <ul className="acct-links">
            <li><Link href="/settings">{t("nav./settings")}</Link></li>
            <li><Link href="/account-status">{t("nav./account-status")}</Link></li>
            <li><Link href="/help">{t("nav./help")}</Link></li>
            {isStaff && visibleStaffNav(features).map((n) => <li key={n.href}><Link href={n.href}>{navLabel(t, n.href, n.label)}</Link></li>)}
            <li>
              <button type="button" onClick={() => { setOpenOn(null); window.dispatchEvent(new Event(OPEN_SHORTCUTS_EVENT)); }}>
                {t("shell.shortcuts")}
              </button>
            </li>
          </ul>
          <div className="acct-theme">
            <span className="lbl">{t("theme.label")}</span>
            <ThemeToggle variant="buttons" />
          </div>
          <button type="button" className="btn btn-sm acct-out" onClick={onSignOut}>{t("shell.signOut")}</button>
        </div>
      )}
    </div>
  );
}

"use client";
import Link from "next/link";
import { useState } from "react";
import { useT } from "@/lib/i18n";
import { IconButton } from "./kit";
import { Glyph } from "./Glyph";
import "@/styles/profile.css";

const KEY = "agora.onboardingReminder.dismissed";

/** Where the reminder belongs: Home, and the profile pages it is about. */
export function remindsOn(pathname: string): boolean {
  return pathname === "/home" || /^\/profile(\/|$)/.test(pathname);
}

/** After "I'll finish this later": a dismissible one-line reminder on Home and on profile pages (`remindsOn`); other
 * screens keep to their own subject. It lives in the shell, so it stays put between those pages. Dismissing hides it
 * for this tab session only; the saved progress stays on the server. */
export function OnboardingReminder({ show, pathname }: { show: boolean; pathname: string }) {
  const t = useT();
  const [hidden, setHidden] = useState(() => typeof window !== "undefined" && window.sessionStorage.getItem(KEY) === "1");
  if (!show || hidden || !remindsOn(pathname)) return null;
  return (
    <div>
    <aside className="ob-remind" aria-label={t("ob.reminder.label")}>
      <Glyph k="person" size="md" className="ob-remind-glyph" />
      <span className="ob-remind-text">{t("ob.reminder.text")}</span>
      <Link className="btn btn-sm" href="/onboarding">{t("ob.reminder.continue")}</Link>
      <IconButton label={t("ob.reminder.dismiss")} icon={<span aria-hidden="true" className="ob-remind-x">×</span>}
        onClick={() => { window.sessionStorage.setItem(KEY, "1"); setHidden(true); }} />
    </aside>
    </div>
  );
}

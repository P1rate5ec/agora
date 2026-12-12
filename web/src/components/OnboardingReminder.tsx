"use client";
import Link from "next/link";
import { useState } from "react";
import { useT } from "@/lib/i18n";
import { IconButton } from "./kit";
import { Glyph } from "./Glyph";
import "@/styles/profile.css";

const KEY = "agora.onboardingReminder.dismissed";

/** After "I'll finish this later": a dismissible reminder on every app page (home is owned elsewhere, so it lives in
 * the shell). Dismissing hides it for this tab session only; the saved progress stays on the server. */
export function OnboardingReminder({ show }: { show: boolean }) {
  const t = useT();
  const [hidden, setHidden] = useState(() => typeof window !== "undefined" && window.sessionStorage.getItem(KEY) === "1");
  if (!show || hidden) return null;
  return (
    <aside className="ob-remind" aria-label={t("ob.reminder.label")}>
      <Glyph k="person" size="md" className="ob-remind-glyph" />
      <span className="ob-remind-text">{t("ob.reminder.text")}</span>
      <Link className="btn btn-sm btn-primary" href="/onboarding">{t("ob.reminder.continue")}</Link>
      <IconButton label={t("ob.reminder.dismiss")} icon={<span aria-hidden="true" className="ob-remind-x">×</span>}
        onClick={() => { window.sessionStorage.setItem(KEY, "1"); setHidden(true); }} />
    </aside>
  );
}

"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Onboarding } from "@/components/Onboarding";
import { AgoraMark } from "@/components/AgoraMark";
import { MOTTO } from "@/components/ui";
import { LanguageSwitch } from "@/components/a11y/LanguageSwitch";
import { takeReturnTo } from "@/lib/auth/returnTo";
import { useT } from "@/lib/i18n";
import "@/styles/profile.css";

const AUTO_MS = 6000;

/** The warm finish: a check that draws itself, a welcome and the way into Discover (it also continues by itself
 * after a few seconds, so nobody is stuck on it). */
function Finished({ onGo }: { onGo: () => void }) {
  const t = useT();
  const btn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    btn.current?.focus();
    const id = setTimeout(onGo, AUTO_MS);
    return () => clearTimeout(id);
  }, [onGo]);
  return (
    <section className="ob-done" aria-labelledby="ob-done-h">
      <svg className="ob-done-check" viewBox="0 0 64 64" width="88" height="88" aria-hidden="true">
        <circle cx="32" cy="32" r="29" />
        <path d="M19 33l9 9 17-19" />
      </svg>
      <h1 id="ob-done-h">{t("ob.done.title")}</h1>
      <p className="ob-done-text">{t("ob.done.text")}</p>
      <button ref={btn} type="button" className="btn btn-primary btn-lg" onClick={onGo}>{t("ob.done.go")}<span className="arrow" aria-hidden="true">→</span></button>
      <p className="small muted" role="status">{t("ob.done.auto")}</p>
    </section>
  );
}

export default function OnboardingPage() {
  const router = useRouter();
  const [done, setDone] = useState(false);
  const went = useRef(false);
  const goDiscover = useCallback(() => {
    if (went.current) return;
    went.current = true;
    router.replace(takeReturnTo("/discover"));
  }, [router]);
  return (
    <main className="onboarding-page ob-page">
      <div className="ob-glow" aria-hidden="true" />
      <header className="onboarding-head ob-head">
        <span className="brand"><AgoraMark size={26} title="" className="mark" /><span className="word">Agora</span></span>
        <span className="row"><span className="motto-sm muted hide-sm" lang="ja">{MOTTO}</span><LanguageSwitch /></span>
      </header>
      {done ? <Finished onGo={goDiscover} /> : (
        // Back to where the member was going before the one-time steps (an invite link): straight there. Otherwise
        // the finish screen, then Discover. Put off: Home.
        <Onboarding onDone={() => {
          const dest = takeReturnTo("");
          if (dest) router.replace(dest);
          else setDone(true);
        }} onLater={() => router.replace(takeReturnTo("/home"))} />
      )}
    </main>
  );
}

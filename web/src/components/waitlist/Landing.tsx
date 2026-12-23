"use client";
import Link from "next/link";
import { AgoraMark } from "@/components/AgoraMark";
import { LanguageSwitch } from "@/components/a11y/LanguageSwitch";
import { LegalFooter } from "@/components/help/LegalFooter";
import { MOTTO, MOTTO_EN } from "@/components/ui";
import { useLang } from "@/lib/i18n";
import { WaitlistForm } from "./WaitlistForm";
import { WORDS } from "./wording";
import "@/styles/entry.css";

const MOTTO_FR = "Le libre marché des idées";

/** The public landing page for signed-out visitors: what Agora is, honestly, and the waitlist. */
export function Landing() {
  const [lang] = useLang();
  const w = WORDS[lang];
  const mottoTr = lang === "fr" ? MOTTO_FR : MOTTO_EN;
  return (
    <div className="entry">
      <div className="entry-glow" aria-hidden="true" />
      <a href="#waitlist" className="skip-link">{w.skip}</a>
      <header className="entry-top">
        <span className="brand"><AgoraMark size={26} title="" className="mark" /><span className="word">Agora</span></span>
        <span className="row">
          <span className="lbl hide-sm">{w.private}</span>
          <LanguageSwitch />
          <Link href="/signin" className="btn btn-sm">{w.signIn}</Link>
        </span>
      </header>
      <main>
        <section className="entry-hero" aria-labelledby="landing-title">
          <AgoraMark size={96} title="" className="entry-mark" />
          <h1 id="landing-title" className="entry-title">{w.title}</h1>
          <div className="entry-motto">
            <p className="jp" lang="ja">{MOTTO}</p>
            <p className="en">{mottoTr}.</p>
          </div>
          <p className="entry-lead">{w.lead}</p>
          <p className="entry-sub">{w.intro}</p>
          <div className="entry-ctas">
            <a href="#waitlist" className="btn btn-primary btn-lg">{w.formTitle}<span className="arrow" aria-hidden="true">↓</span></a>
            <Link href="/signin" className="btn btn-lg">{w.signIn}</Link>
          </div>
          <p className="small"><Link href="/invite">{w.haveInvite}</Link></p>
        </section>
        <section aria-labelledby="landing-how" className="entry-section">
          <h2 id="landing-how">{w.howTitle}</h2>
          <ul className="entry-facts">
            {w.how.map(([title, body]) => (
              <li key={title}><h3 className="v">{title}</h3><p className="small muted">{body}</p></li>
            ))}
          </ul>
        </section>
        <section id="waitlist" aria-labelledby="waitlist-title" className="entry-section entry-waitlist" tabIndex={-1}>
          <h2 id="waitlist-title">{w.formTitle}</h2>
          <WaitlistForm />
        </section>
      </main>
      <footer className="entry-foot">
        <span className="row"><AgoraMark size={18} title="" className="mark" /><span className="motto-sm" lang="ja">{MOTTO}</span><span className="small muted">{mottoTr}</span></span>
        <LegalFooter />
      </footer>
    </div>
  );
}

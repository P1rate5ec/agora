import Link from "next/link";
import type { ReactNode } from "react";
import { AgoraMark } from "@/components/AgoraMark";
import { MOTTO, MOTTO_EN } from "@/components/ui";
import { LegalFooter } from "./LegalFooter";
import { PublicBack, PublicNav } from "./PublicNav";
import "@/styles/entry.css";

/**
 * Frame for pages that work signed out (help, contact, status, legal): a slim header with the way home, a readable
 * column (max ~68 characters a line) and the legal footer; no signed-in shell.
 */
export function PublicPage({ label, children, back = { href: "/", label: "Agora" } }: {
  label: string; children: ReactNode; back?: { href: string; label: string };
}) {
  return (
    <div className="pub">
      <a href="#public-main" className="skip-link">Skip to content</a>
      <header className="pub-top">
        <Link href="/" className="brand" aria-label="Agora home">
          <AgoraMark size={26} title="" className="mark" /><span className="word">Agora</span>
        </Link>
        <PublicNav />
      </header>
      <main id="public-main" className="pub-main">
        <PublicBack href={back.href} label={back.label} />
        <span className="lbl">{label}</span>
        {children}
      </main>
      <footer className="pub-foot">
        <span className="row"><AgoraMark size={18} title="" className="mark" /><span className="motto-sm" lang="ja">{MOTTO}</span><span className="small muted">{MOTTO_EN}</span></span>
        <LegalFooter />
      </footer>
    </div>
  );
}

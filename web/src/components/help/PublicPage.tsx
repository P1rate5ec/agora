import Link from "next/link";
import type { ReactNode } from "react";
import { AgoraMark } from "@/components/AgoraMark";
import { MOTTO, MOTTO_EN } from "@/components/ui";
import { LegalFooter } from "./LegalFooter";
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
        <nav aria-label="Help">
          <Link href="/help">Help</Link>
          <Link href="/status">Status</Link>
          <Link href="/signin" className="btn btn-sm">Sign in</Link>
        </nav>
      </header>
      <main id="public-main" className="pub-main">
        <Link href={back.href} className="pub-back"><span aria-hidden="true">←</span> {back.label}</Link>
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

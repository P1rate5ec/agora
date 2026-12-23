"use client";
import { useEffect } from "react";
import { AgoraMark } from "@/components/AgoraMark";
import { useLang } from "@/lib/i18n";
import { digestOf, isStaleBuild } from "@/lib/crash";
import { restorePage } from "@/lib/restorePage";
import "@/styles/entry.css";

export interface ErrorPageProps { error: unknown; retry: () => void }

const WORDS = {
  en: { title: "Something went wrong", text: "This page could not be shown. Your account is not affected. Anything you had typed here and not sent may be lost.",
    retry: "Try again", home: "Go to the start page", contact: "Contact support", code: "Code for support" },
  fr: { title: "Un problème est survenu", text: "Cette page n’a pas pu s’afficher. Votre compte n’est pas touché. Ce que vous aviez écrit ici sans l’envoyer est peut-être perdu.",
    retry: "Réessayer", home: "Aller à la page d’accueil", contact: "Écrire au soutien", code: "Code pour le soutien" },
};

/** What every error page says. role=alert so it is read out the moment it replaces the page. The error itself is never
 * shown: only its digest, which support can look up. The links load a fresh page, because the running app is what failed. */
export function ErrorBody({ error, retry, as: Tag = "main" }: ErrorPageProps & { as?: "main" | "div" }) {
  const [lang] = useLang();
  const w = WORDS[lang];
  const digest = digestOf(error);
  useEffect(() => { restorePage(); }, []);
  useEffect(() => {
    const before = document.title;
    document.title = `${w.title} · Agora`;
    return () => { document.title = before; };
  }, [w.title]);
  return (
    <Tag className="nf">
      <div className="entry-glow" aria-hidden="true" />
      <AgoraMark size={72} title="" className="entry-mark" />
      <div role="alert" className="err-text">
        <h1>{w.title}</h1>
        <p>{w.text}</p>
      </div>
      <div className="row">
        <button type="button" className="btn btn-primary" onClick={() => (isStaleBuild(error) ? window.location.reload() : retry())}>{w.retry}</button>
        {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- a full load on purpose, see above */}
        <a className="btn" href="/">{w.home}</a>
        {/* eslint-disable-next-line @next/next/no-html-link-for-pages -- as above */}
        <a className="btn" href="/contact">{w.contact}</a>
      </div>
      {digest && <p className="small">{w.code}: <code>{digest}</code></p>}
    </Tag>
  );
}

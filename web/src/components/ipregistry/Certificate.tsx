"use client";
import type { ReactNode } from "react";
import s from "@/components/evidence/evidence.module.css";
import { formatAbsolute } from "@/lib/format";

export interface CertificateData { heading: string; title: string; rows: [string, ReactNode][]; people: string[]; peopleTitle: string; versions: { version: number; at: string; sha256: string | null; note: string }[]; sections?: { title: string; lines: string[] }[]; statement: string; chain?: string | null }

/** A page to print or save as PDF from the browser. Black on white, no navigation. */
export function Certificate({ d }: { d: CertificateData }) {
  return (
    <article className={s.sheet}>
      <div className={`${s.actions} ${s.noPrint}`} style={{ marginBottom: 24 }}><button type="button" className="btn btn-primary" onClick={() => window.print()}>Print or save as PDF</button></div>
      <p className={s.legend}>{d.heading}</p>
      <h2>{d.title}</h2>
      <dl className="kv">{d.rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      {d.people.length > 0 && <><h3>{d.peopleTitle}</h3><ul>{d.people.map((p, i) => <li key={i}>{p}</li>)}</ul></>}
      {d.sections?.filter((x) => x.lines.length).map((x) => <section key={x.title}><h3>{x.title}</h3><ul>{x.lines.map((l, i) => <li key={i}>{l}</li>)}</ul></section>)}
      <h3>Files</h3>
      <ul>{d.versions.map((v) => <li key={v.version}>Version {v.version}, sealed {formatAbsolute(v.at)}{v.note ? ` (${v.note})` : ""}<br /><span className={s.mono}>{v.sha256}</span></li>)}</ul>
      <h3>How to check it</h3>
      <p>Each line of letters and numbers above is the SHA-256 fingerprint of a file. Work out the fingerprint of the file you have, with any SHA-256 tool, and compare. If they are the same, it is the same file. The proof file that belongs to this page can be checked on Agora under Seals, Check a file.</p>
      {d.chain && <p className={s.mono}>Log entry {d.chain}</p>}
      <p className="small">{d.statement}</p>
      <p className="small">Printed {formatAbsolute(new Date())}. The page on Agora may have changed since.</p>
    </article>
  );
}

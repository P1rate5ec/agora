"use client";
import Link from "next/link";
import { VERDICTS, type Bridge, type Person, type Verdict } from "@/lib/api/rosetta";

function Outside({ href, children }: { href: string; children: React.ReactNode }) {
  return <a href={href} target="_blank" rel="noopener noreferrer nofollow">{children}<span className="sr-only"> (opens in a new tab)</span></a>;
}

function Who({ person }: { person: Person }) {
  if (person.kind === "member") {
    return <p>Someone on Agora works in this field: <Link href={`/profile/${encodeURIComponent(person.user_id)}`}>{person.display_name || "View profile"}</Link></p>;
  }
  return (
    <p>
      Who to read: {person.name}
      {person.orcid_url && <>, <Outside href={person.orcid_url}>ORCID page</Outside></>}
      {person.openalex_url && <>, <Outside href={person.openalex_url}>publications</Outside></>}
    </p>
  );
}

/** One place where another field may have solved the member's problem, with one-tap feedback. */
export function BridgeCard({ item, busy, onVerdict }: { item: Bridge; busy: boolean; onVerdict: (v: Verdict) => void }) {
  const head = `bridge-${item.key}`;
  return (
    <li className="card stack" aria-labelledby={head}>
      <h2 id={head} style={{ overflowWrap: "anywhere" }}>{item.problem}</h2>
      {item.your_term && item.their_term && (
        <p className="row" style={{ margin: 0 }}>
          <span className="tag">You call it: {item.your_term}</span>
          <span className="tag tag-accent">{item.paper.field || "They"} calls it: {item.their_term}</span>
        </p>
      )}
      {item.explanation && <p style={{ margin: 0 }}>{item.explanation}</p>}
      <p style={{ margin: 0, overflowWrap: "anywhere" }}>
        {item.paper.url ? <Outside href={item.paper.url}>{item.paper.title}</Outside> : item.paper.title}
        <span className="muted"> {[item.paper.field, item.paper.year].filter(Boolean).join(", ")}</span>
      </p>
      {item.person && <Who person={item.person} />}
      <div className="row" role="group" aria-label="Was this useful?">
        {VERDICTS.map((v) => (
          <button key={v.value} type="button" className={`btn btn-sm${item.feedback === v.value ? " btn-primary" : ""}`}
            aria-pressed={item.feedback === v.value} disabled={busy} onClick={() => onVerdict(v.value)}>{v.label}</button>
        ))}
      </div>
    </li>
  );
}

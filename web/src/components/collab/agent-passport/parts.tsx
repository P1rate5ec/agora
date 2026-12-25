"use client";
import { useEffect, useRef, useState } from "react";
import type { Passport, TestResult } from "@/lib/api/passport";
import { formatAbsolute, formatDay } from "@/lib/format";
import { Tags } from "@/components/ui";

export const errorText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong. Try again.");

/** Runs one action at a time and keeps its error for the screen. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(fn: () => Promise<unknown>): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    setError(null);
    try {
      await fn();
      return true;
    } catch (e) {
      setError(errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, setError, run };
}

/** The error, brought into view: the button that failed may be far down a long panel. */
export function Problem({ text }: { text: string | null }) {
  const ref = useRef<HTMLParagraphElement>(null);
  useEffect(() => { if (text) ref.current?.scrollIntoView?.({ block: "center" }); }, [text]);
  return text ? <p ref={ref} role="alert" className="alert alert-error">{text}</p> : null;
}

function Tests({ title, rows }: { title: string; rows: TestResult[] }) {
  if (!rows.length) return null;
  return (
    <div>
      <h4>{title}</h4>
      <ul>
        {rows.map((t, i) => (
          <li key={`${t.name}-${t.at}-${i}`}>{t.name}: {t.result}
            <span className="small muted"> · {t.agent_version ? `agent version ${t.agent_version}, ` : ""}{formatDay(t.at)}</span></li>
        ))}
      </ul>
    </div>
  );
}

/** What a stranger reads on a passport. `can`: the permissions in words (the owner's preview has them). */
export function PassportFacts({ doc, can }: { doc: Passport; can?: string[] }) {
  const tr = doc.track_record;
  const groups = doc.permissions.groups_may_post_count;
  return (
    <div className="stack" style={{ overflowWrap: "anywhere" }}>
      <div className="spread">
        <h3>{doc.name}</h3>
        <Tags label="Labels" items={["AI agent", doc.status === "active" ? "Working" : "Stopped"]} />
      </div>
      <p>Answers to <strong>{doc.owner.name}</strong>{doc.owner.kind === "pen_name" ? " (pen name)" : ""}.</p>
      {can && (
        <div>
          <h4>What it may do</h4>
          {can.length ? <ul>{can.map((c) => <li key={c}>{c}</li>)}</ul> : <p className="muted">Nothing right now.</p>}
        </div>
      )}
      <p>{groups ? `It may post in ${groups} ${groups === 1 ? "group" : "groups"}. The groups are not named.` : "It may not post in any group."}</p>
      <div>
        <h4>What it can never do</h4>
        <ul>{doc.permissions.never.map((n) => <li key={n}>{n}</li>)}</ul>
      </div>
      <Tests title="Tests passed" rows={doc.tests_passed} />
      <Tests title="Tests failed" rows={doc.tests_failed} />
      {!doc.tests_passed.length && !doc.tests_failed.length && <p className="muted">No tests recorded.</p>}
      <div>
        <h4>Record on Agora</h4>
        <ul>
          <li>Actions: {tr.actions}</li>
          <li>Requests its owner approved: {tr.approvals_granted}, refused: {tr.approvals_refused}</li>
          <li>Reports upheld against it: {tr.reports_upheld}</li>
        </ul>
      </div>
      <p className="small muted">Made {formatAbsolute(doc.issued_at)}. {doc.notice}</p>
    </div>
  );
}

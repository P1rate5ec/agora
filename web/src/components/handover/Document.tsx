"use client";
import { useState } from "react";
import { downloadMarkdown, handover, type Handover } from "@/lib/api/handover";
import { ConfirmButton } from "@/components/Confirm";
import { formatDate } from "@/lib/format";
import { DIVIDED, PLAIN_LIST, Problem, Prose, useAction } from "./common";

const SOURCE = { ai: "Written by AI", answers: "Built from your answers", edit: "Your edits" } as const;

/** The editor for the current draft. Remounted for each version, so the text box always starts from the server's. */
function Editor({ h, onChange, redraft, redrafting }: {
  h: Handover; onChange: (h: Handover) => void; redraft: () => void; redrafting: boolean;
}) {
  const [text, setText] = useState(h.draft ?? "");
  const { busy, error, run } = useAction();
  const unsaved = text.trim() !== (h.draft ?? "").trim();
  const filedCurrent = h.filed?.version === h.version && !unsaved;
  return (
    <div className="stack">
      <div className="field">
        <label htmlFor="ho-draft">Handover document</label>
        <textarea id="ho-draft" rows={18} style={{ minHeight: 360 }} maxLength={50000} value={text} onChange={(e) => setText(e.target.value)} />
        <p className="hint">{h.draft_by_ai ? "AI helped write this. Check every line before you file it. " : ""}
          Once filed, everyone in {h.group_name} can read it. If you delete your account later it stays with the group without your name.</p>
      </div>
      <Problem text={error} />
      <div className="row">
        <button type="button" className="btn" disabled={busy || !unsaved || !text.trim()}
          onClick={() => void run(async () => onChange(await handover.saveDraft(h.id, text, h.version)))}>Save changes</button>
        {!filedCurrent && !unsaved && (
          <ConfirmButton label={h.filed ? "File this version" : "File with the group"} danger={false} className="btn-primary"
            question={`Share this with everyone in ${h.group_name}?`} yesLabel="Yes, file it"
            onConfirm={async () => { await run(async () => onChange(await handover.decide(h.id, true, h.version))); }} />
        )}
        <button type="button" className="btn" disabled={redrafting || busy || unsaved} onClick={redraft}>{redrafting ? "Writing…" : "Make a new draft"}</button>
        <button type="button" className="btn btn-ghost" onClick={() => downloadMarkdown(h.title, text)}>Download as Markdown</button>
      </div>
      {unsaved && <p className="small muted" role="status">Save your changes before filing.</p>}
    </div>
  );
}

export function HandoverDocument({ h, onChange, onDeleted }: { h: Handover; onChange: (h: Handover) => void; onDeleted: () => void }) {
  const { busy, error, run } = useAction();
  const answered = h.turns.some((t) => t.a);
  const makeDraft = () => void run(async () => onChange(await handover.makeDraft(h.id)));
  return (
    <section className="card stack" aria-label="Document">
      <h2>Document</h2>
      {h.filed && (
        <p role="status" className="notice">
          Filed with {h.group_name}{h.filed.at ? ` on ${formatDate(h.filed.at)}` : ""}.
          {h.filed.version !== h.version ? " Your newer changes are private until you file them." : ""}
        </p>
      )}
      {h.status === "declined" ? <p className="muted">You discarded this handover. Nothing was shared.</p> : (
        <>
          {h.draft ? <Editor key={h.version} h={h} onChange={onChange} redraft={makeDraft} redrafting={busy} />
            : <p className="muted">{answered ? "Make a draft, then check and edit it." : "Answer at least one question to make a draft."}</p>}
          {h.ai_note && <p className="notice" role="note">{h.ai_note}</p>}
          <Problem text={error} />
          {!h.draft && (
            <div>
              <button type="button" className="btn btn-primary" disabled={busy || !answered} onClick={makeDraft}>{busy ? "Writing…" : "Make the draft"}</button>
            </div>
          )}
        </>
      )}
      {h.filed && (
        <details>
          <summary>What the group sees</summary>
          <Prose label="Filed document" text={h.filed.text} />
        </details>
      )}
      {h.versions.length > 1 && h.status !== "declined" && (
        <details>
          <summary>Earlier versions</summary>
          <ul className="stack" style={{ ...PLAIN_LIST, marginTop: 12 }}>
            {h.versions.filter((v) => v.version !== h.version).map((v, i) => (
              <li key={v.version} className="spread" style={DIVIDED(i)}>
                <span>Version {v.version}: {SOURCE[v.source]}</span>
                <button type="button" className="btn btn-sm btn-ghost" disabled={busy} aria-label={`Bring back version ${v.version}`}
                  onClick={() => void run(async () => onChange(await handover.restore(h.id, v.version)))}>Bring back</button>
              </li>
            ))}
          </ul>
        </details>
      )}
      <div className="row">
        {h.filed ? (
          <ConfirmButton label="Withdraw from the group" question="Remove the filed document from the group?" yesLabel="Yes, remove"
            onConfirm={async () => { await run(async () => { await handover.withdraw(h.group_id, h.id); onChange(await handover.get(h.id)); }); }} />
        ) : (
          <ConfirmButton label="Delete my notes" question="Delete your answers and drafts for good?" yesLabel="Yes, delete"
            onConfirm={async () => { if (await run(() => handover.remove(h.id))) onDeleted(); }} />
        )}
      </div>
    </section>
  );
}

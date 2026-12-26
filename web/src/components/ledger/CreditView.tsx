"use client";
import { useState } from "react";
import { Select } from "@/components/kit/Select";
import { toast } from "@/components/kit/Toast";
import { Async, EmptyState } from "@/components/ui";
import { ErrorLine, Next, useAct } from "@/components/evidence/parts";
import s from "@/components/evidence/evidence.module.css";
import { CONTRIBUTION_KINDS, KIND_LABEL, ledger, type Mapping } from "@/lib/api/ledger";
import { download } from "@/lib/browserCrypto";
import { useApi } from "@/lib/useApi";
import { RoleChecks } from "./RoleChecks";

const FORMATS = [["text", "Text"], ["json", "Data (JSON)"], ["jats", "For journals (JATS XML)"]] as const;

function MappingEditor({ groupId, m, onSaved }: { groupId: string; m: Mapping; onSaved: () => void }) {
  const [kind, setKind] = useState<string>("code");
  const [roles, setRoles] = useState<string[]>(m.mapping.code ?? []);
  const { busy, error, run } = useAct();
  return (
    <details className={`card ${s.tech}`}>
      <summary>Which work earns which role</summary>
      <div className="stack" style={{ marginTop: 12 }}>
        <p className="small muted flush">Roles come from CRediT, the list many journals use. {m.can_edit ? "Your group can change what each kind of work counts for." : "Group admins can change this."}</p>
        {m.can_edit ? (
          <>
            <div className="field"><label htmlFor="map-kind">Kind of work</label><Select id="map-kind" value={kind} onChange={(v) => { setKind(v); setRoles(m.mapping[v] ?? []); }} options={CONTRIBUTION_KINDS.map((k) => ({ value: k, label: KIND_LABEL[k] }))} /></div>
            <RoleChecks legend="Counts as" roles={m.roles} value={roles} onChange={setRoles} disabled={busy} />
            <ErrorLine text={error} />
            <div><button type="button" className="btn btn-sm" disabled={busy} onClick={() => void run(async () => { await ledger.setMapping(groupId, kind, roles); onSaved(); }, "Saved")}>Save</button></div>
          </>
        ) : <dl className="kv">{CONTRIBUTION_KINDS.map((k) => <div key={k}><dt>{KIND_LABEL[k]}</dt><dd>{m.mapping[k]?.join(", ") || "No role"}</dd></div>)}</dl>}
      </div>
    </details>
  );
}

/** Who did what, as a statement for a paper. */
export function CreditView({ groupId }: { groupId: string }) {
  const subjects = useApi(() => ledger.subjects(groupId), [groupId]);
  const [picked, setPicked] = useState("");
  const subject = picked || subjects.data?.[0]?.subject_id || "";
  const credit = useApi(() => (subject ? ledger.credit(groupId, subject) : Promise.resolve(null)), [groupId, subject]);
  const mapping = useApi(() => ledger.mapping(groupId), [groupId]);
  const { busy, error, run } = useAct();
  const save = (format: "text" | "json" | "jats") => run(async () => { const f = await ledger.creditFile(groupId, subject, format); download(new Blob([f.content], { type: f.media_type }), f.filename); });
  return (
    <div className="stack">
      <Async state={subjects} empty={(d) => !d.length} emptyState={<EmptyState k="honor" title="No credit to show yet" text="Log work first. The statement for your paper is made from it." />}>
        {(list) => <div className="field" style={{ maxWidth: 360 }}><label htmlFor="credit-subject">Project or paper</label><Select id="credit-subject" value={subject} onChange={setPicked} options={list.map((x) => ({ value: x.subject_id, label: x.label }))} /></div>}
      </Async>
      {subject && <Async state={credit}>
        {(c) => c && (
          <section className="card stack" aria-label="Contributor statement">
            <h2 className="flush">Contributor statement</h2>
            {(c.unconfirmed > 0 || c.disputed > 0) && <Next>{[c.unconfirmed && `${c.unconfirmed} ${c.unconfirmed === 1 ? "entry is" : "entries are"} not confirmed by anyone yet`,
              c.disputed && `${c.disputed} ${c.disputed === 1 ? "entry is" : "entries are"} left out because someone objects`].filter(Boolean).join(", and ")}. Settle that before you send the statement to a journal.</Next>}
            {c.authors.length ? <dl className="kv">{c.authors.map((a) => <div key={a.user_id}><dt style={{ textTransform: "none", letterSpacing: 0, fontSize: 14 }}>{a.name}</dt><dd>{a.roles.join(", ") || "No role yet"}</dd></div>)}</dl>
              : <p className="muted flush">Every entry is disputed or taken back.</p>}
            <p className="small muted flush">Ask every author to read it before you submit.</p>
            <ErrorLine text={error} />
            <div className={s.actions}>
              <button type="button" className="btn btn-sm" disabled={!c.statement} onClick={() => void navigator.clipboard.writeText(c.statement).then(() => toast("Copied"), () => toast({ message: "Copying was blocked. Download the text instead.", tone: "warning" }))}>Copy statement</button>
              {FORMATS.map(([f, l]) => <button key={f} type="button" className="btn btn-sm" disabled={busy || !c.authors.length} onClick={() => void save(f)}>Download: {l}</button>)}
            </div>
          </section>
        )}
      </Async>}
      {mapping.data && <MappingEditor groupId={groupId} m={mapping.data} onSaved={() => { mapping.reload(); credit.reload(); }} />}
    </div>
  );
}

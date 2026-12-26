"use client";
import { useState, type FormEvent } from "react";
import { SCOPE_KINDS, folklore, type ScopeKind } from "@/lib/api/folklore";
import { useApi } from "@/lib/useApi";
import { Select } from "@/components/kit/Select";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { useAction } from "@/components/story/useAction";
import { ActionStatus } from "@/components/story/ActionStatus";
import { STATUS, cap, scopeLabel } from "./labels";

export function MyStatements() {
  const scopes = useApi(() => folklore.scopes(), []);
  const mine = useApi(() => folklore.mine(), []);
  const [kind, setKind] = useState<ScopeKind>("method");
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const action = useAction();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const ok = await action.run(async () => {
      await folklore.submit(kind, name.trim(), text.trim());
      mine.reload();
    }, "Sent. Other insiders will be asked privately.");
    if (ok) setText("");
  };
  const none = scopes.data && scopes.data.scopes.length === 0;
  return (
    <div className="stack">
      <form className="card stack" onSubmit={submit} aria-labelledby="fo-add">
        <h2 id="fo-add">Write down something everyone in your area knows</h2>
        {none && <p className="notice">Only verified insiders can write. Sign in with your ORCID iD and import your papers in Settings, then come back.</p>}
        <div className="row">
          <div className="field" style={{ flex: "0 1 200px" }}>
            <label htmlFor="fo-k">About a</label>
            <Select id="fo-k" value={kind} onChange={(v) => setKind(v as ScopeKind)} options={SCOPE_KINDS.map((k) => ({ value: k, label: cap(k) }))} />
          </div>
          <div className="field" style={{ flex: "1 1 220px" }}>
            <label htmlFor="fo-n">Its name</label>
            <input id="fo-n" type="text" required maxLength={200} list="fo-scopes" value={name} onChange={(e) => setName(e.target.value)} />
            <datalist id="fo-scopes">{scopes.data?.scopes.map((s) => <option key={s} value={s} />)}</datalist>
          </div>
        </div>
        {!!scopes.data?.scopes.length && <p className="small muted">You can write about: {scopes.data.scopes.slice(0, 8).join(", ")}{scopes.data.scopes.length > 8 ? " and more" : ""}.</p>}
        <div className="field">
          <label htmlFor="fo-t">The unwritten rule</label>
          <textarea id="fo-t" rows={4} required minLength={10} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} aria-describedby="fo-hint" />
          <span id="fo-hint" className="hint">{text.length} of 1000. Write about practice, never about a person. We catch only some names, so do not name or describe anyone.</span>
        </div>
        <ActionStatus error={action.error} done={action.done} />
        <div><button type="submit" className="btn btn-primary" disabled={action.busy || !name.trim() || text.trim().length < 10}>{action.busy ? "Sending…" : "Send for checking"}</button></div>
        <p className="small muted">It appears once at least {scopes.data?.min_confirmations ?? 5} independent insiders confirm it. You are never named.</p>
      </form>
      <Async state={mine}>
        {(rows) => rows.length === 0 ? <EmptyState k="transmit" text="You have not written any statement yet." /> : (
          <ul className="stack plain" aria-label="My statements">
            {rows.map((s) => (
              <li key={s.id} className="card stack">
                <div className="spread">
                  <span className="small muted">{scopeLabel(s.scope)}</span>
                  <StatusTag status={s.status} label={STATUS[s.status].label} />
                </div>
                <p style={{ margin: 0, overflowWrap: "anywhere" }}>{s.text}</p>
                <p className="small muted" style={{ margin: 0 }}>
                  {STATUS[s.status].next}{s.confirmations ? ` Confirmed by ${s.confirmations} insiders.` : ""}
                  {s.enough_insiders === false ? " There are not yet enough insiders on Agora to confirm it. It stays here and newcomers will be asked." : ""}
                </p>
                {s.can_withdraw && <div><ConfirmButton label="Withdraw" question="Withdraw this statement for good?" yesLabel="Withdraw"
                  onConfirm={async () => { await action.run(async () => { await folklore.withdraw(s.id); mine.reload(); }, "Withdrawn."); }} /></div>}
              </li>
            ))}
          </ul>
        )}
      </Async>
    </div>
  );
}

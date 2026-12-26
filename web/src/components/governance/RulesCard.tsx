"use client";
import { useState } from "react";
import { CardTitle } from "@/components/kit";
import { Async } from "@/components/ui";
import { useAction } from "@/components/deals/parts";
import { governance, type Charter, type Template } from "@/lib/api/governance";
import type { ApiState } from "@/lib/useApi";
import { describeRules, templateLabel, TEMPLATES } from "./words";

/** How the group votes. An admin picks the first rules; after that only a vote changes them. */
export function RulesCard({ groupId, admin, state, onChangeRules }: { groupId: string; admin: boolean; state: ApiState<Charter>; onChangeRules: () => void }) {
  return (
    <Async state={state} skeletonCount={1}>
      {(c) => (
        <div className="stack">
          <section className="card stack" aria-labelledby="gov-rules">
            <CardTitle as="h2" id="gov-rules">{c.adopted ? templateLabel(c.template) : "The usual rules"}</CardTitle>
            {!c.adopted && <p className="muted">Your group has not chosen its own rules, so these apply.</p>}
            <dl className="gov-rules">{describeRules(c.rules).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
            {c.adopted && <div><button type="button" className="btn" onClick={onChangeRules}>Suggest other rules</button></div>}
            <p className="small muted">These are your group&rsquo;s own rules, not a legal document.</p>
          </section>
          {!c.adopted && (admin ? <Adopt groupId={groupId} onDone={state.reload} />
            : <p className="small muted">An admin of the group can choose the first rules. After that, changing them takes a vote.</p>)}
        </div>
      )}
    </Async>
  );
}

function Adopt({ groupId, onDone }: { groupId: string; onDone: () => void }) {
  const [pick, setPick] = useState<Template>("standard");
  const a = useAction();
  return (
    <form className="card stack" aria-label="Adopt a charter" onSubmit={(e) => { e.preventDefault(); void a.run(() => governance.adopt(groupId, pick)).then((ok) => { if (ok) onDone(); }); }}>
      <fieldset className="stack gov-choices">
        <legend>Choose your group&rsquo;s rules</legend>
        {TEMPLATES.map((t) => (
          <label key={t.value} className="gov-choice"><input type="radio" name="template" value={t.value} checked={pick === t.value} onChange={() => setPick(t.value)} />
            <span><strong>{t.label}</strong><span>{t.hint}</span></span></label>
        ))}
      </fieldset>
      {a.error && <p role="alert" className="alert alert-error">{a.error}</p>}
      <div><button type="submit" className="btn btn-primary" disabled={a.busy}>{a.busy ? "Saving…" : "Use these rules"}</button></div>
      <p className="small muted">You choose once. After that, changing the rules takes a vote.</p>
    </form>
  );
}

"use client";
// New group (Kimi 3.2): a stepped sheet: (1) name and purpose, (2) people you are connected with, (3) AI policy (only
// while the agents module is on). Same fields and safety defaults as before: humans only, private, AI posting is a
// separate opt-in (AiPolicyOptIns), only connections can be added.
import { useState, type FormEvent } from "react";
import { groups } from "@/lib/api";
import type { AiPolicy } from "@/lib/api/groups";
import type { Connection } from "@/lib/api/requests";
import { AiPolicyOptIns } from "@/components/AiPolicyOptIns";
import { Avatar, BottomSheet, toast } from "@/components/kit";
import "@/styles/chats.css";

type Step = "about" | "people" | "ai";

export function NewGroupSheet({ open, onClose, connections, agentsOn, onCreated }: {
  open: boolean; onClose: () => void; connections: Connection[]; agentsOn: boolean; onCreated: (id: string) => void;
}) {
  const steps: Step[] = agentsOn ? ["about", "people", "ai"] : ["about", "people"];
  const [step, setStep] = useState<Step>("about");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [policy, setPolicy] = useState<AiPolicy>("humans_only");
  const [picked, setPicked] = useState<string[]>([]);
  const [find, setFind] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const i = steps.indexOf(step);
  const last = i === steps.length - 1;

  function reset() {
    setStep("about"); setName(""); setDescription(""); setPolicy("humans_only"); setPicked([]); setFind(""); setError(null);
  }
  function close() {
    if (!busy) onClose();
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    if (!last) { setStep(steps[i + 1]!); return; }
    setBusy(true);
    setError(null);
    try {
      const g = await groups.create({ name: name.trim(), description: description.trim(), ai_policy: policy, member_ids: picked });
      toast({ message: `${g.name ?? name.trim()} created`, tone: "success" });
      reset();
      onCreated(g.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the group");
    } finally {
      setBusy(false);
    }
  }
  const shown = connections.filter((c) => !find.trim() || c.display_name.toLowerCase().includes(find.trim().toLowerCase()));
  const toggle = (id: string, on: boolean) => setPicked((p) => (on ? [...p, id] : p.filter((x) => x !== id)));
  const LABEL: Record<Step, string> = { about: "About", people: "People", ai: "AI policy" };

  return (
    <BottomSheet open={open} onClose={close} title="New group" size="auto" width={520}
      footer={
        <div className="sheet-foot">
          {i > 0 ? <button type="button" className="btn" onClick={() => setStep(steps[i - 1]!)} disabled={busy}>Back</button>
            : <button type="button" className="btn btn-ghost" onClick={close}>Cancel</button>}
          <button type="submit" form="new-group-form" className="btn btn-primary" disabled={busy || !name.trim()}>
            {last ? (busy ? "Creating…" : "Create group") : "Next"}
          </button>
        </div>
      }>
      <p className="sr-only" aria-live="polite">Step {i + 1} of {steps.length}: {LABEL[step]}</p>
      <ol className="stepper" aria-hidden="true">
        {steps.map((s, k) => <li key={s} className={k < i ? "is-done" : k === i ? "is-on" : undefined}>{LABEL[s]}</li>)}
      </ol>
      <form id="new-group-form" className="stack" onSubmit={submit} aria-label="New group">
        {step === "about" && (<>
          <div className="field">
            <label htmlFor="ng-name">Group name</label>
            <input id="ng-name" type="text" required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} autoFocus />
          </div>
          <div className="field">
            <label htmlFor="ng-desc">What is it for?</label>
            <textarea id="ng-desc" maxLength={2000} rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
          <p className="small muted flush">New groups are private: only people you invite can join. You can list it in the public directory later.</p>
        </>)}
        {step === "people" && (
          <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0 }}>
            <legend>Add people you are connected with</legend>
            {connections.length === 0 ? <p className="small muted">No connections yet. You can invite people later.</p> : (<>
              {connections.length > 5 && (
                <div className="field">
                  <label htmlFor="ng-find" className="sr-only">Search your connections</label>
                  <input id="ng-find" type="search" placeholder="Search your connections" value={find} onChange={(e) => setFind(e.target.value)} />
                </div>
              )}
              <ul className="pick-list">
                {shown.map((c) => (
                  <li key={c.user_id}>
                    <label>
                      <input type="checkbox" checked={picked.includes(c.user_id)} onChange={(e) => toggle(c.user_id, e.target.checked)} />
                      <Avatar name={c.display_name} userId={c.user_id} size="sm" />
                      <span>{c.display_name}</span>
                    </label>
                  </li>
                ))}
              </ul>
              <p className="small muted flush" aria-live="polite">{picked.length ? `${picked.length} selected` : "Nobody selected yet: you can invite people later."}</p>
            </>)}
          </fieldset>
        )}
        {step === "ai" && <AiPolicyOptIns idPrefix="ng-ai" value={policy} onChange={setPolicy} />}
        {last && <p className="small muted flush">Group chat is private to the group but not end-to-end encrypted.</p>}
        {error && <p role="alert" className="alert alert-error">{error}</p>}
      </form>
    </BottomSheet>
  );
}

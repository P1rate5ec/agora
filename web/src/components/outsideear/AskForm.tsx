"use client";
import { useMemo, useState, type FormEvent } from "react";
import { outsideear, type EarResources } from "@/lib/api/outsideear";
import { account } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { findIdentifying } from "@/lib/outsideear/identifying";
import { errText } from "@/lib/outsideear/words";
import { SegmentedControl, SwitchRow } from "@/components/kit";
import { IdentifyingHelper } from "./IdentifyingHelper";
import { PeopleToAvoid, type AvoidPerson } from "./PeopleToAvoid";

const MIN = 20, MAX = 4000;

/** Ask for advice. Nothing leaves the browser before "Send", and a question with identifying details or without anyone
 * to keep out needs a second, explicit yes. */
export function AskForm({ resources, onSent }: { resources: EarResources; onSent: () => void }) {
  const me = useApi(() => account.me().catch(() => null), []);
  const [text, setText] = useState("");
  const [topics, setTopics] = useState<string[]>([]);
  const [people, setPeople] = useState<AvoidPerson[]>([]);
  const [others, setOthers] = useState<string[]>([]);
  const [draft, setDraft] = useState("");
  const [verified, setVerified] = useState(true);
  const [name, setName] = useState("once");
  const [checking, setChecking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const myName = me.data?.display_name ?? "";
  const parties = useMemo(() => (draft.trim() && !others.includes(draft.trim()) ? [...others, draft.trim()] : others), [draft, others]);
  const known = useMemo(() => [myName, ...people.map((p) => p.name), ...parties], [myName, people, parties]);
  const flags = findIdentifying(text, known).length;
  const nobody = people.length + parties.length === 0;
  const edit = <T,>(set: (v: T) => void) => (v: T) => { set(v); setChecking(false); };

  function review(e: FormEvent) {
    e.preventDefault();
    setErr(null);
    if (!topics.length) return setErr("Choose at least one topic.");
    if (text.trim().length < MIN) return setErr(`Write a little more (at least ${MIN} characters).`);
    if (flags || nobody) return setChecking(true);
    void send();
  }
  async function send() {
    setBusy(true);
    setErr(null);
    try {
      await outsideear.ask({ situation: text.trim(), topics: topics.join(", "), named_parties: parties.slice(0, 20), named_people: people.map((p) => p.id),
        verified_only: verified, use_pen_name: name === "pen" });
      setText("");
      setPeople([]);
      setOthers([]);
      setDraft("");
      setTopics([]);
      setChecking(false);
      onSent();
    } catch (x) {
      setErr(errText(x));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card stack" onSubmit={review} aria-label="Ask a question">
      <h2>Ask a question</h2>
      <fieldset className="field">
        <legend>What is it about</legend>
        <div className="choice-grid">
          {resources.topics.map((t) => (
            <label key={t} className="check"><input type="checkbox" checked={topics.includes(t)}
              onChange={(e) => setTopics(e.target.checked ? [...topics, t] : topics.filter((x) => x !== t))} /> {t}</label>
          ))}
        </div>
      </fieldset>
      <PeopleToAvoid people={people} others={others} draft={draft} onPeople={edit(setPeople)} onOthers={edit(setOthers)} onDraft={edit(setDraft)} />
      <div className="field">
        <label htmlFor="oe-situation">What is happening</label>
        <textarea id="oe-situation" rows={8} maxLength={MAX} value={text} onChange={(e) => edit(setText)(e.target.value)} aria-describedby="oe-situation-hint"
          autoComplete="off" />
        <span id="oe-situation-hint" className="hint">Advisers read this word for word. Leave out names, places, dates, paper titles, and anything only your lab would know. {text.length} of {MAX}</span>
      </div>
      <IdentifyingHelper text={text} known={known} onChange={edit(setText)} />
      <div className="field">
        <span className="small">Name shown to the adviser who answers</span>
        <SegmentedControl label="Name shown to the adviser" value={name} onChange={setName} options={[{ value: "once", label: "One-time name" }, { value: "pen", label: "My pen name" }]} />
        <span className="hint">{name === "once" ? "Made up for this conversation and never used again. The safest choice."
          : "The same pen name you use elsewhere on Agora, with its badges. Anyone who has seen it before can connect the two."}</span>
      </div>
      <SwitchRow label="Only advisers whose seniority Agora has checked" checked={verified} onChange={(e) => setVerified(e.target.checked)}
        hint="Checked by our staff, or ten years of publications on a verified ORCID iD. Turned off, people who only say they are senior can answer too; they are marked." />
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {checking ? (
        <div className="alert alert-warning stack" role="group" aria-label="Check before sending">
          {nobody && <p><strong>You have not named anyone to keep out.</strong> We can only avoid people we know about: your supervisor could be offered this question.</p>}
          {flags > 0 && <p><strong>{flags === 1 ? "One detail" : `${flags} details`} above could identify you or someone else.</strong> Advisers will see {flags === 1 ? "it" : "them"} as written.</p>}
          <div className="row">
            <button type="button" className="btn btn-primary" onClick={() => setChecking(false)}>Go back and change it</button>
            <button type="button" className="btn" disabled={busy} onClick={() => void send()}>{busy ? "Sending…" : "Send it anyway"}</button>
          </div>
        </div>
      ) : <div><button className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : "Send"}</button></div>}
      <p className="small muted">You can ask three questions a week. The check above cannot see everything: read your text once as if you were your supervisor.</p>
    </form>
  );
}

"use client";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Async } from "@/components/ui";
import { useApi } from "@/lib/useApi";
import { manyhands, type Study } from "./api";
import { LabList } from "./Labs";
import { Results } from "./Results";
import { StudyForm } from "./StudyForm";
import { endOfDay, message } from "./text";

type Act = (fn: () => Promise<unknown>, done?: string) => Promise<void>;

function Invite({ study, act }: { study: Study; act: Act }) {
  const [invited, setInvited] = useState<{ user_id: string; name: string; why: string }[] | null>(null);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    await act(async () => setInvited((await manyhands.recruit(study.id, String(fd.get("q") ?? "").trim(), Number(fd.get("n") || 20))).invited));
  }
  return (
    <form className="card stack" onSubmit={submit} aria-label="Invite labs">
      <h2 className="gh">Invite labs</h2>
      <div className="field"><label htmlFor="mh-q">Who to look for (optional)</label>
        <input id="mh-q" name="q" maxLength={1000} placeholder="Methods, instruments, field" /></div>
      <div className="field"><label htmlFor="mh-n">How many people at most</label>
        <input id="mh-n" name="n" type="number" min={1} max={100} defaultValue={20} /></div>
      <div className="row"><button type="submit" className="btn">Find and invite</button></div>
      {invited && (invited.length
        ? <div role="status"><ul>{invited.map((p) => <li key={p.user_id}>Invited {p.name}{p.why ? `: ${p.why}` : ""}</li>)}</ul></div>
        : <p role="status" className="notice">Nobody new matched. Try other words.</p>)}
    </form>
  );
}

function Deadline({ study, act }: { study: Study; act: Act }) {
  const [day, setDay] = useState("");
  return (
    <form className="row" style={{ alignItems: "flex-end" }} aria-label="Move the deadline later"
      onSubmit={(e) => { e.preventDefault(); if (day) void act(() => manyhands.deadline(study.id, endOfDay(day)), "Deadline moved. The labs were told."); }}>
      <div className="field"><label htmlFor="mh-new-deadline">Later deadline</label>
        <input id="mh-new-deadline" type="date" required min={study.deadline?.slice(0, 10)} value={day} onChange={(e) => setDay(e.target.value)} /></div>
      <button type="submit" className="btn">Move deadline</button>
    </form>
  );
}

/** Everything only the proposer can do, by state. */
export function ProposerPanel({ study, reload }: { study: Study; reload: () => void }) {
  const router = useRouter();
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const labs = useApi(() => (study.status === "draft" ? Promise.resolve([]) : manyhands.labs(study.id)), [study.id, study.status, tick]);
  const running = study.status === "recruiting" || study.status === "closed";

  const act: Act = async (fn, done) => {
    setError(null);
    setNote(null);
    try {
      await fn();
      setNote(done ?? null);
      setTick((t) => t + 1);
      reload();
    } catch (e) { setError(message(e)); }
  };

  return (
    <section className="stack" aria-label="Run the study">
      {error && <p className="alert" role="alert">{error}</p>}
      {note && <p className="notice" role="status">{note}</p>}
      {!!study.problems?.length && (
        <div className="alert stack" role="alert">
          <p><strong>Some follow-ups did not work:</strong></p>
          <ul>{study.problems.map((p) => <li key={p.code}>{p.text}</li>)}</ul>
          {study.problems.some((p) => p.code !== "draft_no_group") &&
            <div className="row"><button type="button" className="btn btn-sm" onClick={() => void act(() => manyhands.action(study.id, "retry"), "Tried again.")}>Try again</button></div>}
        </div>
      )}
      {study.status === "draft" && (editing
        ? <StudyForm study={study} onCancel={() => setEditing(false)} onSaved={() => { setEditing(false); reload(); }} />
        : (
          <div className="row">
            <button type="button" className="btn" onClick={() => setEditing(true)}>Edit draft</button>
            <ConfirmButton label="Freeze and open to labs" className="btn-primary" danger={false} yesLabel="Yes, freeze it"
              question="After this the protocol, data fields and terms can never change. Ready?"
              onConfirm={() => act(() => manyhands.action(study.id, "freeze"), "Frozen. Labs can sign up now.")} />
            <ConfirmButton label="Delete draft" question="Delete this draft for good?" yesLabel="Delete"
              onConfirm={async () => {
                try { await manyhands.remove(study.id); router.push("/many-hands"); } catch (e) { setError(message(e)); }
              }} />
          </div>
        ))}
      {study.status !== "draft" && (
        <>
          <h2 className="gh">Labs</h2>
          <p className="hint">{study.status === "released" ? "Who signed, and whose data is in." : "You see who signed and whether data is in. You cannot see any data before release."}</p>
          <Async state={labs} skeleton="row">{(list) => <LabList labs={list} ethics={study.ethics_required} />}</Async>
        </>
      )}
      {study.status === "recruiting" && !study.past_deadline && study.labs_signed < study.target_labs && <Invite study={study} act={act} />}
      {running && (
        <div className="stack">
          <div className="row">
            {study.release_ready && <ConfirmButton label="Release results" className="btn-primary" danger={false} yesLabel="Release"
              question="Unseal and pool the data for you and the labs in it?" onConfirm={() => act(() => manyhands.release(study.id))} />}
            {study.status === "recruiting" && study.labs_signed >= study.min_labs && !study.past_deadline &&
              <ConfirmButton label="Close sign-ups" danger={false} question="Stop new labs from joining?" yesLabel="Close sign-ups"
                onConfirm={() => act(() => manyhands.action(study.id, "close-signups"), "Sign-ups closed.")} />}
            {study.status === "closed" && !study.release_ready && !study.past_deadline &&
              <button type="button" className="btn btn-sm" onClick={() => void act(() => manyhands.action(study.id, "reopen-signups"), "Sign-ups open again.")}>Reopen sign-ups</button>}
            {!study.release_ready && <AskButton label="Cancel study" prompt="Why? The labs are told." submitLabel="Cancel the study" danger required
              onSubmit={(why) => act(() => manyhands.cancel(study.id, why), "Study cancelled. No data will be pooled or shown.")} />}
          </div>
          {!study.release_ready && <Deadline study={study} act={act} />}
        </div>
      )}
      {study.status === "released" && <Results study={study} />}
    </section>
  );
}

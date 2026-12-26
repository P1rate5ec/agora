"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { requests } from "@/lib/api/requests";
import { frontdesk, type Desk, type DeskSettings, type Preview } from "@/lib/api/frontdesk";
import { useApi } from "@/lib/useApi";
import { useAction } from "@/lib/useAction";
import { ConfirmButton } from "@/components/Confirm";
import { SectionHeading, SegmentedControl, Select, SwitchRow, toast } from "@/components/kit";
import { AnswerText } from "./AnswerText";
import { WAITING_REASONS } from "./words";

/** How the desk works. Owners change it; helpers can only leave. */
export function Settings({ desk, onChange }: { desk: Desk; onChange: (d: Desk) => void }) {
  const router = useRouter();
  const act = useAction();
  const save = async (s: DeskSettings) => {
    const d = await act.run(() => frontdesk.settings(desk.id, s));
    if (d) { onChange(d); toast("Saved."); }
  };
  if (desk.role !== "owner") {
    return (
      <section className="card stack">
        <p>You help on this desk. {desk.desk_owner?.display_name || "Its owner"} decides how it works.</p>
        {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
        <div><ConfirmButton label="Stop helping" question="Leave this desk?" yesLabel="Leave" onConfirm={async () => { if (await act.run(async () => { await frontdesk.leave(desk.id); return true; })) router.push("/front-desk"); }} /></div>
      </section>
    );
  }
  return (
    <div className="stack">
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      <section className="card stack">
        <SectionHeading glyph="person">You</SectionHeading>
        <SwitchRow label="I am away" hint="Readers see your message. Questions wait, and you hear about them when you are back." checked={Boolean(desk.away)} disabled={act.busy} onChange={(e) => void save({ away: e.target.checked })} />
        {desk.away && <AwayMessage key={desk.away_message ?? ""} value={desk.away_message ?? ""} busy={act.busy} onSave={(away_message) => save({ away_message })} />}
        <div className="field">
          <span className="lbl lbl-ink">Tell me about new questions</span>
          <SegmentedControl label="Tell me about new questions" value={desk.digest ?? "instant"} onChange={(v) => void save({ digest: v as "instant" | "daily" })} options={[{ value: "instant", label: "Right away" }, { value: "daily", label: "Once a day" }]} />
          {(desk.digest === "daily" || desk.away) && (desk.waiting ?? 0) > 0 && (
            <div><button type="button" className="btn btn-sm" disabled={act.busy} onClick={async () => {
              const r = await act.run(() => frontdesk.sendDigest(desk.id));
              if (r) toast(r.sent > 0 ? "Sent to your alerts." : "Nothing new since the last summary.");
            }}>Send me a summary now</button></div>
          )}
        </div>
      </section>
      <section className="card stack">
        <SectionHeading glyph="outside">Readers</SectionHeading>
        <SwitchRow label="People without an Agora account may ask" hint="Off: only signed-in members can ask. Everyone can still read the page." checked={desk.allow_anonymous !== false} disabled={act.busy} onChange={(e) => void save({ allow_anonymous: e.target.checked })} />
      </section>
      <AiSettings desk={desk} busy={act.busy} save={save} />
      <Helpers desk={desk} onChange={onChange} />
      <section className="card stack">
        <SectionHeading glyph="shut">Close the desk</SectionHeading>
        <p className="small muted">The page, all notes and all questions are deleted. This cannot be undone.</p>
        <div><ConfirmButton label="Close this desk" question="Delete the page, its notes and its questions for good?" yesLabel="Close and delete" disabled={desk.status === "taken_down"}
          onConfirm={async () => { if (await act.run(async () => { await frontdesk.close(desk.id); return true; })) { toast("The desk is closed."); router.push("/front-desk"); } }} /></div>
        {desk.status === "taken_down" && <p className="small muted">A desk that moderators took down can only be removed by <Link href="/help">support</Link>.</p>}
      </section>
    </div>
  );
}

function AwayMessage({ value, busy, onSave }: { value: string; busy: boolean; onSave: (v: string) => Promise<void> }) {
  const [text, setText] = useState(value);
  return (
    <form className="field" onSubmit={(e) => { e.preventDefault(); void onSave(text.trim()); }}>
      <label htmlFor="fd-away">Message for readers</label>
      <textarea id="fd-away" rows={2} maxLength={500} value={text} onChange={(e) => setText(e.target.value)} placeholder="On fieldwork until September." />
      <div><button type="submit" className="btn btn-sm" disabled={busy || text.trim() === value}>Save message</button></div>
    </form>
  );
}

function AiSettings({ desk, busy, save }: { desk: Desk; busy: boolean; save: (s: DeskSettings) => Promise<void> }) {
  const need = desk.approve_first ?? 0;
  const left = Math.max(0, need - (desk.approved_count ?? 0));
  if (!desk.ai_ready) {
    return (
      <section className="card stack">
        <SectionHeading glyph="proxy">AI answers</SectionHeading>
        <p className="small muted">AI answers are not available on Agora right now. Every question comes to you, and nothing is sent to an AI.</p>
        {desk.ai_answers_wanted && <SwitchRow label="Use AI answers when they are available" checked disabled={busy} onChange={() => void save({ ai_answers: false })} />}
      </section>
    );
  }
  return (
    <section className="card stack">
      <SectionHeading glyph="proxy">AI answers</SectionHeading>
      <SwitchRow label="Let an AI answer first" hint="It uses only the abstract and the notes readers may see. When it is not sure, the question comes to you. Its answers always say they are AI." checked={Boolean(desk.ai_answers_wanted)} disabled={busy} onChange={(e) => void save({ ai_answers: e.target.checked })} />
      {desk.ai_answers_wanted && (
        <>
          <div className="field">
            <label htmlFor="fd-first">I approve the first</label>
            <Select id="fd-first" value={String(need)} onChange={(v) => void save({ approve_first: Number(v) })}
              options={[...new Set([0, 5, 10, 20, 50, need])].sort((a, b) => a - b).map((n) => ({ value: String(n), label: n === 0 ? "None: the AI answers right away" : `${n} answers` }))} />
            <p className="hint">{left > 0 ? `${left} more to approve before the AI answers readers by itself.` : "The AI answers readers by itself."}</p>
          </div>
          <TryIt desk={desk} />
        </>
      )}
    </section>
  );
}

function TryIt({ desk }: { desk: Desk }) {
  const [text, setText] = useState("");
  const [out, setOut] = useState<Preview | null>(null);
  const act = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    setOut(null);
    const r = await act.run(() => frontdesk.preview(desk.id, text.trim()));
    if (r) setOut(r);
  }
  return (
    <form className="field" onSubmit={submit}>
      <label htmlFor="fd-try">Try a question</label>
      <textarea id="fd-try" rows={2} maxLength={2000} required value={text} onChange={(e) => setText(e.target.value)} aria-describedby="fd-try-h" />
      <p id="fd-try-h" className="hint">See what the AI would write. Nothing is saved or shown to anyone.</p>
      <div><button type="submit" className="btn btn-sm" disabled={act.busy || !text.trim()}>{act.busy ? "Asking…" : "Try it"}</button></div>
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      {out && (
        <div role="status" className="stack">
          {out.answer && <AnswerText answer={out.answer} by="desk" label={out.sources.length ? `From: ${out.sources.join(", ")}` : ""} />}
          {!out.answered && <p className="small">{out.reason === "needs_approval" ? "This would wait for your approval." : `This would come to you. ${WAITING_REASONS[out.reason] ?? ""}`}</p>}
        </div>
      )}
    </form>
  );
}

function Helpers({ desk, onChange }: { desk: Desk; onChange: (d: Desk) => void }) {
  const people = useApi(() => requests.connections(), []);
  const act = useAction();
  const [who, setWho] = useState("");
  const staff = desk.staff ?? [];
  const free = (people.data ?? []).filter((c) => !staff.some((s) => s.user_id === c.user_id));
  return (
    <section className="card stack">
      <SectionHeading glyph="cooperate">Helpers</SectionHeading>
      <p className="small muted">A co-author can answer with you. Helpers see all notes, private ones too.</p>
      {act.error && <p role="alert" className="alert alert-error small">{act.error}</p>}
      {staff.map((s) => (
        <div key={s.user_id} className="spread">
          <span><Link href={`/profile/${encodeURIComponent(s.user_id)}`}>{s.display_name || "Member"}</Link>{!s.accepted && <span className="small muted"> · has not answered yet</span>}</span>
          <ConfirmButton label={s.accepted ? "Remove" : "Cancel invitation"} question={`${s.accepted ? "Remove" : "Uninvite"} ${s.display_name || "this member"}?`} yesLabel={s.accepted ? "Remove" : "Cancel invitation"} onConfirm={async () => {
            const d = await act.run(() => frontdesk.removeHelper(desk.id, s.user_id));
            if (d && "id" in d) onChange(d);
          }} />
        </div>
      ))}
      <div className="field">
        <label htmlFor="fd-helper">Invite a connection</label>
        <Select id="fd-helper" value={who} onChange={setWho} options={[{ value: "", label: people.loading ? "Loading…" : free.length ? "Choose a person" : "No one to invite yet", disabled: true },
          ...free.map((c) => ({ value: c.user_id, label: c.display_name }))]} />
        {!people.loading && free.length === 0 && <p className="hint">Helpers are people you are connected with on Agora.</p>}
        <div><button type="button" className="btn btn-sm" disabled={!who || act.busy} onClick={async () => {
          const d = await act.run(() => frontdesk.invite(desk.id, who));
          if (d) { setWho(""); onChange(d); toast("Invited. They decide whether to help."); }
        }}>Invite</button></div>
      </div>
    </section>
  );
}

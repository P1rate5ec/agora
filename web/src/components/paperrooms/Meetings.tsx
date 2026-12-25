"use client";
import Link from "next/link";
import { useState } from "react";
import { paperrooms, type Club, type Meeting } from "@/lib/api/paperrooms";
import { formatAbsolute } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet, Select, SectionHeading, TimeField } from "@/components/kit";
import { PaperTitle, PlainList, Said, byline } from "./parts";
import { useAct } from "./useAct";

const pad = (n: number) => String(n).padStart(2, "0");
/** Local calendar day and time of an instant, for the pickers. */
const parts = (at: Date) => ({ day: `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())}`, time: `${pad(at.getHours())}:${pad(at.getMinutes())}` });
/** The member's own wall-clock choice as an instant (the browser knows about clock changes). */
export const toInstant = (day: string, time: string): string => new Date(`${day}T${time}:00`).toISOString();
const link = (m: Meeting) => `/meet/journalclub/${encodeURIComponent(m.id)}`;
const soon = (m: Meeting, now: number) => new Date(m.start_at).getTime() - now < 15 * 60_000;

export function Meetings({ club, running, reload }: { club: Club; running: boolean; reload: () => void }) {
  const [now] = useState(() => Date.now());
  const [picking, setPicking] = useState<Meeting | "new" | null>(null);
  const act = useAct();
  const coming = club.sessions.filter((s) => s.status === "scheduled");
  const past = club.sessions.filter((s) => s.status === "done");
  const organise = running && club.is_organiser;
  const done = (yes: boolean) => { if (yes) { setPicking(null); reload(); } };
  return (
    <section className="stack" aria-labelledby="meet-h">
      <SectionHeading id="meet-h" glyph="group">Meetings</SectionHeading>
      {coming.length === 0 && <p className="muted">{!running ? "No meetings planned." : club.auto_schedule ? "Agora will plan the next meeting soon." : club.is_organiser ? "No meeting planned yet. Pick a time." : "No meeting planned yet. The organiser picks a time."}</p>}
      {coming.length > 0 && (
        <PlainList label="Coming meetings">
          {coming.map((m) => (
            <li key={m.id} className="card stack">
              <div>
                <p className="pr-paper"><time dateTime={m.start_at}>{formatAbsolute(m.start_at)}</time></p>
                <p className="small muted">Your time. {m.suits_me ? "" : "Outside your usual hours. "}{m.people > 1 ? `Suits ${m.fit} of ${m.people} people.` : ""}</p>
                <p>{m.paper ? <PaperTitle title={m.paper.title} url={m.paper.url} /> : <span className="muted">The paper with the most votes will be read.</span>}</p>
                {m.paper && <p className="small muted">{byline(m.paper.authors, m.paper.year)}</p>}
              </div>
              <div className="row">
                <Link className={`btn btn-sm${soon(m, now) ? " btn-primary" : ""}`} href={link(m)}>Join the video call</Link>
                {organise && <button type="button" className="btn btn-sm" onClick={() => setPicking(m)}>Move or change</button>}
                {organise && <ConfirmButton label="Cancel it" danger={false} className="btn-sm btn-ghost" question="Cancel this meeting? Everyone is told." yesLabel="Cancel the meeting" onConfirm={() => act.run(() => paperrooms.cancelMeeting(m.id)).then(done)} />}
              </div>
            </li>
          ))}
        </PlainList>
      )}
      {organise && (
        <div className="row">
          <button type="button" className={`btn${coming.length ? "" : " btn-primary"}`} onClick={() => setPicking("new")}>{coming.length ? "Set another meeting" : "Set a meeting"}</button>
          {coming.length === 0 && <button type="button" className="btn" disabled={act.busy} onClick={() => void act.run(async () => {
            const r = await paperrooms.scheduleFair(club.id);
            if (!r.session_id) throw new Error("No time suits enough people. Please pick one yourself.");
          }).then(done)}>{act.busy ? "Looking…" : "Let Agora pick"}</button>}
        </div>
      )}
      <Said err={act.err} />
      {past.length > 0 && (
        <details><summary>Earlier meetings</summary>
          <ul className="pr-people pr-pad" aria-label="Earlier meetings">{past.map((m) => <li key={m.id}><span className="small muted">{formatAbsolute(m.start_at)}</span><br />{m.paper ? <PaperTitle title={m.paper.title} url={m.paper.url} /> : "No paper"}</li>)}</ul>
        </details>
      )}
      <BottomSheet open={picking !== null} onClose={() => setPicking(null)} title={picking === "new" ? "Set a meeting" : "Move or change the meeting"} description="Everyone in the club gets a notification.">
        {picking && <PickTime club={club} meeting={picking === "new" ? null : picking} onDone={() => done(true)} />}
      </BottomSheet>
    </section>
  );
}

function PickTime({ club, meeting, onDone }: { club: Club; meeting: Meeting | null; onDone: () => void }) {
  const times = useApi(() => paperrooms.times(club.id), [club.id]);
  const act = useAct();
  const [at, setAt] = useState(() => {
    if (meeting) return parts(new Date(meeting.start_at));
    const d = new Date(Date.now() + 7 * 86400_000);
    d.setHours(15, 0, 0, 0);
    return parts(d);
  });
  const current = meeting?.paper_id ?? "";
  const [paper, setPaper] = useState(current);
  const papers = [{ value: "", label: "The one with the most votes" }, ...(meeting?.paper ? [{ value: meeting.paper.id, label: meeting.paper.title }] : []), ...club.queue.map((p) => ({ value: p.id, label: p.title }))];
  function save() {
    const start_at = toInstant(at.day, at.time);
    void act.run(() => meeting ? paperrooms.changeMeeting(meeting.id, { start_at, ...(paper && paper !== current ? { paper_id: paper } : {}) })
      : paperrooms.setMeeting(club.id, start_at, paper || undefined)).then((yes) => { if (yes) onDone(); });
  }
  return (
    <form className="stack" aria-label="Pick a time" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <Async state={times} empty={(t) => t.length === 0} emptyState={<p className="small muted">No time suits everyone&rsquo;s day. Pick one yourself.</p>} skeleton="card" skeletonCount={1}>
        {(list) => (
          <div className="stack" role="group" aria-label="Times that suit most people">
            <p className="small">Times that suit most people:</p>
            {list.map((t) => {
              const p = parts(new Date(t.start_at));
              const on = p.day === at.day && p.time === at.time;
              return <button key={t.start_at} type="button" className={`btn btn-sm pr-time${on ? " btn-primary" : ""}`} aria-pressed={on} onClick={() => setAt(p)}>
                <span>{formatAbsolute(t.start_at)}</span><span>{t.suits} of {t.people}{t.suits_me ? "" : ", not you"}</span></button>;
            })}
          </div>
        )}
      </Async>
      <div className="pr-two">
        <div className="field"><label htmlFor="pt-day">Day</label><input id="pt-day" type="date" required value={at.day} min={parts(new Date()).day} onChange={(e) => setAt({ ...at, day: e.target.value })} /></div>
        <div className="field"><label htmlFor="pt-time">Time (yours)</label><TimeField id="pt-time" value={at.time} onChange={(time) => setAt({ ...at, time })} step={15} /></div>
      </div>
      {papers.length > 1 && <div className="field"><label htmlFor="pt-paper">Paper</label><Select id="pt-paper" value={paper} onChange={setPaper} options={meeting?.paper ? papers.slice(1) : papers} /></div>}
      <Said err={act.err} />
      <div><button className="btn btn-primary" disabled={act.busy || !at.day}>{act.busy ? "Saving…" : meeting ? "Save" : "Set the meeting"}</button></div>
    </form>
  );
}

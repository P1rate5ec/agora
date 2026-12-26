"use client";
import Link from "next/link";
import { useState } from "react";
import { CADENCE, paperrooms, type Cadence, type Club, type ClubChange, type QueuedPaper } from "@/lib/api/paperrooms";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState, PageHeader } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet, Select, SectionHeading, SwitchRow } from "@/components/kit";
import { CADENCES, LENGTHS, myZone } from "./ClubList";
import { Meetings } from "./Meetings";
import { DetailsFields, PaperTitle, PlainList, Said, byline, readDetails } from "./parts";
import { useAct } from "./useAct";
import { ReportContent } from "@/components/ReportContent";

const BACK = { href: "/paper-rooms?tab=clubs", label: "Journal clubs" };

export function ClubPage({ id }: { id: string }) {
  const state = useApi(() => paperrooms.club(id), [id]);
  if (state.error === "not found" || state.error === "club not found") {
    return <><PageHeader title="Journal club" back={BACK} /><EmptyState k="lack" title="This club is not open to you" text="Only people in its group can see it." actions={[{ label: "My journal clubs", href: "/paper-rooms?tab=clubs" }]} /></>;
  }
  return <Async state={state} skeletonCount={3}>{(c) => <Inside club={c} reload={state.reload} />}</Async>;
}

function Inside({ club, reload }: { club: Club; reload: () => void }) {
  const [settings, setSettings] = useState(false);
  const act = useAct();
  const running = club.active && !club.archived;
  return (
    <>
      <PageHeader title={club.name} showTitleOnPhone topBarTitle="Journal club" showSubtitleOnPhone back={BACK} subtitle={`${CADENCE[club.cadence]} · ${club.people} ${club.people === 1 ? "person" : "people"}`}
        actions={<><Link className="btn" href={`/chats/${encodeURIComponent(club.group_id)}`}>Open the chat</Link>
          {club.is_organiser && !club.archived && <button type="button" className="btn" onClick={() => setSettings(true)}>Settings</button>}</>} />
      <div className="stack pr-gap pr-narrow">
        <p className="small muted">In the group {club.group_name}. <Link href={`/paper-rooms/map/${encodeURIComponent(club.group_id)}`}>See its reading map</Link></p>
        <div><ReportContent surface="paperrooms:club" id={club.id} what="this club's name" mine={club.is_organiser} /></div>
        {!running && <p className="notice" role="note">{club.archived ? "This group is archived. You can read, but nothing can change." : "This club has ended."}</p>}
        <Meetings club={club} running={running} reload={reload} />
        <ReadingList club={club} running={running} reload={reload} />
        {running && (
          <SwitchRow label="Remind me about meetings" hint="A day before and an hour before." checked={!club.reminders_muted} disabled={act.busy}
            onChange={(e) => { const on = e.target.checked; void act.run(() => paperrooms.muteReminders(club.id, !on)).then((yes) => { if (yes) reload(); }); }} />
        )}
        <Said err={act.err} />
      </div>
      <BottomSheet open={settings} onClose={() => setSettings(false)} title="Club settings"><Settings club={club} onSaved={() => { setSettings(false); reload(); }} /></BottomSheet>
    </>
  );
}

function ReadingList({ club, running, reload }: { club: Club; running: boolean; reload: () => void }) {
  const act = useAct();
  const [typing, setTyping] = useState(false);
  const done = (yes: boolean) => { if (yes) { setTyping(false); reload(); } return yes; };
  const vote = (p: QueuedPaper) => void act.run(() => paperrooms.vote(p.id, !p.voted)).then(done);
  return (
    <section className="stack" aria-labelledby="queue-h">
      <SectionHeading id="queue-h" glyph="publish">Reading list</SectionHeading>
      {club.queue.length === 0 ? <p className="muted">No papers waiting. {running ? "Suggest one below." : ""}</p> : (
        <PlainList label="Papers waiting to be read">
          {club.queue.map((p) => (
            <li key={p.id} className="card spread">
              <div className="pr-grow"><p className="pr-paper"><PaperTitle title={p.title} url={p.url} /></p>
                <p className="small muted">{byline(p.authors, p.year)}</p>
                <p className="small muted">Suggested by {p.by === "You" ? "you" : p.by}</p></div>
              <div className="row">
                <button type="button" className={`btn btn-sm${p.voted ? " btn-primary" : ""}`} aria-pressed={p.voted} disabled={!running || act.busy} aria-label={`Vote for ${p.title}, ${p.votes} ${p.votes === 1 ? "vote" : "votes"}`} onClick={() => vote(p)}>{p.voted ? "Voted" : "Vote"} · {p.votes}</button>
                <ReportContent surface="paperrooms:paper" id={p.id} what="this paper" mine={p.by === "You"} />
                {p.can_remove && running && <ConfirmButton label="Remove" className="btn-sm btn-ghost" question="Remove this paper?" yesLabel="Remove" onConfirm={() => act.run(() => paperrooms.removePaper(p.id)).then(done).then(() => undefined)} />}
              </div>
            </li>
          ))}
        </PlainList>
      )}
      {running && (typing ? (
        <form className="stack card" aria-label="Type in a paper" onSubmit={(e) => { e.preventDefault(); const details = readDetails(e.currentTarget); void act.run(() => paperrooms.suggestPaper(club.id, { details })).then(done); }}>
          <DetailsFields id="q-new" />
          <div className="row"><button className="btn btn-primary btn-sm" disabled={act.busy}>{act.busy ? "Adding…" : "Add"}</button><button type="button" className="btn btn-sm btn-ghost" onClick={() => setTyping(false)}>Cancel</button></div>
        </form>
      ) : (
        <form className="pr-find" aria-label="Suggest a paper" onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const identifier = String(new FormData(form).get("identifier") ?? "").trim();
          void act.run(() => paperrooms.suggestPaper(club.id, { identifier })).then((yes) => { if (yes) form.reset(); return done(yes); });
        }}>
          <div className="field pr-grow"><label htmlFor="q-id">Suggest a paper</label><input id="q-id" name="identifier" required maxLength={300} placeholder="Link, DOI or arXiv number" autoComplete="off" /></div>
          <button className="btn" disabled={act.busy}>{act.busy ? "Adding…" : "Add"}</button>
          <button type="button" className="btn btn-ghost" onClick={() => setTyping(true)}>It has no link</button>
        </form>
      ))}
      <Said err={act.err} />
    </section>
  );
}

const hour = (h: number) => ({ value: String(h), label: new Date(2026, 0, 1, Math.floor(h) % 24, (h % 1) * 60).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }) });
const HOURS = Array.from({ length: 25 }, (_, h) => h);

function Settings({ club, onSaved }: { club: Club; onSaved: () => void }) {
  const act = useAct();
  const [v, setV] = useState({ cadence: club.cadence, duration: String(club.duration_min), from: String(club.wake_start), to: String(club.wake_end), auto: club.auto_schedule, zone: club.timezone });
  const set = (k: keyof typeof v) => (x: string | boolean) => setV((o) => ({ ...o, [k]: x }));
  const zones = [...new Set([club.timezone, myZone(), "UTC"])];
  const lengths = LENGTHS.some((l) => l.value === v.duration) ? LENGTHS : [{ value: v.duration, label: `${v.duration} minutes` }, ...LENGTHS];
  const save = (body: ClubChange) => act.run(() => paperrooms.changeClub(club.id, body)).then((yes) => { if (yes) onSaved(); });
  return (
    <form className="stack" aria-label="Club settings" onSubmit={(e) => {
      e.preventDefault();
      void save({ name: String(new FormData(e.currentTarget).get("name") ?? "").trim(), cadence: v.cadence as Cadence, duration_min: Number(v.duration), wake_start: Number(v.from), wake_end: Number(v.to), auto_schedule: v.auto, timezone: v.zone });
    }}>
      <div className="field"><label htmlFor="cs-name">Name</label><input id="cs-name" name="name" defaultValue={club.name} required maxLength={200} /></div>
      <div className="field"><label htmlFor="cs-cad">How often</label><Select id="cs-cad" value={v.cadence} onChange={set("cadence")} options={CADENCES} /></div>
      <div className="field"><label htmlFor="cs-len">How long</label><Select id="cs-len" value={v.duration} onChange={set("duration")} options={lengths} /></div>
      <SwitchRow label="Find times by itself" hint="Plans each next meeting when most people are awake." checked={v.auto} onChange={(e) => set("auto")(e.target.checked)} />
      <fieldset className="stack"><legend>Suggested times</legend>
        <p className="small muted">Only suggest times that fall between these hours, wherever each person lives.</p>
        <div className="pr-two">
          <div className="field"><label htmlFor="cs-from">Not before</label><Select id="cs-from" value={v.from} onChange={set("from")} options={[...new Set([club.wake_start, ...HOURS.slice(0, 24)])].sort((a, b) => a - b).map(hour)} /></div>
          <div className="field"><label htmlFor="cs-to">Over by</label><Select id="cs-to" value={v.to} onChange={set("to")} options={[...new Set([club.wake_end, ...HOURS.slice(1)])].sort((a, b) => a - b).map((h) => h === 24 ? { value: "24", label: "Midnight" } : hour(h))} /></div>
        </div>
        <div className="field"><label htmlFor="cs-zone">Keep the same clock time in</label><Select id="cs-zone" value={v.zone} onChange={set("zone")} options={zones.map((z) => ({ value: z, label: z.replace(/_/g, " ") }))} /></div>
      </fieldset>
      <Said err={act.err} />
      <div className="row"><button className="btn btn-primary" disabled={act.busy}>{act.busy ? "Saving…" : "Save"}</button>
        {club.active ? <ConfirmButton label="End the club" className="" question="End the club and cancel its meetings?" yesLabel="End the club" onConfirm={() => save({ active: false })} />
          : <button type="button" className="btn" disabled={act.busy} onClick={() => void save({ active: true })}>Start again</button>}</div>
    </form>
  );
}

"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { paperrooms, type Audience, type Door, type Lookup, type PaperDetails } from "@/lib/api/paperrooms";
import { useFeatureOff } from "@/lib/useFeatures";
import { CardTitle, SegmentedControl, SwitchRow } from "@/components/kit";
import { DetailsFields, PaperTitle, PersonName, PlainList, Said, byline, readDetails } from "./parts";
import { useAct } from "./useAct";

const roomHref = (id: string) => `/paper-rooms/${encodeURIComponent(id)}`;

export const AUDIENCE_HINT: Record<Audience, string> = {
  mine: "Only people you add can come in.",
  network: "Your connections can find the room and join by themselves.",
};
export const AUDIENCE_OPTIONS = [{ value: "mine", label: "People I add" }, { value: "network", label: "My connections" }];

/** Someone else's room: who is behind the door, before going in. */
export function DoorRow({ door, as = "h3" }: { door: Door; as?: "h2" | "h3" }) {
  return (
    <li className="card">
      <div className="spread">
        <div className="pr-grow">
          <CardTitle as={as}><Link href={roomHref(door.id)}>{door.title}</Link></CardTitle>
          <p className="small muted">{byline(door.authors, door.year)}</p>
          <p className="small">Opened by <PersonName id={door.host.user_id} name={door.host.display_name} /> · {door.people} {door.people === 1 ? "person" : "people"}</p>
        </div>
        <Link className="btn btn-sm" href={roomHref(door.id)} aria-label={`Look at ${door.title}`}>Look</Link>
      </div>
    </li>
  );
}

/** Find a paper by link, then open a room for it (or go to the one that exists). Papers nobody can look up are typed in. */
export function OpenRoom() {
  const router = useRouter();
  const act = useAct();
  const [text, setText] = useState("");
  const [found, setFound] = useState<Lookup | null>(null);
  const [typing, setTyping] = useState(false);
  const [audience, setAudience] = useState<Audience>("mine");
  const [ai, setAi] = useState<boolean | null>(null); // null: not chosen
  const noAi = useFeatureOff("agents");
  const identifier = text.trim();

  async function look(ev: FormEvent) {
    ev.preventDefault();
    setFound(null); setTyping(false);
    await act.run(async () => setFound(await paperrooms.lookup(identifier)));
  }
  const typed = typing || (found !== null && !found.found);
  // A published abstract is summarised unless switched off. Text somebody typed in may be unpublished: only if asked for.
  const summary = !noAi && (ai ?? !typed);
  const open = (details?: PaperDetails) => act.run(async () => {
    const room = await paperrooms.create({ ...(identifier ? { identifier } : {}), audience, ...(details ? { details } : {}), ai_summary: summary });
    router.push(roomHref(room.id));
  });
  const options = (
    <>
      <div className="field"><span className="lbl lbl-ink" aria-hidden="true">Who can join</span>
        <SegmentedControl label="Who can join" value={audience} onChange={(v) => setAudience(v as Audience)} options={AUDIENCE_OPTIONS} />
        <span className="hint small muted">{AUDIENCE_HINT[audience]}</span></div>
      {!noAi && <SwitchRow label="AI summary" hint={typed ? "Off, because what you type in may not be public. Switch it on to have the abstract sent to an AI model." : "Written from the abstract and always labelled as AI. Anyone can hide it."} checked={summary} onChange={(e) => setAi(e.target.checked)} />}
    </>
  );

  return (
    <section className="card stack" aria-labelledby="open-room-h">
      <CardTitle as="h2" id="open-room-h">Talk about a paper</CardTitle>
      <form className="pr-find" onSubmit={look} aria-label="Find a paper">
        <div className="field pr-grow"><label htmlFor="pr-id">Link to the paper, DOI or arXiv number</label>
          <input id="pr-id" value={text} onChange={(e) => { setText(e.target.value); setFound(null); }} required maxLength={300} placeholder="https://doi.org/…" autoComplete="off" /></div>
        <button className="btn btn-primary" disabled={act.busy || !identifier}>{act.busy && !found ? "Looking…" : "Find"}</button>
      </form>
      <Said err={act.err} />
      {found?.my_room_id && <p role="status">You already have a room for this paper. <Link href={roomHref(found.my_room_id)}>Go to the room</Link></p>}
      {found && !found.my_room_id && found.open_rooms.length > 0 && (
        <div className="stack">
          <p>People you know are already talking about it:</p>
          <PlainList label="Rooms you can join">{found.open_rooms.map((d) => <DoorRow key={d.id} door={d} />)}</PlainList>
          <p className="small muted">Or open your own room below.</p>
        </div>
      )}
      {found?.paper && !found.my_room_id && (
        <div className="stack" role="group" aria-label="The paper we found">
          <div><p className="pr-paper"><PaperTitle title={found.paper.title} url={found.paper.url} /></p><p className="small muted">{byline(found.paper.authors, found.paper.year)}</p></div>
          {options}
          <div><button type="button" className="btn btn-primary" disabled={act.busy} onClick={() => void open()}>{act.busy ? "Opening…" : "Open a room"}</button></div>
        </div>
      )}
      {typed && !found?.my_room_id && (
        <form className="stack" aria-label="Type in the paper" onSubmit={(e) => { e.preventDefault(); void open(readDetails(e.currentTarget)); }}>
          {found && <p role="status">We could not find this paper. You can type in what you know about it.</p>}
          <DetailsFields id="pr-new" />
          {options}
          <div><button className="btn btn-primary" disabled={act.busy}>{act.busy ? "Opening…" : "Open a room"}</button></div>
        </form>
      )}
      {!typed && !found && <div><button type="button" className="btn btn-sm btn-ghost pr-flush" onClick={() => { setText(""); setTyping(true); }}>The paper has no link</button></div>}
    </section>
  );
}

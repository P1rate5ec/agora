"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ApiError } from "@/lib/api/http";
import { paperrooms, type Audience, type Door, type Room } from "@/lib/api/paperrooms";
import { useApi } from "@/lib/useApi";
import { AiLabel, Async, EmptyState, PageHeader } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { Avatar, Page, SectionHeading, SegmentedControl } from "@/components/kit";
import { AUDIENCE_HINT, AUDIENCE_OPTIONS } from "./OpenRoom";
import { RoomSummary } from "./RoomSummary";
import { Translate } from "./Translate";
import { DetailsFields, PaperTitle, PersonName, Said, byline, readDetails } from "./parts";
import { useAct } from "./useAct";
import { ReportContent } from "@/components/ReportContent";

const BACK = { href: "/paper-rooms", label: "Paper Rooms" };
const missing = (e: unknown) => e instanceof ApiError && e.status === 404;

/** A room I am in, or the door of a connection's room, or "not found": the API never says which rooms exist. */
async function load(id: string): Promise<{ room?: Room; door?: Door }> {
  try {
    return { room: await paperrooms.room(id) };
  } catch (e) {
    if (!missing(e)) throw e;
  }
  try {
    return { door: await paperrooms.door(id) };
  } catch (e) {
    if (missing(e)) return {};
    throw e;
  }
}

export function RoomPage({ id }: { id: string }) {
  const state = useApi(() => load(id), [id]);
  return (
    <Async state={state} skeleton="card" skeletonCount={3}>
      {(d) => d.room ? <Inside room={d.room} reload={state.reload} /> : d.door ? <AtTheDoor door={d.door} reload={state.reload} /> : (
        <><PageHeader title="Paper room" back={BACK} /><EmptyState k="lack" title="This room is not open to you" text="It may be private, or no longer exist. Its host can add you." actions={[{ label: "My rooms", href: "/paper-rooms" }]} /></>
      )}
    </Async>
  );
}

function AtTheDoor({ door, reload }: { door: Door; reload: () => void }) {
  const act = useAct();
  return (
    <>
      <PageHeader title={door.title} topBarTitle="Paper room" showTitleOnPhone subtitle={byline(door.authors, door.year)} showSubtitleOnPhone back={BACK} />
      <div className="card stack">
        <p>Opened by <PersonName id={door.host.user_id} name={door.host.display_name} />. {door.people} {door.people === 1 ? "person is" : "people are"} inside.</p>
        <p className="small muted">Everyone in the room will see that you joined, and you will share a group chat with them.</p>
        <div><button type="button" className="btn btn-primary" disabled={act.busy} onClick={() => void act.run(() => paperrooms.join(door.id)).then((yes) => { if (yes) reload(); })}>{act.busy ? "Joining…" : "Join the room"}</button></div>
        <Said err={act.err} />
      </div>
    </>
  );
}

function Inside({ room, reload }: { room: Room; reload: () => void }) {
  const p = room.paper;
  const chat = `/chats/${encodeURIComponent(room.group_id)}`;
  return (
    <>
      <PageHeader title={p.title} topBarTitle="Paper room" showTitleOnPhone subtitle={byline(p.authors, p.year)} showSubtitleOnPhone back={BACK}
        actions={<Link className="btn btn-primary" href={chat}>Open the chat</Link>} />
      {room.archived && <p className="notice" role="note">This room is archived. You can read it, but nothing can change.</p>}
      <Page width="feed" rail={<Side room={room} reload={reload} />} className="pr-page">
        <div className="stack pr-gap">
          <Paper room={room} reload={reload} />
          <RoomSummary room={room} onChange={reload} />
          <Translate suggestion={p.abstract} />
          <div><ReportContent surface="paperrooms:room" id={room.id} what="this room and its summary" /></div>
        </div>
      </Page>
    </>
  );
}

function Paper({ room, reload }: { room: Room; reload: () => void }) {
  const p = room.paper;
  const act = useAct();
  const [editing, setEditing] = useState(false);
  const source = p.url && <PaperTitle title="Read the paper" url={p.url} />;
  return (
    <section className="stack" aria-labelledby="paper-h">
      <SectionHeading id="paper-h" glyph="publish">The paper</SectionHeading>
      {p.details === "member" && <p className="small muted">These details were typed in by a member. We could not check them.</p>}
      {p.details === "none" && <p className="notice" role="note">We could not find anything about this paper yet.{p.can_edit ? " You can fill in its details." : ""}</p>}
      {p.abstract && <details open={p.abstract.length < 900}><summary>Abstract</summary><p className="pr-text">{p.abstract}</p></details>}
      {(source || room.links.length > 0) && (
        <ul className="pr-links" aria-label="Links">
          {source && <li>{source}</li>}
          {room.links.map((l) => <li key={l.url}><a href={l.url} target="_blank" rel="noopener noreferrer">{l.kind === "code" ? "Code" : "Data"}: {host(l.url)}</a></li>)}
        </ul>
      )}
      {p.can_edit && !room.archived && (editing ? (
        <form className="stack" aria-label="Paper details" onSubmit={(e) => {
          e.preventDefault();
          const d = readDetails(e.currentTarget);
          void act.run(() => paperrooms.setDetails(room.id, d)).then((yes) => { if (yes) { setEditing(false); reload(); } });
        }}>
          <DetailsFields id="pr-edit" initial={p} />
          <div className="row"><button className="btn btn-primary btn-sm" disabled={act.busy}>{act.busy ? "Saving…" : "Save"}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditing(false)}>Cancel</button></div>
          <Said err={act.err} />
        </form>
      ) : <div><button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>{p.details === "none" ? "Fill in the details" : "Edit the details"}</button></div>)}
    </section>
  );
}

function host(url: string): string {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; }
}

function Side({ room, reload }: { room: Room; reload: () => void }) {
  const router = useRouter();
  const act = useAct();
  const net = useApi(() => paperrooms.network(room.id), [room.id]);
  const g = encodeURIComponent(room.group_id);
  const others = room.members.some((m) => !m.is_me && !m.is_agent);
  const reach = (audience: Audience) => void act.run(() => paperrooms.setAudience(room.id, audience)).then((yes) => { if (yes) reload(); });
  return (
    <div className="stack pr-gap">
      <section className="stack" aria-labelledby="ppl-h">
        <SectionHeading id="ppl-h" glyph="group">People ({room.members.length})</SectionHeading>
        <ul className="pr-people" aria-label="People in this room">
          {room.members.map((m) => (
            <li key={m.user_id} className="row"><Avatar name={m.display_name} userId={m.user_id} size="sm" kind={m.is_agent ? "agent" : "person"} />
              <span className="pr-grow"><PersonName id={m.user_id} name={m.display_name} me={m.is_me} link={m.linkable && !m.is_agent} /></span>
              {m.is_agent && <AiLabel />}{m.host && <span className="small muted">Host</span>}</li>
          ))}
        </ul>
        {room.is_host && !room.archived && <Link className="btn btn-sm" href={`/chats/${g}/manage?open=links`}>Add people</Link>}
      </section>
      {room.is_host && !room.archived && (
        <section className="stack" aria-labelledby="who-h">
          <SectionHeading id="who-h" glyph="protect">Who can join</SectionHeading>
          <SegmentedControl size="sm" label="Who can join" value={room.audience} onChange={(v) => reach(v as Audience)} options={AUDIENCE_OPTIONS} />
          <p className="small muted">{AUDIENCE_HINT[room.audience]}</p>
        </section>
      )}
      {net.data && net.data.length > 0 && (
        <section className="stack" aria-labelledby="net-h">
          <SectionHeading id="net-h" glyph="bond">In your network</SectionHeading>
          <ul className="pr-people" aria-label="People you know who wrote or cited this paper">
            {net.data.map((n) => <li key={n.user_id} className="small"><PersonName id={n.user_id} name={n.display_name} /> {n.relation === "wrote" ? "wrote this paper" : n.confirmed ? "cited this paper" : "may have cited this paper"}</li>)}
          </ul>
          <p className="small muted">Only you see this list.</p>
        </section>
      )}
      <section className="stack">
        <Link className="small pr-link" href={`/paper-rooms/map/${g}`}>See this group&rsquo;s reading map</Link>
        <div><ConfirmButton label="Leave the room" danger={false} className="btn-sm btn-ghost" question={room.is_host && others ? "Leave? Someone else becomes the host." : others ? "Leave this room?" : "Leave? Nobody else is in the room."} yesLabel="Leave"
          onConfirm={() => act.run(() => paperrooms.leave(room.id)).then((yes) => { if (yes) router.push("/paper-rooms"); })} /></div>
        <Said err={act.err} />
      </section>
    </div>
  );
}

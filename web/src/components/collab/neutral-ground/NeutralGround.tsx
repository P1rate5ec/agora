"use client";
// Neutral Ground: the list of rooms, a new proposal, or one room (?room=<id>, so notifications and Back work).
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { useApi } from "@/lib/useApi";
import { PageHeader, StatusTag } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { EmptyState, ErrorState, Skeleton } from "@/components/kit";
import { formatDay } from "@/lib/format";
import { isFeatureDisabled } from "@/lib/api/tools";
import { PAGE, ng, type Room } from "./client";
import { HonestNote, LIST, Problem, errText } from "./parts";
import { ProposeRoom } from "./ProposeRoom";
import { RoomView } from "./RoomView";
import { ROOM_WORD, between, isPast } from "./words";

const HOME = "/neutral-ground";
const href = (id: string) => `${HOME}?room=${encodeURIComponent(id)}`;
const NEED: Record<string, string> = { accept: "Needs your answer", approve: "A program needs your approval", sign: "A result needs your signature" };

export function NeutralGround({ roomId }: { roomId: string | null }) {
  const router = useRouter();
  const [proposing, setProposing] = useState(false);
  if (roomId) {
    return (
      <>
        <PageHeader title="Neutral Ground room" topBarTitle="Room" back={{ href: HOME, label: "All rooms" }} actions={<PreviewTag />} />
        <RoomView key={roomId} id={roomId} onGone={() => router.push(HOME)} />
      </>
    );
  }
  return (
    <>
      <PageHeader title="Neutral Ground" subtitle="A temporary room where two groups compare data without showing it to each other." actions={<PreviewTag />} />
      {proposing ? <ProposeRoom onCancel={() => setProposing(false)} onDone={(r) => router.push(href(r.session_id))} />
        : <Rooms onPropose={() => setProposing(true)} />}
    </>
  );
}

function Rooms({ onPropose }: { onPropose: () => void }) {
  const [off, setOff] = useState(false);
  const state = useApi(() => ng.rooms().catch((e: unknown) => { if (isFeatureDisabled(e)) { setOff(true); return []; } throw e; }), []);
  const [older, setOlder] = useState<Room[]>([]);
  const [more, setMore] = useState<boolean | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (off) return <div className="card"><p className="muted">This feature is not enabled on this server yet.</p></div>;
  if (state.error) return <ErrorState message={state.error} onRetry={state.reload} />;
  if (!state.data) return <Skeleton variant="card" count={2} label="Loading rooms" />;
  const rooms = [...state.data, ...older.filter((o) => !state.data!.some((r) => r.session_id === o.session_id))];
  const now = rooms.filter((r) => !isPast(r)).sort((a, b) => Number(b.waiting_for_me.length > 0) - Number(a.waiting_for_me.length > 0));
  const past = rooms.filter(isPast);
  async function loadMore() {
    try {
      const page = await ng.rooms(rooms.length);
      setOlder([...older, ...page]);
      setMore(page.length === PAGE);
      setErr(null);
    } catch (e) { setErr(errText(e)); }
  }
  return (
    <div className="stack">
      <section className="card stack" aria-labelledby="ng-how">
        <h2 id="ng-how">How it works</h2>
        <ol style={{ margin: 0, paddingLeft: 20 }}>
          <li>Two groups agree on a room. Each puts in its own files; the other group sees only how many.</li>
          <li>Both groups read and approve a program. It runs in the room, without internet.</li>
          <li>A result leaves only when both groups sign. Then the room is wiped.</li>
        </ol>
        <HonestNote />
        <div><button type="button" className="btn btn-primary" onClick={onPropose}>Propose a room</button></div>
      </section>
      <h2 className="kit-section-h">Your rooms</h2>
      {now.length === 0 ? <EmptyState compact glyph="middle" title="No open rooms" text="Propose one, or wait for another group to invite yours." />
        : <ul className="stack" style={LIST}>{now.map((r) => <RoomCard key={r.session_id} room={r} />)}</ul>}
      {past.length > 0 && <details><summary>Past rooms ({past.length})</summary>
        <ul className="stack" style={{ ...LIST, marginTop: 12 }}>{past.map((r) => <RoomCard key={r.session_id} room={r} />)}</ul></details>}
      <Problem text={err} />
      {(more ?? state.data.length === PAGE) && <div><button type="button" className="btn" onClick={() => void loadMore()}>Show older rooms</button></div>}
    </div>
  );
}

function RoomCard({ room: r }: { room: Room }) {
  return (
    <li className={`card stack${r.waiting_for_me.length ? " unread" : ""}`}>
      <div className="spread">
        <h3 style={{ margin: 0 }}><Link href={href(r.session_id)}>{between(r)}</Link></h3>
        <StatusTag status={r.status} label={ROOM_WORD[r.status]} />
      </div>
      {r.purpose && <p className="small" style={{ overflowWrap: "anywhere" }}>{r.purpose.length > 160 ? `${r.purpose.slice(0, 160)}…` : r.purpose}</p>}
      {r.waiting_for_me.map((w) => <p key={w}><strong>{NEED[w]}</strong></p>)}
      {r.status === "open" && r.expires_at && <p className="small muted">Will be wiped on {formatDay(r.expires_at)}</p>}
    </li>
  );
}

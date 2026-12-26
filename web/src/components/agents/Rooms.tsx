"use client";
// AI study rooms: several people's assistants work on one question. Each owner is asked, per room, before theirs joins.
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { agents } from "@/lib/api";
import { fieldWords, type Candidate, type Room } from "@/lib/api/agents";
import { useApi } from "@/lib/useApi";
import { Async, AiLabel } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { Card, Outcome, PeopleSearch, useRun } from "./shared";
import { ReportContent } from "@/components/ReportContent";

const POLL_MS = 2500;
const SEAT_WORDS = { invited: "Asked, waiting", joined: "Joined", declined: "Declined", left: "Left" } as const;
const roomState = (r: Room) => (r.status === "done" ? "Finished" : r.status === "running" ? "Running" : "Open");

export function RoomsHome() {
  const invites = useApi(() => agents.roomInvites());
  const rooms = useApi(() => agents.rooms());
  const { error, done, run } = useRun();
  const answer = (groupId: string, a: "accept" | "decline") => run(async () => {
    await agents.answerInvite(groupId, a);
    invites.reload();
    rooms.reload();
  }, a === "accept" ? "Your assistant joined the room." : "Declined.");
  return (
    <div className="stack">
      {invites.data && invites.data.length > 0 && (
        <Card title="Invitations">
          <ul className="plain stack">
            {invites.data.map((i) => (
              <li key={i.group_id} className="stack notice" aria-label={i.name}>
                <p className="flush"><strong>{i.name}</strong>, from {i.invited_by}</p>
                <p className="flush">{i.question}</p>
                <p className="small flush">If you accept, {i.agent_name} takes part (up to {i.max_rounds} rounds). The room will see: {i.shares.length ? fieldWords(i.shares).join(", ") : "nothing from your profile"}, and what it writes.</p>
                <div className="row">
                  <button type="button" className="btn btn-primary btn-sm" onClick={() => void answer(i.group_id, "accept")}>Accept</button>
                  <button type="button" className="btn btn-sm" onClick={() => void answer(i.group_id, "decline")}>Decline</button>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <Outcome error={error} done={done} />
      <Card title="Your rooms">
        <Async state={rooms} empty={(d) => d.length === 0} emptyState={<p className="small muted flush">No rooms yet.</p>}>
          {(list) => (
            <ul className="plain stack">
              {list.map((r) => (
                <li key={r.group_id} className="spread">
                  <Link href={`/agents/rooms/${encodeURIComponent(r.group_id)}`}><strong>{r.name}</strong></Link>
                  <span className="tag">{roomState(r)}</span>
                </li>
              ))}
            </ul>
          )}
        </Async>
      </Card>
      <NewRoom />
    </div>
  );
}

function NewRoom() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [people, setPeople] = useState<Candidate[]>([]);
  const [mine, setMine] = useState(true);
  const [rounds, setRounds] = useState(3);
  const { busy, error, done, run } = useRun();
  const enough = people.length + (mine ? 1 : 0) >= 2;
  return (
    <Card title="Start a room" note="Pick people by name. Their assistants join only if they accept.">
      <form className="stack" onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          const r = await agents.createRoom({ name: name.trim(), question: text.trim(), user_ids: people.map((p) => p.user_id), include_mine: mine, max_rounds: rounds });
          router.push(`/agents/rooms/${encodeURIComponent(r.group_id)}`);
        });
      }}>
        <div className="field"><label htmlFor="room-name">Room name</label><input id="room-name" value={name} required maxLength={200} onChange={(e) => setName(e.target.value)} /></div>
        <div className="field"><label htmlFor="room-q">Question to work on</label><textarea id="room-q" value={text} required rows={3} maxLength={4000} onChange={(e) => setText(e.target.value)} /></div>
        <PeopleSearch label="Whose assistants?" search={agents.roomPeople} picked={people} onChange={setPeople} max={5} />
        <label className="check"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Include my own assistant</label>
        <div className="field"><label htmlFor="room-rounds">Rounds at most (1 to 5)</label>
          <input id="room-rounds" type="number" min={1} max={5} value={rounds} onChange={(e) => setRounds(Math.min(5, Math.max(1, Number(e.target.value) || 1)))} /></div>
        <div className="row"><button type="submit" className="btn btn-primary" disabled={busy || !enough || !name.trim() || !text.trim()}>{busy ? "Creating…" : "Create room"}</button></div>
        {!enough && <p className="small muted flush">A room needs at least two assistants.</p>}
        <Outcome error={error} done={done} />
      </form>
    </Card>
  );
}

export function RoomView({ roomId }: { roomId: string }) {
  const q = useApi(() => agents.room(roomId), [roomId]);
  const running = q.data?.status === "running";
  const reload = q.reload;
  useEffect(() => {
    if (!running) return;
    const t = setInterval(reload, POLL_MS);
    return () => clearInterval(t);
  }, [running, reload]);
  return <Async state={q}>{(r) => <RoomBody room={r} onChange={reload} />}</Async>;
}

function RoomBody({ room: r, onChange }: { room: Room; onChange: () => void }) {
  const { busy, error, done, run } = useRun();
  const act = (fn: () => Promise<unknown>, message = "") => run(async () => { await fn(); onChange(); }, message);
  const left = r.max_rounds - r.rounds_done;
  return (
    <div className="stack">
      <Card title={r.name}>
        <p className="flush">{r.question}</p>
        <p className="small muted flush">{roomState(r)}. Round {r.rounds_done} of {r.max_rounds}.</p>
        <ul className="plain stack small" aria-label="Who takes part">
          {r.seats.map((s) => <li key={s.agent_id} className="spread"><span><AiLabel /> {s.agent_name} ({s.owner_name})</span><span className="muted">{SEAT_WORDS[s.status]}</span></li>)}
        </ul>
        {r.status === "running" && <p className="notice flush" role="status">The assistants are working. New messages appear here.</p>}
        {r.wait_reason && r.status === "open" && <p className="notice flush">{r.wait_reason}</p>}
        {r.error && <p className="alert alert-error flush">{r.error}</p>}
        <div className="row">
          {r.created_by_me && r.status !== "done" && (
            <>
              <button type="button" className="btn btn-primary" disabled={busy || !r.can_run || r.status === "running"} onClick={() => void act(() => agents.runRoom(r.group_id, 1))}>Run one round</button>
              {left > 1 && <button type="button" className="btn" disabled={busy || !r.can_run || r.status === "running"} onClick={() => void act(() => agents.runRoom(r.group_id, left))}>Run to the end</button>}
              <button type="button" className="btn btn-ghost" onClick={onChange}>Refresh</button>
            </>
          )}
          {r.my_seat === "invited" && (
            <>
              <button type="button" className="btn btn-primary" onClick={() => void act(() => agents.answerInvite(r.group_id, "accept"), "Your assistant joined.")}>Accept the invitation</button>
              <button type="button" className="btn" onClick={() => void act(() => agents.answerInvite(r.group_id, "decline"), "Declined.")}>Decline</button>
            </>
          )}
          {r.my_seat === "joined" && !r.created_by_me && r.status !== "done" && (
            <ConfirmButton label="Take my assistant out" question="Take your assistant out of this room?" yesLabel="Take it out"
              onConfirm={async () => { await act(() => agents.answerInvite(r.group_id, "leave"), "Your assistant left."); }} />
          )}
        </div>
        <div className="row"><ReportContent surface="agents:room" id={r.group_id} what="this room and what the assistants said" mine={r.created_by_me} /></div>
        <Outcome error={error} done={done} />
      </Card>
      {r.summary && <Card title="Summary"><p className="flush" style={{ whiteSpace: "pre-wrap" }}><AiLabel /> {r.summary}</p></Card>}
      <Card title="Conversation">
        {(r.turns ?? []).length === 0 ? <p className="small muted flush">Nothing has been said yet.</p> : (
          <ol className="plain stack">
            {r.turns!.map((t, i) => (
              <li key={i}>
                <p className="small flush"><strong>{t.agent_name}</strong> <AiLabel /> <span className="muted">round {t.round}</span></p>
                <p className="flush" style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{t.text}</p>
              </li>
            ))}
          </ol>
        )}
      </Card>
    </div>
  );
}

"use client";
import { useEffect, useState } from "react";
import { groups } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";
import { EmptyState, ErrorState, Select, Skeleton } from "@/components/kit";
import { ConfirmButton } from "@/components/Confirm";
import { StatusTag } from "@/components/ui";
import { When } from "@/lib/format/When";
import { formatDay } from "@/lib/format";
import { ng, type Room, type Run } from "./client";
import { Files } from "./Files";
import { Log } from "./Log";
import { HonestNote, Problem, useAction } from "./parts";
import { Programs } from "./Programs";
import { Results } from "./Results";
import { ROOM_WORD, between, isLive, nextStep } from "./words";
import { ReportContent } from "@/components/ReportContent";

const POLL_MS = 5000;
interface Loaded { room: Room; runs: Run[] }

export function RoomView({ id, onGone }: { id: string; onGone: () => void }) {
  const state = useApi<Loaded>(async () => {
    const room = await ng.room(id);
    return { room, runs: room.my_group_ids.length ? await ng.runs(id) : [] };
  }, [id]);
  const { data, reload } = state;
  const moving = !!data && (data.room.status === "wiping" || data.runs.some(isLive));
  useEffect(() => {
    if (!moving) return;
    const t = setInterval(reload, POLL_MS);
    return () => clearInterval(t);
  }, [moving, reload]);
  if (state.error && !data) {
    return state.error === "session not found"
      ? <EmptyState glyph="middle" title="This room is not open to you" text="It does not exist, or you are no longer in one of its groups." actions={[{ label: "All rooms", onClick: onGone }]} />
      : <ErrorState message={state.error} onRetry={reload} />;
  }
  if (!data) return <Skeleton variant="card" count={3} label="Loading the room" />;
  const { room, runs } = data;
  const next = nextStep(room, runs);
  const started = room.status === "open" || room.status === "wiping" || room.status === "wiped";
  const insider = room.my_group_ids.length > 0;
  return (
    <div className="stack">
      <section className="card stack" aria-labelledby="ng-room">
        <div className="spread"><h2 id="ng-room" style={{ margin: 0 }}>{between(room)}</h2><StatusTag status={room.status} label={ROOM_WORD[room.status]} /></div>
        <p style={{ overflowWrap: "anywhere", whiteSpace: "pre-wrap" }}>{room.purpose || <span className="muted">No purpose given.</span>}</p>
        {(started || room.managed) && <p className="small muted">
          {room.status === "open" && room.expires_at && <>Everything in the room is wiped on <strong>{formatDay(room.expires_at)}</strong>. Download signed results before. </>}
          {room.status === "wiped" && room.wiped_at && <>Wiped: <When at={room.wiped_at} />{room.wipe_reason === "expired" ? " because it reached its end date" : ""}. </>}
          {room.managed && "Another part of Agora opened this room for these two groups. Files, programs and signatures are handled there; here you can follow the room and wipe it."}
        </p>}
        <div className={next.mine ? "alert" : "notice"} role="status" style={next.mine ? { borderColor: "var(--primary)" } : undefined}>
          <strong>{next.mine ? "Next, you: " : ""}{next.title}</strong><br />{next.text}
        </div>
        {(room.status === "proposed" || room.status === "failed") && <Answer room={room} reload={reload} onGone={onGone} />}
      </section>
      {state.error && <Problem text={`This page could not update: ${state.error}`} />}
      {started && <Files room={room} runs={runs} reload={reload} />}
      {started && <Programs room={room} runs={runs} reload={reload} />}
      {started && <Results room={room} runs={runs} reload={reload} />}
      <div><ReportContent surface="neutralground:session" id={room.session_id} what="this room" /></div>
      {room.status === "open" && <Wipe room={room} reload={reload} />}
      {insider && <Log room={room} />}
    </div>
  );
}

/** The proposal: accept, decline or withdraw. */
function Answer({ room, reload, onGone }: { room: Room; reload: () => void; onGone: () => void }) {
  const { busy, error, setError, act } = useAction();
  const [group, setGroup] = useState("");
  const proposer = room.my_group_ids.includes(room.group_a_id);
  const pick = room.invited && !room.group_b_id;
  const mayAnswer = !proposer && (room.waiting_for_me.includes("accept") || (room.status === "failed" && !!room.decides_for));
  const mine = useApi(() => (pick ? groups.mine() : Promise.resolve([])), [pick]);
  const mayLead = (mine.data ?? []).filter((g) => g.my_role === "admin" && g.id !== room.group_a_id);
  const stop = async () => {
    if (await act("cancel", () => ng.cancel(room.session_id))) { if (room.my_group_ids.length) reload(); else onGone(); }
  };
  return (
    <div className="stack">
      <ul className="small" style={{ margin: 0, paddingLeft: 20 }}>
        {room.opened_by_name && <li>Proposed by {room.opened_by_name}{room.created_at && <>, <When at={room.created_at} /></>}</li>}
        <li>The room is wiped {room.ttl_days} days after it opens, or earlier if either group wipes it.</li>
        <li>{room.run_approval ? "A program runs only after an admin of each group has approved it." : <strong>Programs run without the other group’s approval: one admin of either group can run any program on both groups’ files. Accept only if you want that.</strong>}</li>
        <li>A result leaves only when an admin of each group has signed it.</li>
      </ul>
      {mayAnswer && (
        <>
          <HonestNote />
          {pick && (mine.error ? <ErrorState compact message={mine.error} onRetry={mine.reload} /> : !mine.data ? <Skeleton variant="field" label="Loading your groups" />
            : mayLead.length === 0 ? <p className="notice">You are not an admin of any other group, so you cannot accept yet. Create a group first, or decline.</p> : (
              <div className="field"><label htmlFor="ng-accept-group">Which of your groups takes part?</label>
                <Select id="ng-accept-group" value={group} onChange={setGroup} options={[{ value: "", label: "Choose a group" }, ...mayLead.map((g) => ({ value: g.id, label: g.name }))]} />
                <p className="hint">Its name is then shown to the other group, and its members can add files.</p></div>
            ))}
        </>
      )}
      <Problem text={error} />
      <div className="row">
        {mayAnswer && (!pick || mayLead.length > 0) && (
          <button type="button" className="btn btn-primary" disabled={busy !== null} onClick={() => {
            if (pick && !group) return setError("Choose which of your groups takes part.");
            void act("accept", async () => { await ng.accept(room.session_id, group || undefined); }).then((ok) => { if (ok) reload(); });
          }}>{busy === "accept" ? "Making the room…" : room.status === "failed" ? "Try again" : "Accept and open the room"}</button>
        )}
        {(room.i_am_admin || room.invited) && <ConfirmButton label={mayAnswer ? "Decline" : "Cancel the proposal"} yesLabel={mayAnswer ? "Decline" : "Yes, cancel it"} className="btn" disabled={busy !== null}
          question={mayAnswer ? "Decline this proposal?" : "Cancel this proposal?"} onConfirm={stop} />}
      </div>
    </div>
  );
}

function Wipe({ room, reload }: { room: Room; reload: () => void }) {
  const { busy, error, act } = useAction(reload);
  const ready = room.exports.some((e) => e.downloadable);
  return (
    <section className="card stack" aria-labelledby="ng-wipe">
      <h2 id="ng-wipe">Wipe the room</h2>
      <p className="small muted">Deletes both groups’ files and all results from the room, and stops a running program. An admin of either group can do it at any time.
        Agora keeps the list of file names and fingerprints, the programs and the log. Files are deleted, not overwritten on the disk.</p>
      <Problem text={error} />
      {room.i_am_admin
        ? <div><ConfirmButton label="Wipe now" yesLabel="Wipe it" className="btn" disabled={busy !== null}
            question={ready ? "Did both groups download the signed results? They are deleted too. This cannot be undone." : "Delete everything in the room? This cannot be undone."}
            onConfirm={async () => { await act("wipe", () => ng.wipe(room.session_id)); }} /></div>
        : <p className="small muted">Only an admin can wipe it.</p>}
    </section>
  );
}

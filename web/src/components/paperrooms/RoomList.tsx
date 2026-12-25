"use client";
import Link from "next/link";
import { useState } from "react";
import { paperrooms, type RoomRow } from "@/lib/api/paperrooms";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { CardTitle } from "@/components/kit";
import { DoorRow, OpenRoom } from "./OpenRoom";
import { PlainList, Said, byline } from "./parts";
import { useAct } from "./useAct";

export function MyRooms() {
  const state = useApi(() => paperrooms.mine(), []);
  const [older, setOlder] = useState<{ rooms: RoomRow[]; more: boolean } | null>(null);
  const act = useAct();
  return (
    <div className="stack pr-gap">
      <OpenRoom />
      <Async state={state} empty={(d) => d.rooms.length === 0}
        emptyState={<EmptyState k="discourse" title="No rooms yet" text="Paste a link above to open your first one." />}>
        {(d) => {
          const rows = [...d.rooms, ...(older?.rooms ?? [])];
          return (
            <section aria-labelledby="my-rooms-h" className="stack">
              <h2 id="my-rooms-h" className="lbl">My rooms</h2>
              <PlainList label="My paper rooms">
                {rows.map((r) => (
                  <li key={r.id} className="card">
                    <CardTitle><Link href={`/paper-rooms/${encodeURIComponent(r.id)}`}>{r.title}</Link></CardTitle>
                    <p className="small muted">{byline(r.authors, r.year)}</p>
                    <p className="small">{r.people} {r.people === 1 ? "person" : "people"}{r.audience === "network" ? " · open to connections" : ""}{r.archived ? " · read only" : ""}</p>
                  </li>
                ))}
              </PlainList>
              {(older ?? d).more && <div><button type="button" className="btn btn-sm" disabled={act.busy}
                onClick={() => void act.run(async () => { const next = await paperrooms.mine(rows.length); setOlder({ rooms: [...(older?.rooms ?? []), ...next.rooms], more: next.more }); })}>
                {act.busy ? "Loading…" : "Show older rooms"}</button></div>}
              <Said err={act.err} />
            </section>
          );
        }}
      </Async>
    </div>
  );
}

export function NetworkRooms() {
  const state = useApi(() => paperrooms.open(), []);
  return (
    <Async state={state} empty={(d) => d.length === 0}
      emptyState={<EmptyState k="bond" title="Nothing open right now" text="When a connection opens a paper room to their network, you can join it here." actions={[{ label: "Find people", href: "/discover" }]} />}>
      {(rows) => <PlainList label="Rooms my connections opened">{rows.map((d) => <DoorRow key={d.id} door={d} as="h2" />)}</PlainList>}
    </Async>
  );
}

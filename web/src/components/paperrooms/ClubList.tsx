"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { groups } from "@/lib/api/groups";
import { CADENCE, paperrooms, type Cadence, type ClubInput } from "@/lib/api/paperrooms";
import { formatAbsolute } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { BottomSheet, CardTitle, Select, SwitchRow } from "@/components/kit";
import { PlainList, Said } from "./parts";
import { useAct } from "./useAct";

export const CADENCES = (Object.keys(CADENCE) as Cadence[]).map((value) => ({ value, label: CADENCE[value] }));
export const LENGTHS = [30, 45, 60, 90, 120].map((m) => ({ value: String(m), label: m < 60 ? `${m} minutes` : m === 60 ? "1 hour" : `${m / 60} hours` }));
export const myZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";

export function ClubList({ groupId }: { groupId?: string }) {
  const state = useApi(() => paperrooms.clubs(groupId), [groupId]);
  const [starting, setStarting] = useState(false);
  return (
    <div className="stack pr-gap">
      <div className="spread"><p className="muted pr-grow">A journal club belongs to one of your groups. Everyone in the group sees it, suggests papers and votes.</p>
        <button type="button" className="btn btn-primary" onClick={() => setStarting(true)}>Start a club</button></div>
      <Async state={state} empty={(d) => d.length === 0} emptyState={<EmptyState k="publish" title="No journal clubs yet" text="Clubs in your groups show up here." />}>
        {(rows) => (
          <PlainList label="Journal clubs in my groups">
            {rows.map((c) => (
              <li key={c.id} className="card">
                <div className="spread">
                  <CardTitle as="h2"><Link href={`/paper-rooms/clubs/${encodeURIComponent(c.id)}`}>{c.name}</Link></CardTitle>
                  {!c.active && <span className="tag">Ended</span>}
                </div>
                <p className="small muted">{c.group_name} · {CADENCE[c.cadence]}</p>
                {c.active && <p className="small">{c.next ? <>Next meeting: {formatAbsolute(c.next.start_at)}{c.next.title ? <> · {c.next.title}</> : null}</> : "No meeting planned yet"}</p>}
              </li>
            ))}
          </PlainList>
        )}
      </Async>
      <NewClub open={starting} onClose={() => setStarting(false)} groupId={groupId} />
    </div>
  );
}

function NewClub({ open, onClose, groupId }: { open: boolean; onClose: () => void; groupId?: string }) {
  return <BottomSheet open={open} onClose={onClose} title="Start a journal club" description="You can change everything later."><NewClubForm groupId={groupId} /></BottomSheet>;
}

function NewClubForm({ groupId }: { groupId?: string }) {
  const router = useRouter();
  const mine = useApi(() => groups.mine(), []);
  const act = useAct();
  const [group, setGroup] = useState(groupId ?? "");
  const [cadence, setCadence] = useState<Cadence>("weekly");
  const [minutes, setMinutes] = useState("60");
  const [auto, setAuto] = useState(false);
  return (
    <Async state={mine} skeletonCount={1}>
      {(all) => {
        const run = all.filter((g) => g.my_role === "admin" && g.status !== "archived" && g.kind !== "paper_room");
        if (!run.length) return <EmptyState compact k="group" title="You need a group first" text="Only a group's admins can start a club in it." actions={[{ label: "My groups", href: "/chats" }]} />;
        return (
          <form className="stack" aria-label="Start a journal club" onSubmit={(e) => {
            e.preventDefault();
            const body: ClubInput = { group_id: group || run[0]!.id, name: String(new FormData(e.currentTarget).get("name") ?? "").trim(), cadence,
              duration_min: Number(minutes), auto_schedule: auto, timezone: myZone() };
            void act.run(async () => { const c = await paperrooms.createClub(body); router.push(`/paper-rooms/clubs/${encodeURIComponent(c.id)}`); });
          }}>
            <div className="field"><label htmlFor="nc-group">Group</label><Select id="nc-group" value={group || run[0]!.id} onChange={setGroup} options={run.map((g) => ({ value: g.id, label: g.name }))} /></div>
            <div className="field"><label htmlFor="nc-name">Name</label><input id="nc-name" name="name" required maxLength={200} placeholder="Friday papers" /></div>
            <div className="field"><label htmlFor="nc-cad">How often</label><Select id="nc-cad" value={cadence} onChange={(v) => setCadence(v as Cadence)} options={CADENCES} /></div>
            <div className="field"><label htmlFor="nc-len">How long</label><Select id="nc-len" value={minutes} onChange={setMinutes} options={LENGTHS} /></div>
            <SwitchRow label="Find times by itself" hint="Agora plans each next meeting when most people are awake, and takes turns when someone has to miss out. You can still move or cancel it." checked={auto} onChange={(e) => setAuto(e.target.checked)} />
            <Said err={act.err} />
            <div><button className="btn btn-primary" disabled={act.busy}>{act.busy ? "Starting…" : "Start the club"}</button></div>
          </form>
        );
      }}
    </Async>
  );
}

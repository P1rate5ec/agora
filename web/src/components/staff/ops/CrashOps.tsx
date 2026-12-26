"use client";
// Staff: errors the web and phone apps reported, grouped by release. Route patterns, codes and counts; never a person.
import { useState } from "react";
import { staffOps, type CrashCounts, type CrashRelease } from "@/lib/api/staffOps";
import { SegmentedControl } from "@/components/kit";
import { formatDay } from "@/lib/format";
import { StaffPanel, StaffRow, StaffRows, useStaffList } from "../staffKit";

const DAYS = [{ value: "1", label: "Today" }, { value: "7", label: "7 days" }, { value: "30", label: "30 days" }];
const APP = { web: "Web", ios: "iPhone", android: "Android" } as const;
const nameOf = (r: Pick<CrashRelease, "platform" | "release">) => `${APP[r.platform]} ${r.release || "version not said"}`;

export function CrashOps() {
  const [days, setDays] = useState("7");
  const q = useStaffList(() => staffOps.crashes(Number(days)), [days]);
  return (
    <StaffPanel title="Page errors" state={q} isEmpty={(d) => d.total === 0} empty="No error was reported in this time."
      note="Errors members and visitors ran into, by app and release, then by kind of screen. A web code can be looked up in the web server's log. Anyone can send a report, so read the numbers as a hint. Kept for 30 days."
      filter={<SegmentedControl label="Period" options={DAYS} value={days} onChange={setDays} />}>
      {(d) => <Releases d={d} />}
    </StaffPanel>
  );
}

function Releases({ d }: { d: CrashCounts }) {
  return (
    <>
      <p className="flush">{d.total} in total{d.different > d.items.length ? `, the ${d.items.length} most frequent of ${d.different} kinds below` : ""}.</p>
      {d.releases.map((r) => (
        <section key={nameOf(r)} className="stack" aria-label={nameOf(r)}>
          <h3 className="flush small">{nameOf(r)}: {r.count}</h3>
          <StaffRows label={`Errors in ${nameOf(r)}`}>
            {d.items.filter((i) => i.platform === r.platform && i.release === r.release).map((i) => (
              <StaffRow key={`${i.route} ${i.digest}`} label={`${i.route}: ${i.count}`} title={<code>{i.route}</code>} tags={<span className="tag">{i.count}</span>}
                meta={<>{i.digest ? <>code <code>{i.digest}</code></> : "no code"} · last on {formatDay(i.last_day)}</>} />
            ))}
          </StaffRows>
        </section>
      ))}
    </>
  );
}

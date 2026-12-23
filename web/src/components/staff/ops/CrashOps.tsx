"use client";
// Staff: how often the web app showed its error page. Route patterns, error codes and counts; never a person or an address.
import { useState } from "react";
import { staffOps } from "@/lib/api/staffOps";
import { SegmentedControl } from "@/components/kit";
import { formatDay } from "@/lib/format";
import { StaffPanel, StaffRow, StaffRows, useStaffList } from "../staffKit";

const DAYS = [{ value: "1", label: "Today" }, { value: "7", label: "7 days" }, { value: "30", label: "30 days" }];

export function CrashOps() {
  const [days, setDays] = useState("7");
  const q = useStaffList(() => staffOps.crashes(Number(days)), [days]);
  return (
    <StaffPanel title="Page errors" state={q} isEmpty={(d) => d.total === 0} empty="No error page was shown in this time."
      note="How often members and visitors saw the error page, by kind of page. A code can be looked up in the web server's log. Anyone can send a report, so read the numbers as a hint. Kept for 30 days."
      filter={<SegmentedControl label="Period" options={DAYS} value={days} onChange={setDays} />}>
      {(d) => (
        <>
          <p className="flush">{d.total} in total{d.different > d.items.length ? `, the ${d.items.length} most frequent of ${d.different} kinds below` : ""}.</p>
          <StaffRows label="Page errors">
            {d.items.map((i) => (
              <StaffRow key={`${i.route} ${i.digest}`} label={`${i.route}: ${i.count}`} title={<code>{i.route}</code>} tags={<span className="tag">{i.count}</span>}
                meta={<>{i.digest ? <>code <code>{i.digest}</code></> : "in the browser, no code"} · last on {formatDay(i.last_day)}</>} />
            ))}
          </StaffRows>
        </>
      )}
    </StaffPanel>
  );
}

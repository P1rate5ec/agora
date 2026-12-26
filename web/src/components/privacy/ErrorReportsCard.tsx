"use client";
// The member's switch for error reports from this browser.
import { useState, useSyncExternalStore } from "react";
import { reportsAllowed, setReportsAllowed } from "@/lib/crash";

const nothing = () => () => {};

export function ErrorReportsCard() {
  const [, redraw] = useState(0);
  const on = useSyncExternalStore(nothing, reportsAllowed, () => true);
  return (
    <section className="card stack" aria-labelledby="errors-h">
      <h2 id="errors-h" className="gh">Error reports</h2>
      <p className="small muted flush">When something breaks, Agora counts which kind of page it was and where in the code. Nothing you wrote, saw or typed is sent, and nothing that says who you are.</p>
      <label className="row">
        <input type="checkbox" checked={on} onChange={(e) => { setReportsAllowed(e.target.checked); redraw((n) => n + 1); }} />
        <span>Send error reports from this browser</span>
      </label>
    </section>
  );
}

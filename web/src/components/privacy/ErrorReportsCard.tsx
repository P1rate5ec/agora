"use client";
// The member's switch for error reports from this browser.
import { useEffect, useState } from "react";
import { reportsAllowed, setReportsAllowed } from "@/lib/crash";

export function ErrorReportsCard() {
  const [on, setOn] = useState(true);
  useEffect(() => setOn(reportsAllowed()), []);
  return (
    <section className="card stack" aria-labelledby="errors-h">
      <h2 id="errors-h" className="gh">Error reports</h2>
      <p className="small muted flush">When something breaks, Agora counts which kind of page it was and where in the code. Nothing you wrote, saw or typed is sent, and nothing that says who you are.</p>
      <label className="row">
        <input type="checkbox" checked={on} onChange={(e) => { setReportsAllowed(e.target.checked); setOn(reportsAllowed()); }} />
        <span>Send error reports from this browser</span>
      </label>
    </section>
  );
}

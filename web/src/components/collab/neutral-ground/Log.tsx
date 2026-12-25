"use client";
import { useEffect, useRef, useState } from "react";
import { When } from "@/lib/format/When";
import { LOG_PAGE, ng, type LogLine, type Room } from "./client";
import { LIST, Problem, errText } from "./parts";
import { logText } from "./words";

export function Log({ room }: { room: Room }) {
  const [open, setOpen] = useState(false);
  return (
    <details className="card" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Log: what happened in this room</summary>
      {open && <Lines room={room} />}
    </details>
  );
}

function Lines({ room }: { room: Room }) {
  const [lines, setLines] = useState<LogLine[]>([]);
  const [more, setMore] = useState(false);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  async function load(offset: number) {
    setBusy(true);
    try {
      const page = await ng.log(room.session_id, offset);
      if (!alive.current) return;
      setLines((l) => (offset ? [...l, ...page] : page));
      setMore(page.length === LOG_PAGE);
      setError(null);
    } catch (e) {
      if (alive.current) setError(errText(e));
    } finally {
      if (alive.current) setBusy(false);
    }
  }
  useEffect(() => {
    alive.current = true;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the first page
    void load(0);
    return () => { alive.current = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [room]);
  return (
    <div className="stack" style={{ marginTop: 12 }}>
      <p className="small muted">Newest first. People of the other group are shown as their group. File names and contents are not in the log.</p>
      <Problem text={error} />
      <ul className="stack" style={LIST}>
        {lines.map((l, i) => <li key={`${l.at}-${i}`} className="spread"><span>{logText(room, l)}</span><span className="small muted"><When at={l.at} /></span></li>)}
      </ul>
      {busy && <p role="status" className="small muted">Loading…</p>}
      {more && !busy && <div><button type="button" className="btn btn-sm" onClick={() => void load(lines.length)}>Show more</button></div>}
    </div>
  );
}

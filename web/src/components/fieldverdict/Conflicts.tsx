"use client";
import { useState } from "react";
import { fieldVerdict, type Standing } from "@/lib/api/fieldVerdict";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState } from "@/components/ui";
import { Select } from "@/components/kit";
import { useAct } from "../houseexam/parts";

export function Conflicts({ me, setMe }: { me: Standing; setMe: (m: Standing) => void }) {
  const makers = useApi(() => fieldVerdict.makers(), []);
  const [chosen, setChosen] = useState("");
  const { busy, act, error } = useAct();
  const active = me.conflicts.filter((c) => !c.ends_at).map((c) => c.vendor);
  const save = async (work: () => Promise<Standing>, done: string) => { const m = await act(work, done); if (m) { setMe(m); setChosen(""); } };
  return (
    <div className="stack">
      <p>If you work for, are paid by, or hold shares in a company that makes one of the models, say so here. You are then never shown its models, and votes you already gave on them stop counting.</p>
      {error}
      <Async state={makers} skeleton="field">
        {(all) => {
          const free = all.filter((m) => !active.includes(m));
          return free.length === 0 ? <p className="small muted">{all.length ? "You have listed every maker that takes part." : "No model takes part yet."}</p> : (
            <form className="row" aria-label="Add a conflict" onSubmit={(ev) => { ev.preventDefault(); void save(() => fieldVerdict.declare(chosen || free[0]!), "Saved."); }}>
              <div className="field"><label htmlFor="cf-m">Maker</label><Select id="cf-m" value={chosen || free[0]!} onChange={setChosen} options={free.map((m) => ({ value: m, label: m }))} /></div>
              <button className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "I have a tie to this maker"}</button>
            </form>
          );
        }}
      </Async>
      {me.conflicts.length === 0 ? <EmptyState k="middle" text="You have not listed a tie to any maker." compact /> : (
        <ul className="ait-list" aria-label="Your ties to makers">
          {me.conflicts.map((c) => (
            <li key={c.vendor} className="card spread">
              <div><strong>{c.vendor}</strong><p className="small muted">{c.source === "email" ? "Because of your e-mail address." : c.ends_at ? `Ended. You are still not shown its models until ${formatDay(c.ends_at)}.` : "You told us."}</p></div>
              {c.source === "declared" && !c.ends_at && <ConfirmButton danger={false} label="This has ended" question="Has your tie to this maker ended? It still applies for another 90 days." yesLabel="It has ended" disabled={busy} onConfirm={() => save(() => fieldVerdict.withdraw(c.vendor), "Saved.")} />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

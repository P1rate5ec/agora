"use client";
import { useState } from "react";
import { SCOPE_KINDS, folklore } from "@/lib/api/folklore";
import { formatMonth } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Select } from "@/components/kit/Select";
import { Async, EmptyState } from "@/components/ui";
import { AskButton } from "@/components/Confirm";
import { useAction } from "@/components/story/useAction";
import { ActionStatus } from "@/components/story/ActionStatus";
import { cap, scopeLabel } from "./labels";

const PAGE = 200;

export function BrowseEntries() {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("");
  const [offset, setOffset] = useState(0);
  const list = useApi(() => folklore.entries(q, kind, offset), [q, kind, offset]);
  const action = useAction();
  return (
    <div className="stack">
      <form className="row" role="search" onSubmit={(e) => { e.preventDefault(); setOffset(0); setQ(text.trim()); }}>
        <div className="field" style={{ flex: "1 1 200px" }}>
          <label htmlFor="fo-q">Search</label>
          <input id="fo-q" type="search" maxLength={200} value={text} onChange={(e) => setText(e.target.value)} placeholder="A method, instrument or funder" />
        </div>
        <div className="field" style={{ flex: "0 1 200px" }}>
          <label htmlFor="fo-kind">About</label>
          <Select id="fo-kind" value={kind} onChange={(v) => { setKind(v); setOffset(0); }}
            options={[{ value: "", label: "Anything" }, ...SCOPE_KINDS.map((k) => ({ value: k, label: cap(k) }))]} />
        </div>
        <button type="submit" className="btn" style={{ alignSelf: "flex-end" }}>Search</button>
      </form>
      <ActionStatus error={action.error} done={action.done} />
      <Async state={list}>
        {(rows) => rows.length === 0 ? <EmptyState k="transmit" text={q || kind ? "Nothing matches." : "No confirmed entries yet."} /> : (
          <>
            <ul className="stack plain" aria-label="Confirmed entries">
              {rows.map((e) => (
                <li key={e.id} className="card stack">
                  <span className="small muted">{scopeLabel(e.scope)}</span>
                  <p style={{ margin: 0, overflowWrap: "anywhere" }}>{e.text}</p>
                  <div className="spread">
                    <span className="small muted">Confirmed by {e.confirmations} insiders{e.last_confirmed ? `, last in ${formatMonth(e.last_confirmed, { short: true })}` : ""}</span>
                    {e.reported ? <span className="tag">You reported this</span> : (
                      <AskButton label="Report" prompt="What is wrong with it?" submitLabel="Report" required maxLength={200}
                        onSubmit={async (reason) => {
                          await action.run(async () => {
                            await folklore.report(e.id, reason);
                            list.setData((d) => (d ?? []).map((x) => (x.id === e.id ? { ...x, reported: true } : x)));
                          }, "Reported. A moderator can see it.");
                        }} />
                    )}
                  </div>
                </li>
              ))}
            </ul>
            <div className="row">
              {offset > 0 && <button type="button" className="btn btn-sm" onClick={() => setOffset(offset - PAGE)}>Previous</button>}
              {rows.length === PAGE && <button type="button" className="btn btn-sm" onClick={() => setOffset(offset + PAGE)}>Next</button>}
            </div>
          </>
        )}
      </Async>
    </div>
  );
}

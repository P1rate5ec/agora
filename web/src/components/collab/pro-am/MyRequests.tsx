"use client";
import { useState } from "react";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { PAGE, proam, type ProamRequestView } from "@/lib/api/proam";
import { useApi } from "@/lib/useApi";
import { RequestFacts, RequestMeta } from "./common";
import { ManageRequest } from "./ManageRequest";
import { RequestBuilder } from "./RequestBuilder";

const STATUS: Record<string, string> = {
  open: "Open", pending_review: "Being checked by staff", blocked: "Not approved", closed: "Closed", expired: "Past deadline",
};

export function nextStep(r: ProamRequestView): string {
  if (r.to_check) return `Your turn: check ${r.to_check} ${r.to_check === 1 ? "submission" : "submissions"}.`;
  if (r.offers_waiting) return `Your turn: ${r.offers_waiting} ${r.offers_waiting === 1 ? "offer is" : "offers are"} waiting for your answer.`;
  if (r.status === "pending_review") return "Agora staff read it before anyone else can see it. You are told when they decide.";
  if (r.status === "blocked") return "Staff did not approve it. You can change it and send it again.";
  if (r.status === "expired") return "The deadline passed. Set a new one to reopen it.";
  if (r.status === "closed") return "Closed.";
  return r.spots_left < r.max_takers ? "Waiting for your helpers." : "Waiting for someone to offer.";
}

export function MyRequests() {
  const [limit, setLimit] = useState(PAGE);
  const list = useApi(() => proam.mine(limit), [limit]);
  const [form, setForm] = useState<{ editing?: ProamRequestView } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  if (form) {
    return <RequestBuilder editing={form.editing} onCancel={() => setForm(null)} onSaved={(r) => {
      setForm(null);
      setNotice(r.status === "pending_review" ? "Saved. Staff will check it before anyone else sees it." : "Posted. It is open to amateurs now.");
      list.reload();
    }} />;
  }
  return (
    <div className="stack">
      <div className="row"><button type="button" className="btn btn-primary" onClick={() => { setNotice(null); setForm({}); }}>Post a request</button></div>
      {notice && <p role="status" className="notice">{notice}</p>}
      <Async state={list} empty={(d) => d.length === 0} emptyState={<EmptyState title="No requests yet" text="Ask skilled amateurs for observations, builds, data or recordings." />}>
        {(rows) => (
          <div className="stack">
            {rows.map((r) => (
              <article key={r.id} className="card stack" aria-label={r.title}>
                <div className="spread"><h2 style={{ margin: 0 }}>{r.title}</h2><StatusTag status={r.status} label={STATUS[r.status] ?? r.status} /></div>
                <RequestMeta r={r} />
                <p style={{ margin: 0 }}><strong>{nextStep(r)}</strong></p>
                {r.review_note && <p className="notice">From staff: {r.review_note}</p>}
                <div className="row">
                  <button type="button" className="btn btn-sm" aria-expanded={open === r.id} onClick={() => setOpen(open === r.id ? null : r.id)}>
                    {open === r.id ? "Hide" : "Manage"}</button>
                </div>
                {open === r.id && (
                  <>
                    <details><summary>What you asked for</summary><RequestFacts r={r} /></details>
                    <ManageRequest r={r} onChanged={list.reload} onEdit={() => setForm({ editing: r })} />
                  </>
                )}
              </article>
            ))}
            {rows.length >= limit && limit < 200 && <button type="button" className="btn" onClick={() => setLimit(Math.min(200, limit + PAGE))}>Load more</button>}
          </div>
        )}
      </Async>
    </div>
  );
}

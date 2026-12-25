"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { ACCESS, RIGHTS, SIZES, datafinder, labelOf, type InboxRequest } from "@/lib/api/datafinder";
import { groups } from "@/lib/api";
import { useApi, useQuery } from "@/lib/useApi";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { Select, SwitchRow, toast } from "@/components/kit";
import { When } from "@/lib/format/When";
import { Dataset } from "./Search";
import { REQUEST_LABELS } from "./MyRequests";

const message = (x: unknown) => (x instanceof Error ? x.message : "That did not work.");

export function MyGroup({ initial }: { initial: string }) {
  const mine = useQuery(["groups", "mine"], () => groups.mine());
  const [picked, setPicked] = useState(initial);
  return (
    <Async state={mine} skeleton="row" empty={(d) => d.length === 0}
      emptyState={<EmptyState title="No group yet" text="Data is listed by a group. Join or start one first." actions={[{ label: "Groups", href: "/chats" }]} />}>
      {(all) => {
        const list = all.filter((g) => !["discuss", "datafinder_conversation", "interview"].includes(g.kind));
        const id = list.some((g) => g.id === picked) ? picked : list[0]?.id;
        if (!id) return <EmptyState title="No group yet" text="Data is listed by a group. Join or start one first." actions={[{ label: "Groups", href: "/chats" }]} />;
        return (
          <div className="stack">
            <div className="field"><label htmlFor="df-g">Group</label>
              <Select id="df-g" value={id} onChange={setPicked} options={list.map((g) => ({ value: g.id, label: g.name }))} /></div>
            <Inbox key={`in-${id}`} groupId={id} />
            <Cards key={`cards-${id}`} groupId={id} />
          </div>
        );
      }}
    </Async>
  );
}

function Inbox({ groupId }: { groupId: string }) {
  const list = useApi(() => datafinder.inbox(groupId), [groupId]);
  const [error, setError] = useState<string | null>(null);
  async function act(fn: () => Promise<unknown>, done: string) {
    setError(null);
    try { await fn(); toast(done); } catch (x) { setError(message(x)); }
    list.reload();
  }
  return (
    <section className="stack" aria-label="Requests to this group">
      <h2>Requests to this group</h2>
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      <Async state={list} skeleton="row" empty={(d) => d.length === 0} emptyState={<p className="muted">No requests yet.</p>}>
        {(rows) => <ul className="stack so-list">{rows.map((r) => <Request key={r.id} r={r} act={act} />)}</ul>}
      </Async>
    </section>
  );
}

function Request({ r, act }: { r: InboxRequest; act: (fn: () => Promise<unknown>, done: string) => Promise<void> }) {
  return (
    <li className="card stack">
      {r.dataset && <Dataset d={r.dataset} />}
      <div className="row small muted"><StatusTag status={r.status} label={REQUEST_LABELS[r.status]} /><When at={r.created_at} /></div>
      {r.searcher ? <p>From <Link href={`/profile/${encodeURIComponent(r.searcher.user_id)}`}><strong>{r.searcher.display_name}</strong></Link></p>
        : <p className="small">From a researcher{r.searcher_fields.length ? ` working in ${r.searcher_fields.join(", ")}` : ""}. Their name is shown only if you agree.</p>}
      {r.message && <blockquote className="so-text small">{r.message}</blockquote>}
      {r.can_decide && (
        <div className="row">
          <ConfirmButton className="btn-primary" danger={false} label="Agree to talk" yesLabel="Name our group"
            question="They will see your group's name, you will see theirs, and a private conversation opens."
            onConfirm={() => act(() => datafinder.decide(r.id, true), "Conversation opened")} />
          <ConfirmButton label="Decline" question="Decline? They will not learn who you are." yesLabel="Decline"
            onConfirm={() => act(() => datafinder.decide(r.id, false), "Declined")} />
        </div>
      )}
      {r.status === "pending" && !r.can_decide && <p className="small muted">A group admin or the person who listed this data decides.</p>}
      {r.conversation_group_id && <div><Link className="btn btn-sm btn-primary" href={`/chats/${encodeURIComponent(r.conversation_group_id)}`}>Open conversation</Link></div>}
      {r.deal_id && <p className="small">A draft deal was made: <Link href={`/escrow/${encodeURIComponent(r.deal_id)}`}>open it</Link>.</p>}
      {r.can_propose_deal && <DealForm id={r.id} act={act} />}
      {r.status === "revealed" && !r.can_propose_deal && !r.deal_id && <p className="small muted">Agree the terms in your conversation. Deals with payment are not available here.</p>}
    </li>
  );
}

function DealForm({ id, act }: { id: string; act: (fn: () => Promise<unknown>, done: string) => Promise<void> }) {
  const [title, setTitle] = useState("Data access");
  const [amount, setAmount] = useState("");
  return (
    <details>
      <summary>Propose a paid deal</summary>
      <form className="stack" aria-label="Propose a deal" onSubmit={(e) => {
        e.preventDefault();
        const cents = Math.round(Number(amount) * 100);
        if (title.trim() && cents > 0) void act(() => datafinder.deal(id, { title: title.trim(), amount_minor: cents, currency: "CAD" }), "Draft deal made");
      }}>
        <div className="field"><label htmlFor={`df-t-${id}`}>Title</label><input id={`df-t-${id}`} type="text" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} required /></div>
        <div className="field"><label htmlFor={`df-a-${id}`}>Amount (CAD)</label><input id={`df-a-${id}`} type="number" min="0.01" step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} required /></div>
        <div className="row"><button type="submit" className="btn btn-sm">Make draft deal</button></div>
      </form>
    </details>
  );
}

function Cards({ groupId }: { groupId: string }) {
  const list = useApi(() => datafinder.cards(groupId), [groupId]);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <section className="stack" aria-label="Data this group lists">
      <div className="spread"><h2>Data this group lists</h2>
        {!adding && <button type="button" className="btn btn-sm" onClick={() => setAdding(true)}>Describe a dataset</button>}</div>
      {adding && <CardForm groupId={groupId} onDone={() => { setAdding(false); list.reload(); }} onCancel={() => setAdding(false)} />}
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      <Async state={list} skeleton="row" empty={(d) => d.every((c) => !c.active)} emptyState={<p className="muted">Nothing listed yet.</p>}>
        {(cards) => (
          <ul className="stack so-list">
            {cards.filter((c) => c.active).map((c) => (
              <li key={c.id} className="card stack">
                <Dataset d={c} />
                <p className="small muted">Rights: {labelOf(RIGHTS, c.rights_status)}{c.conditions.length > 0 && !c.share_conditions && " · details hidden from searches"}</p>
                {c.can_remove && (
                  <div><ConfirmButton label="Remove" question="Stop listing this dataset?" yesLabel="Remove" onConfirm={async () => {
                    setError(null);
                    try { await datafinder.removeCard(c.id); } catch (x) { setError(message(x)); }
                    list.reload();
                  }} /></div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Async>
    </section>
  );
}

function CardForm({ groupId, onDone, onCancel }: { groupId: string; onDone: () => void; onCancel: () => void }) {
  const [modality, setModality] = useState("");
  const [organism, setOrganism] = useState("");
  const [size, setSize] = useState("medium");
  const [details, setDetails] = useState("");
  const [share, setShare] = useState(false);
  const [access, setAccess] = useState("on_request");
  const [rights, setRights] = useState("unclear");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function save(e: FormEvent) {
    e.preventDefault();
    if (!modality.trim()) { setError("Say what kind of data it is."); return; }
    setBusy(true);
    setError(null);
    try {
      await datafinder.addCard(groupId, {
        modality: modality.trim(), organism: organism.trim(), size_bucket: size, access_terms: access, rights_status: rights,
        conditions: details.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 10), share_conditions: share,
      });
      toast("Listed");
      onDone();
    } catch (x) {
      setError(message(x));
      setBusy(false);
    }
  }
  return (
    <form className="card stack" onSubmit={save} aria-label="Describe a dataset" noValidate>
      <p className="notice">Describe it, never upload it. Use broad words: if only your lab works on something, naming it tells people who you are.</p>
      <div className="field"><label htmlFor="dc-m">Kind of data</label><input id="dc-m" type="text" maxLength={100} value={modality} onChange={(e) => setModality(e.target.value)} placeholder="for example RNA-seq, MRI, survey" /></div>
      <div className="field"><label htmlFor="dc-o">Organism or material</label><input id="dc-o" type="text" maxLength={100} value={organism} onChange={(e) => setOrganism(e.target.value)} /></div>
      <div className="field"><label htmlFor="dc-s">Size</label><Select id="dc-s" value={size} onChange={setSize} options={[...SIZES]} /></div>
      <div className="field"><label htmlFor="dc-a">Access</label><Select id="dc-a" value={access} onChange={setAccess} options={[...ACCESS]} /></div>
      <div className="field"><label htmlFor="dc-r">Who holds the rights</label><Select id="dc-r" value={rights} onChange={setRights} options={[...RIGHTS]} /></div>
      <div className="field"><label htmlFor="dc-d">Details (optional, comma separated)</label><input id="dc-d" type="text" maxLength={1000} value={details} onChange={(e) => setDetails(e.target.value)} /></div>
      <SwitchRow label="Show the details in searches" hint="Off: only your group sees them, and searches do not match on them." checked={share} onChange={(e) => setShare(e.target.checked)} />
      {error && <p role="alert" className="alert alert-error">{error}</p>}
      <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : "List it"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button></div>
    </form>
  );
}

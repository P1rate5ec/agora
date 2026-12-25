"use client";
import "@/styles/settle.css";
import { useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { tickles, type CanonEntry, type Proposal, type Tickle } from "@/lib/api/tickles";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { Chips } from "@/components/kit";
import { useAction } from "@/components/settleit/parts";
import { Canon, type Compose } from "./Canon";
import { ProposalCard } from "./ProposalCard";
import { Reality } from "./Reality";
import { KINDS, Report } from "./parts";

function Composer({ t, compose, setCompose, onSent }: { t: Tickle; compose: Compose; setCompose: (c: Compose) => void; onSent: () => void }) {
  const [text, setText] = useState("");
  const [name, setName] = useState("");
  const { run, busy, problem } = useAction(onSent);
  const branch = t.branches?.find((b) => b.id === compose.branchId);
  const title = compose.mode === "fork" ? `New branch after entry ${compose.entry!.position}` : compose.mode === "rewrite" ? `Rewrite entry ${compose.entry!.position}`
    : branch ? `Add to the branch ${branch.name}` : "Propose the next entry";
  async function submit(e: FormEvent) {
    e.preventDefault();
    const sent = await run(() => tickles.propose(t.id, {
      text: text.trim(),
      ...(compose.mode === "fork" ? { parent_canon_id: compose.entry!.id, branch_name: name.trim() } : {}),
      ...(compose.mode === "rewrite" ? { replaces_canon_id: compose.entry!.id } : {}),
      ...(compose.mode === "add" && compose.branchId ? { branch_id: compose.branchId } : {}),
    }));
    if (sent) { setText(""); setName(""); setCompose({ mode: "add", branchId: compose.branchId }); }
  }
  return (
    <form className="card stack" onSubmit={(e) => void submit(e)} aria-label="Propose an addition">
      <h2>{title}</h2>
      {compose.mode === "fork" && <div className="field"><label htmlFor="pr-branch">Branch name (optional)</label><input id="pr-branch" maxLength={80} value={name} onChange={(e) => setName(e.target.value)} /></div>}
      <div className="field"><label htmlFor="pr-text">Your words</label>
        <textarea id="pr-text" rows={3} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} required placeholder={compose.mode === "rewrite" ? compose.entry!.text : undefined} /></div>
      {problem}
      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={busy || !text.trim()}>Propose</button>
        {compose.mode !== "add" && <button type="button" className="btn btn-ghost" onClick={() => setCompose({ mode: "add", branchId: compose.branchId })}>Cancel</button>}
      </div>
    </form>
  );
}

function Manage({ t, reload }: { t: Tickle; reload: () => void }) {
  const router = useRouter();
  const [title, setTitle] = useState(t.title);
  const [premise, setPremise] = useState(t.premise);
  const { run, busy, problem } = useAction(reload);
  return (
    <details className="card">
      <summary>Manage this tickle</summary>
      <form className="stack" aria-label="Manage this tickle" onSubmit={(e) => { e.preventDefault(); void run(() => tickles.edit(t.id, { title: title.trim(), premise: premise.trim() })); }}>
        <div className="field"><label htmlFor="mg-title">Title</label><input id="mg-title" minLength={3} maxLength={200} required value={title} onChange={(e) => setTitle(e.target.value)} /></div>
        <div className="field"><label htmlFor="mg-premise">Premise</label><textarea id="mg-premise" rows={3} maxLength={5000} value={premise} onChange={(e) => setPremise(e.target.value)} /></div>
        {problem}
        <div className="row">
          <button type="submit" className="btn btn-sm btn-primary" disabled={busy}>Save</button>
          <button type="button" className="btn btn-sm" onClick={() => void run(() => tickles.edit(t.id, { archived: t.status !== "archived" }))}>{t.status === "archived" ? "Reopen" : "Archive (read only)"}</button>
          <ConfirmButton label={t.visibility === "public" ? "Make private" : "Make public"} danger={false}
            question={t.visibility === "public" ? "Hide it from everyone outside the group?" : "Let any signed-in member read it and propose?"}
            onConfirm={async () => { await run(() => tickles.edit(t.id, { visibility: t.visibility === "public" ? "private" : "public" })); }} />
          <ConfirmButton label="Delete" question="Delete it for good? Only possible while nobody else has added anything." yesLabel="Delete"
            onConfirm={async () => { if (await run(() => tickles.remove(t.id))) router.push("/tickles"); }} />
        </div>
      </form>
    </details>
  );
}

const TABS = [{ id: "open", label: "Open for votes" }, { id: "rejected", label: "Did not pass" }, { id: "withdrawn", label: "Withdrawn" }];

function Proposals({ t, version, reload }: { t: Tickle; version: number; reload: () => void }) {
  const [tab, setTab] = useState<Proposal["status"]>("open");
  const [offset, setOffset] = useState(0);
  const state = useApi(() => tickles.proposals(t.id, tab, offset), [t.id, tab, offset, version]);
  return (
    <section aria-labelledby="pr-h" className="stack">
      <h2 id="pr-h">Proposals</h2>
      <Chips label="Which proposals" items={TABS} value={tab} onChange={(v) => { setTab(v as Proposal["status"]); setOffset(0); }} />
      <Async state={state} skeleton="row" empty={(d) => !d.items.length} emptyState={<p className="muted small">{tab === "open" ? "Nothing is waiting for votes. Write the next entry." : "None."}</p>}>
        {(d) => (
          <>
            <ul className="stack" style={{ listStyle: "none", padding: 0 }}>{d.items.map((p) => <ProposalCard key={p.id} p={p} canon={t.canon} branches={t.branches} reload={reload} />)}</ul>
            <div className="row">
              {offset > 0 && <button type="button" className="btn btn-sm" onClick={() => setOffset(Math.max(0, offset - 50))}>Earlier</button>}
              {d.next_offset != null && <button type="button" className="btn btn-sm" onClick={() => setOffset(d.next_offset!)}>Later</button>}
            </div>
          </>
        )}
      </Async>
    </section>
  );
}

export function TickleView({ t: fresh, reload }: { t: Tickle; reload: () => void }) {
  // Pages of a long canon loaded after the first one. Every refresh brings the first page again, so they are re-read then.
  const [more, setMore] = useState<{ items: CanonEntry[]; next: number | null } | null>(null);
  const t: Tickle = more ? { ...fresh, canon: [...(fresh.canon ?? []), ...more.items], canon_next: more.next } : fresh;
  async function loadMore() {
    const page = await tickles.canon(t.id, t.canon_next ?? t.canon?.at(-1)?.position ?? 0);
    setMore({ items: [...(more?.items ?? []), ...page.items], next: page.next_after });
  }
  const [branch, setBranch] = useState<string | null>(null);
  const [compose, setCompose] = useState<Compose>({ mode: "add", branchId: null });
  const [version, setVersion] = useState(0);
  const composer = useRef<HTMLDivElement>(null);
  const refresh = () => { setVersion((v) => v + 1); setMore(null); reload(); };
  const where: Compose = compose.mode === "add" ? { mode: "add", branchId: branch } : compose;
  return (
    <div className="stack">
      <header className="stack">
        {t.premise && <p className="settle-pre">{t.premise}</p>}
        <div className="row">
          <span className="tag">{KINDS[t.kind]}</span>
          <span className="tag">{t.visibility === "public" ? "Public" : "Group only"}</span>
          {t.group_name && <span className="small muted">{t.group_name}</span>}
          <Report target="tickle" id={t.id} what="this tickle" />
        </div>
        {t.archived && <p className="notice" role="status">Archived: it can be read, nothing can be added.</p>}
        {!t.is_member && !t.archived && <p className="notice">You can propose; only the group&rsquo;s members vote.</p>}
      </header>
      <Canon t={t} branch={branch} onBranch={setBranch} onMore={loadMore} reload={refresh}
        onCompose={(c) => { setCompose(c); composer.current?.scrollIntoView?.({ block: "center" }); }} />
      {!t.archived && <div ref={composer}><Composer t={t} compose={where} setCompose={setCompose} onSent={refresh} /></div>}
      <Proposals t={t} version={version} reload={refresh} />
      {t.kind === "scifi_real" && <Reality t={t} reload={refresh} />}
      {t.can_manage && <Manage t={t} reload={refresh} />}
    </div>
  );
}

export function TickleDetail({ id }: { id: string }) {
  const state = useApi(() => tickles.get(id), [id]);
  return (
    <div className="fx">
      <PageHeader title={state.data?.title ?? "Tickle"} topBarTitle="Tickle" showTitleOnPhone back={{ href: "/tickles", label: "Tickles" }} />
      {state.data ? <TickleView t={state.data} reload={state.reload} /> : <Async state={state} skeleton="post">{() => null}</Async>}
    </div>
  );
}

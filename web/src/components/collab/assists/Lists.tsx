"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { SwitchRow, toast } from "@/components/kit";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { When } from "@/lib/format/When";
import { ReportContent } from "@/components/ReportContent";
import { ApiError } from "@/lib/api/http";
import { useApi, type ApiState } from "@/lib/useApi";
import { PAGE, assists, kindLabel, problem, type Mine } from "./api";
import { DraftFields, LinkOut, Words, lengthNote, type Draft } from "./parts";

/** A list with "Load more" that keeps every page after an action. */
export function usePages(load: (offset: number) => Promise<Mine[]>) {
  const [pages, setPages] = useState(1);
  const state = useApi(async () => {
    const all: Mine[] = [];
    let last = 0;
    for (let i = 0; i < pages; i++) {
      const page = await load(i * PAGE);
      all.push(...page);
      last = page.length;
      if (last < PAGE) break;
    }
    return { rows: all, more: last === PAGE };
  }, [pages]);
  return { state, more: () => setPages((p) => p + 1) };
}

type Pages = ReturnType<typeof usePages>;

function Rows({ pages, label, empty, children }: {
  pages: Pages; label: string; empty: string; children: (a: Mine, reload: () => void) => React.ReactNode;
}) {
  const state: ApiState<{ rows: Mine[]; more: boolean }> = pages.state;
  return (
    <Async state={state} skeleton="card">
      {({ rows, more }) => rows.length === 0 ? <EmptyState k="aid" text={empty} /> : (
        <div className="stack">
          <ul className="stack" aria-label={label} style={{ listStyle: "none", padding: 0, margin: 0 }}>
            {rows.map((a) => <li key={a.id} className="card stack">{children(a, state.reload)}</li>)}
          </ul>
          {more && <button type="button" className="btn" onClick={pages.more} disabled={state.fetching}>Load more</button>}
        </div>
      )}
    </Async>
  );
}

function Head({ who, userId, a, label, mine }: { who: string; userId: string; a: Mine; label: string; /** The reader has to answer. */ mine?: boolean }) {
  return (
    <div className="spread">
      <span>
        {who} <Link href={`/profile/${encodeURIComponent(userId)}`}><strong>{label}</strong></Link>
        <span className="small muted"> · {kindLabel(a.context_kind)} · <When at={a.created_at} />{a.edited ? " · corrected" : ""}</span>
      </span>
      <StatusTag status={a.status} label={a.status === "pending" ? (mine ? "Waiting for you" : "Waiting for them") : undefined} />
    </div>
  );
}

function ReceivedCard({ a, reload }: { a: Mine; reload: () => void }) {
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function run(fn: () => Promise<unknown>, done: string) {
    setBusy(true);
    setErr(null);
    try {
      await fn();
      toast(done);
    } catch (x) {
      // Gone (withdrawn, or the writer can no longer be reached): the card leaves with the reload, so say it outside it.
      if (x instanceof ApiError && x.status === 404) toast({ message: "That thank-you was withdrawn and is no longer here.", tone: "error" });
      else setErr(problem(x));
    } finally {
      setBusy(false);
      reload();  // also after a refusal: the writer may have changed or withdrawn it
    }
  }
  return (
    <>
      <Head who="From" userId={a.giver_id} label={a.giver_name} a={a} mine />
      <Words text={a.text} />
      <LinkOut link={a.link} />
      {a.status === "pending" && (
        <div className="stack">
          <p className="small" style={{ margin: 0 }}><strong>Your turn:</strong> accept it or decline it.</p>
          <label className="check"><input type="checkbox" checked={show} onChange={(ev) => setShow(ev.target.checked)} /> Show it on my profile</label>
          <div className="row">
            <button type="button" className="btn btn-sm btn-primary" disabled={busy}
              onClick={() => run(() => assists.respond(a.id, { accept: true, visible: show, sha256: a.sha256 }),
                show ? "Accepted. It now shows on your profile." : "Accepted. Only you and the writer can see it.")}>Accept</button>
            <ConfirmButton label="Decline" question="Decline this thank-you? This cannot be undone." yesLabel="Yes, decline"
              onConfirm={() => run(() => assists.respond(a.id, { accept: false }), "Declined.")} />
          </div>
        </div>
      )}
      {a.status === "accepted" && (
        <SwitchRow label="Show on my profile" hint={a.visible ? "Members who see your profile can read it." : "Only you and the writer can see it."}
          checked={!!a.visible} disabled={busy}
          onChange={(ev) => { const on = ev.target.checked; run(() => assists.setVisible(a.id, on), on ? "Now on your profile." : "Hidden from your profile."); }} />
      )}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div className="row"><Link href={`/assists/${encodeURIComponent(a.id)}`} className="small">Check the seal</Link><ReportContent surface="assists:assist" id={a.id} what="this thank-you" /></div>
    </>
  );
}

function Correct({ a, onDone }: { a: Mine; onDone: (saved: boolean) => void }) {
  const [draft, setDraft] = useState<Draft>({ text: a.text, kind: a.context_kind ?? "other", link: a.link ?? "" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const limits = useApi(() => assists.limits(), []);
  async function save(ev: FormEvent) {
    ev.preventDefault();
    if (!limits.data || !lengthNote(draft.text.trim().length, limits.data).ok) return setErr("Check the length of your text.");
    setBusy(true);
    try {
      await assists.edit(a.id, { text: draft.text.trim(), context_kind: draft.kind, link: draft.link.trim() || null });
      toast("Saved and sealed again.");
      onDone(true);
    } catch (x) {
      setErr(problem(x));
      setBusy(false);
    }
  }
  return (
    <Async state={limits} skeleton="field">
      {(l) => (
        <form className="stack" onSubmit={save} aria-label="Correct your thank-you" noValidate>
          <DraftFields draft={draft} onChange={setDraft} limits={l} />
          {err && <p role="alert" className="alert alert-error">{err}</p>}
          <div className="row">
            <button className="btn btn-sm btn-primary" disabled={busy}>{busy ? "Saving…" : "Save changes"}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => onDone(false)}>Cancel</button>
          </div>
        </form>
      )}
    </Async>
  );
}

function GivenCard({ a, reload }: { a: Mine; reload: () => void }) {
  const [editing, setEditing] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function withdraw() {
    setErr(null);
    try {
      await assists.withdraw(a.id);
      toast("Withdrawn. Its words are erased.");
    } catch (x) {
      setErr(problem(x));
    }
    reload();
  }
  return (
    <>
      <Head who="To" userId={a.receiver_id} label={a.receiver_name} a={a} />
      {a.status === "withdrawn" ? <p className="small muted" style={{ margin: 0 }}>You withdrew this. Its words were erased.</p> : !editing && (
        <>
          <Words text={a.text} />
          <LinkOut link={a.link} />
        </>
      )}
      {a.status === "pending" && (editing
        ? <Correct a={a} onDone={(saved) => { setEditing(false); if (saved) reload(); }} />
        : (
          <>
            <p className="small" style={{ margin: 0 }}>Waiting for {a.receiver_name} to answer. Nothing for you to do.</p>
            <div className="row">
              {(a.edits_left ?? 0) > 0 && <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>Correct</button>}
              <ConfirmButton label="Withdraw" question="Withdraw it? Its words are erased, and it still counts toward your limits."
                yesLabel="Yes, withdraw" onConfirm={withdraw} />
            </div>
          </>
        ))}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {a.status !== "withdrawn" && <div><Link href={`/assists/${encodeURIComponent(a.id)}`} className="small">Check the seal</Link></div>}
    </>
  );
}

export function Received({ pages }: { pages: Pages }) {
  return (
    <Rows pages={pages} label="Thank-yous you received" empty="No thank-yous yet. They appear here when someone writes one for you.">
      {(a, reload) => <ReceivedCard a={a} reload={reload} />}
    </Rows>
  );
}

export function Given({ pages }: { pages: Pages }) {
  return (
    <Rows pages={pages} label="Thank-yous you wrote" empty="You have not thanked anyone yet.">
      {(a, reload) => <GivenCard a={a} reload={reload} />}
    </Rows>
  );
}

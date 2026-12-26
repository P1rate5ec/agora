"use client";
import { useState } from "react";
import { account } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import { grantshelf, type BorrowedLoan } from "@/lib/api/grantshelf";
import { useApi } from "@/lib/useApi";
import { formatAbsolute } from "@/lib/format";
import { unwrapKey, type Identity } from "@/lib/vault/crypto";
import { openContent, type OpenedContent } from "@/lib/vault/entries";
import { ContentView } from "@/components/vault/ContentView";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState, StatusTag } from "@/components/ui";
import { grantName, message, PART_LABELS, PenName, STATES } from "./shared";

/** The borrower's side: accept the terms, read, give back, say thanks. */
export function Borrowed({ identity }: { identity: Identity | null }) {
  const me = useApi(() => account.me(), []);
  const list = useApi(() => grantshelf.borrowed(), []);
  const [opened, setOpened] = useState<{ content: OpenedContent; code: string; name: string; id: string } | null>(null);
  const [terms, setTerms] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function act(fn: () => Promise<string | void>) {
    setErr(null);
    setNote(null);
    try {
      const n = await fn();
      if (n) setNote(n);
    } catch (x) {
      setErr(x instanceof ApiError && x.status === 410 ? "This loan has ended." : message(x));
    }
    list.reload();
  }
  const title = (l: BorrowedLoan) => `${PART_LABELS[l.part]}${l.application ? `, ${grantName(l.application)}` : ""}`;
  const read = (l: BorrowedLoan) => act(async () => {
    const c = await grantshelf.content(l.id);
    const key = await unwrapKey(c.wrapped_key, identity!).catch(() => { throw new Error("This was lent to an earlier vault key of yours. Return it and ask again."); });
    setOpened({ content: await openContent(c, key), code: c.watermark_id, name: title(l), id: l.id });
  });

  return (
    <div className="stack">
      {note && <p role="status" className="alert">{note}</p>}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {opened && identity && <ContentView content={{ ...opened.content, title: opened.name }} heading={opened.name} watermark={{ name: me.data?.display_name || "You", code: opened.code }} onClose={() => setOpened(null)} />}
      <section className="card stack" aria-labelledby="bo-h">
        <h2 id="bo-h">What I borrowed</h2>
        <Async state={list} skeleton="row" empty={(d) => d.length === 0} emptyState={<EmptyState k="shelf" title="You have not borrowed anything" text="Search the shelf and ask for a part that would help you." />}>
          {(rows) => (
            <ul className="vault-rows">
              {rows.map((l) => (
                <li key={l.id} className="stack">
                  <div>
                    <div className="vault-row-title">{title(l)}</div>
                    <div className="row small"><StatusTag status={l.state} label={STATES[l.state]} />
                      <span className="muted">{l.state === "active" ? `Until ${formatAbsolute(l.expires_at!)}` : `Asked ${formatAbsolute(l.requested_at)}`}</span>
                      <span className="muted">Lent by <PenName who={l.application?.lender} fallback="an anonymous member" /></span></div>
                  </div>
                  {l.state === "active" && l.key_changed && <p role="note" className="alert alert-warning small">You have a new vault key since, so this copy no longer opens. Return it and ask again.</p>}
                  {l.state === "active" && terms === l.id && !l.terms_accepted && (
                    <div className="vault-panel stack">
                      <h3>Terms of this loan</h3>
                      <ul className="small">{l.terms.map((t) => <li key={t}>{t}</li>)}</ul>
                      <p className="small muted">The lender sees each time you open it.</p>
                      <div><button type="button" className="btn btn-sm btn-primary" onClick={() => void act(async () => { await grantshelf.acceptTerms(l.id); setTerms(null); return "Accepted. You can read it now."; })}>I accept these terms</button></div>
                    </div>
                  )}
                  <div className="row">
                    {l.state === "active" && !l.terms_accepted && terms !== l.id && <button type="button" className="btn btn-sm btn-primary" onClick={() => setTerms(l.id)}>Read the terms</button>}
                    {l.state === "active" && l.terms_accepted && !l.key_changed && (identity
                      ? <button type="button" className="btn btn-sm btn-primary" onClick={() => void read(l)}>Read it</button>
                      : <span className="small muted">Unlock your vault key at the top of this page to read it.</span>)}
                    {l.state === "requested" && <ConfirmButton label="Take back my request" yesLabel="Take it back" question="Take back this request?" danger={false} onConfirm={() => act(async () => { await grantshelf.giveBack(l.id); return "Request taken back."; })} />}
                    {l.state === "active" && <ConfirmButton label="Return it" yesLabel="Return it" question="Return it now? You cannot open it again." danger={false} className="btn-sm"
                      onConfirm={() => act(async () => { await grantshelf.giveBack(l.id); if (opened?.id === l.id) setOpened(null); return "Returned."; })} />}
                    {l.terms_accepted && !l.thanked && <AskButton label="Say thanks" prompt="Thank-you note to the lender" required
                      onSubmit={(t) => act(async () => { await grantshelf.thank(l.id, t.slice(0, 500)); return "Sent. Only the lender sees it."; })} />}
                    {l.thanked && <span className="small muted">You said thanks</span>}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Async>
      </section>
    </div>
  );
}

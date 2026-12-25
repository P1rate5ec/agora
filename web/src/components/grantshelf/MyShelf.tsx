"use client";
import { useState } from "react";
import { grantshelf, type OwnGrant, type Part } from "@/lib/api/grantshelf";
import { useApi } from "@/lib/useApi";
import { unwrapKey, type Identity } from "@/lib/vault/crypto";
import { openContent, type OpenedContent } from "@/lib/vault/entries";
import { ContentView } from "@/components/vault/ContentView";
import { ConfirmButton } from "@/components/Confirm";
import { Async, EmptyState } from "@/components/ui";
import { DescribeForm } from "./DescribeForm";
import { PartUpload } from "./PartUpload";
import { GrantLine, grantName, message, PART_LABELS, SCOPES } from "./shared";

export function MyShelf({ identity }: { identity: Identity | null }) {
  const list = useApi(() => grantshelf.mine(), []);
  const info = useApi(() => grantshelf.info(), []);
  const [adding, setAdding] = useState(false);
  const [work, setWork] = useState<{ id: string; what: "part" | "change" } | null>(null);
  const [opened, setOpened] = useState<{ content: OpenedContent; name: string } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function act(fn: () => Promise<string | void>) {
    setErr(null);
    setNote(null);
    try {
      const n = await fn();
      if (n) setNote(n);
      list.reload();
    } catch (x) {
      setErr(message(x));
    }
  }
  const read = (g: OwnGrant, part: Part) => act(async () => {
    const d = await grantshelf.doc(g.id, part, true);
    const key = await unwrapKey(d.owner_wrapped_key, identity!).catch(() => { throw new Error("This text was locked with an earlier vault key. Put it on the shelf again to keep lending it."); });
    setOpened({ content: await openContent({ ...d, ciphertext: d.ciphertext! }, key), name: `${grantName(g)}, ${PART_LABELS[part]}` });
  });

  return (
    <div className="stack">
      {info.data && <p role="note" className="notice">{info.data.notice}</p>}
      {note && <p role="status" className="alert">{note}</p>}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {opened && identity && <ContentView content={{ ...opened.content, title: opened.name }} heading={opened.name} note="Your own copy, as borrowers see it." onClose={() => setOpened(null)} />}
      {adding && (
        <section className="card stack" aria-labelledby="ms-new">
          <h2 id="ms-new">Lend an application</h2>
          <DescribeForm onCancel={() => setAdding(false)} onDone={(g) => {
            setAdding(false);
            setNote("Saved. Now add at least one text: nobody can find it before that.");
            setWork({ id: g.id, what: "part" });
            list.reload();
          }} />
        </section>
      )}
      <section className="card stack" aria-labelledby="ms-h">
        <div className="spread"><h2 id="ms-h">My shelf</h2>{!adding && <button type="button" className="btn btn-sm" onClick={() => { setAdding(true); setNote(null); }}>Lend an application</button>}</div>
        <Async state={list} skeleton="row" empty={(d) => d.length === 0}
          emptyState={<EmptyState k="shelf" title="You are not lending anything" text="An old application, funded or not, shows others how it is done. You decide who borrows it, and for how long." />}>
          {(rows) => (
            <ul className="vault-rows">
              {rows.map((g) => (
                <li key={g.id} className="stack">
                  <GrantLine g={g} />
                  <p className="small muted">{g.offers.length ? `Found by: ${SCOPES[g.audience.scope].toLowerCase()}. ${g.show_lender === "pen_name" ? "Your pen name shows." : "Nobody sees that it is yours."}`
                    : "Not visible yet: add a text."}</p>
                  {g.offers.map((p) => (
                    <div key={p} className="spread small">
                      <span>{PART_LABELS[p]}</span>
                      <span className="row">
                        {identity && <button type="button" className="btn btn-sm" aria-label={`Read my ${PART_LABELS[p]}, ${grantName(g)}`} onClick={() => void read(g, p)}>Read</button>}
                        <ConfirmButton label="Remove" yesLabel="Remove" danger={false} className="btn-sm btn-ghost" question={`Take the ${PART_LABELS[p].toLowerCase()} off the shelf? Running loans of it end.`}
                          onConfirm={() => act(async () => { await grantshelf.removePart(g.id, p); return "Taken off the shelf."; })} />
                      </span>
                    </div>
                  ))}
                  <div className="row">
                    <button type="button" className="btn btn-sm" aria-expanded={work?.id === g.id && work.what === "part"} onClick={() => setWork({ id: g.id, what: "part" })}>Add a text</button>
                    <button type="button" className="btn btn-sm" aria-expanded={work?.id === g.id && work.what === "change"} onClick={() => setWork({ id: g.id, what: "change" })}>Who can find it</button>
                    <ConfirmButton label="Withdraw" yesLabel="Withdraw" question="Withdraw this application? The texts are deleted and every loan ends."
                      onConfirm={() => act(async () => { await grantshelf.withdraw(g.id); setWork(null); return "Withdrawn."; })} />
                  </div>
                  {work?.id === g.id && work.what === "part" && (!identity ? <p role="note" className="alert alert-warning">Unlock or set up your vault key at the top of this page first. The text is encrypted with it before it leaves this browser.</p>
                    : <Async state={info} skeleton="field">{(i) => <PartUpload grant={g} identity={identity} info={i} onCancel={() => setWork(null)}
                        onDone={(p) => { setWork(null); setErr(null); setNote(`Encrypted and on the shelf: ${PART_LABELS[p].toLowerCase()}.`); list.reload(); }} />}</Async>)}
                  {work?.id === g.id && work.what === "change" && <div className="vault-panel"><DescribeForm grant={g} onCancel={() => setWork(null)} onDone={() => { setWork(null); setNote("Saved."); list.reload(); }} /></div>}
                </li>
              ))}
            </ul>
          )}
        </Async>
      </section>
    </div>
  );
}

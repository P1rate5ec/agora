"use client";
import { useState } from "react";
import { ENTRY_PAGE, vault, type VaultEntry } from "@/lib/api/vault";
import { useApi } from "@/lib/useApi";
import { decryptMeta, unwrapKey, wrapKey, type Identity } from "@/lib/vault/crypto";
import { openContent, previewKind, readMeta, type FileInfo, type OpenedContent } from "@/lib/vault/entries";
import { Async, EmptyState } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { formatAbsolute } from "@/lib/format";
import { ContentView } from "./ContentView";
import { EarlierKey } from "./EarlierKey";
import { EntryHistory } from "./EntryHistory";
import { EntryProof, isStamped, ProofCheck } from "./EntryProof";
import { KIND_LABELS, NewEntry } from "./NewEntry";
import { isNotFound } from "./recoveryShared";
import { ShareForm } from "./ShareForm";

/** An entry with what this browser could read of it. `key` null: locked with another key, or damaged. */
interface Row extends VaultEntry { key: Uint8Array<ArrayBuffer> | null; title: string; file: FileInfo | null }
type Panel = "share" | "history" | "proof";

/** Titles are encrypted too: read them here with each entry's own key (the list carries no content). */
async function readable(e: VaultEntry, id: Identity): Promise<Row> {
  try {
    const key = await unwrapKey(e.owner_wrapped_key!, id);
    const m = readMeta(e.encrypted_meta ? await decryptMeta(e.encrypted_meta, key) : {});
    return { ...e, key, title: m.title, file: m.file };
  } catch {
    return { ...e, key: null, title: "", file: null };
  }
}

export function VaultEntries({ identity }: { identity: Identity }) {
  const [older, setOlder] = useState<Row[]>([]);
  const [end, setEnd] = useState(false);
  const load = async (offset: number) => Promise.all((await vault.list(ENTRY_PAGE, offset)).map((e) => readable(e, identity)));
  const list = useApi(async () => {
    const first = await load(0);
    setOlder([]);
    setEnd(first.length < ENTRY_PAGE);
    return first;
  }, [identity.publicKeyB64]);
  const [opened, setOpened] = useState<{ id: string; content: OpenedContent } | null>(null);
  const [panel, setPanel] = useState<{ id: string; what: Panel } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [more, setMore] = useState(false);
  const rows = [...(list.data ?? []), ...older];
  const locked = rows.filter((r) => !r.key);

  async function act(fn: () => Promise<void>) {
    setErr(null);
    setNote(null);
    try {
      await fn();
    } catch (x) {
      setErr(x instanceof Error ? x.message : "Something went wrong");
    }
  }
  const open = (r: Row) => act(async () => {
    const full = await vault.get(r.id);
    try {
      setOpened({ id: r.id, content: await openContent({ ...full, ciphertext: full.ciphertext!, nonce: full.nonce! }, r.key!) });
    } catch {
      throw new Error("This entry could not be decrypted. It may be damaged.");
    }
  });
  const remove = (r: Row) => act(async () => {
    // "Not found": an earlier try did it, and only the answer got lost.
    try { await vault.remove(r.id); } catch (e) { if (!isNotFound(e)) { list.reload(); throw e; } }
    if (opened?.id === r.id) setOpened(null);
    setPanel(null);
    list.reload();
  });
  const loadMore = async () => {
    setMore(true);
    await act(async () => {
      const next = await load(rows.length);
      setOlder((o) => [...o, ...next]);
      setEnd(next.length < ENTRY_PAGE);
    });
    setMore(false);
  };
  async function moveToCurrentKey(old: Identity): Promise<number> {
    let n = 0;
    try {
      for (const r of locked) {
        const key = await unwrapKey(r.owner_wrapped_key!, old).catch(() => null);
        if (!key) continue;
        await vault.rewrap(r.id, await wrapKey(key, identity.publicKeyB64));
        n += 1;
      }
    } catch (e) {
      list.reload(); // some may have moved, this one too
      throw e;
    }
    if (n) {
      setNote(n === 1 ? "Done. That entry opens with your current key now." : `Done. ${n} entries open with your current key now.`);
      list.reload();
    }
    return n;
  }
  const toggle = (id: string, what: Panel) => setPanel((p) => (p?.id === id && p.what === what ? null : { id, what }));

  const form = (
    <NewEntry key="new" identity={identity} onSaved={(stamped) => {
      setErr(null);
      setNote(stamped ? "Encrypted, saved and time-stamped." : "Encrypted and saved. The time stamp follows in a few minutes.");
      list.reload();
    }} />
  );
  const mine = (
    <section key="mine" className="card stack" aria-labelledby="ve-h">
      <h2 id="ve-h">My entries</h2>
      <Async state={list} skeleton="row" skeletonCount={3} empty={(d) => d.length === 0}
        emptyState={<EmptyState k="storehouse" title="Your vault is empty" text="Save an idea, a method or a file. It is encrypted here and gets a time stamp." />}>
        {() => (
          <ul className="vault-rows">
            {rows.map((r) => {
              const name = r.title || r.file?.name || "Untitled entry";
              const on = (w: Panel) => panel?.id === r.id && panel.what === w;
              const tab = (w: Panel, label: string) => (
                <button type="button" className="btn btn-sm" aria-expanded={on(w)} aria-label={`${label}: ${name}`} onClick={() => toggle(r.id, w)}>{label}</button>
              );
              return (
                <li key={r.id} className="stack">
                  <div>
                    <div className="vault-row-title">{r.key ? name : "Locked with an earlier key"}</div>
                    <div className="row small muted">
                      <span>{KIND_LABELS[r.kind] ?? "Entry"}</span>
                      <span>{isStamped(r) ? `Stamped ${formatAbsolute(r.timestamp!.at)}` : "Waiting for its time stamp"}</span>
                      {!!r.active_shares && <span>{r.active_shares === 1 ? "Shared with one person" : `Shared with ${r.active_shares} people`}</span>}
                    </div>
                  </div>
                  <div className="row">
                    {r.key && <button type="button" className="btn btn-sm" aria-label={`Open: ${name}`} onClick={() => void open(r)}>Open</button>}
                    {r.key && tab("share", "Share")}
                    {tab("history", "History")}
                    {r.key && tab("proof", "Proof")}
                    <ConfirmButton label="Delete" yesLabel="Delete" onConfirm={() => remove(r)}
                      question={`Delete ${r.key ? `"${name}"` : "this entry"}? It cannot be brought back, and everyone you shared it with loses it. Only the time stamp stays, which reveals nothing by itself.`} />
                  </div>
                  {panel?.id === r.id && (
                    <div className="vault-panel">
                      {on("share") && r.key && <ShareForm entryId={r.id} entryKey={r.key} myPublicKey={identity.publicKeyB64}
                        savesCopy={!!r.file && previewKind({ file: r.file, bytes: new Uint8Array() }) === "none"} onChanged={list.reload} />}
                      {on("history") && <EntryHistory entryId={r.id} />}
                      {on("proof") && <EntryProof entry={r} identity={identity} />}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </Async>
      {!end && rows.length > 0 && <div><button type="button" className="btn btn-sm" disabled={more} onClick={() => void loadMore()}>{more ? "Loading…" : "Show older entries"}</button></div>}
    </section>
  );

  return (
    <div className="stack">
      {note && <p role="status" className="alert">{note}</p>}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {locked.length > 0 && <EarlierKey count={locked.length} onKey={moveToCurrentKey} />}
      {opened && <ContentView content={opened.content} heading="Untitled entry" onClose={() => setOpened(null)} />}
      {/* keyed, so what is being typed survives when the first entry moves the list to the top */}
      {rows.length ? [mine, form] : [form, mine]}
      <ProofCheck />
    </div>
  );
}

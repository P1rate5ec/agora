"use client";
import { useState } from "react";
import Link from "next/link";
import { formatAbsolute } from "@/lib/format";
import { account, vault } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import type { VaultShare } from "@/lib/api/vault";
import { useApi } from "@/lib/useApi";
import { unwrapKey, type Identity } from "@/lib/vault/crypto";
import { openContent, type OpenedContent } from "@/lib/vault/entries";
import { Async, EmptyState } from "@/components/ui";
import { ContentView } from "./ContentView";

const from = (s: VaultShare) => s.owner_name || "A connection";

export function SharedWithMe({ identity }: { identity: Identity }) {
  const me = useApi(() => account.me(), []);
  const list = useApi(() => vault.sharedWithMe(), []);
  const [opened, setOpened] = useState<{ content: OpenedContent; code: string; share: VaultShare } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function open(s: VaultShare) {
    setErr(null);
    setBusy(s.id);
    try {
      const c = await vault.openShare(s.id);
      const key = await unwrapKey(c.wrapped_key, identity).catch(() => { throw new Error(c.recipient_key_changed
        ? "This was shared with your previous vault key. Ask them to share it again." : "This browser's key does not open it. Unlock the vault with the key it was shared with, or ask them to share it again."); });
      const content = await openContent(c, key).catch(() => { throw new Error("The content could not be decrypted. Ask them to share it again."); });
      setOpened({ content, code: c.watermark_id, share: s });
    } catch (x) {
      if (x instanceof ApiError && x.status === 410) {
        setErr("This is no longer shared with you.");
        list.reload();
      } else setErr(x instanceof Error ? x.message : "Could not open it");
    } finally {
      setBusy(null);
    }
  }
  return (
    <div className="stack">
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {opened && <ContentView content={opened.content} heading={`From ${from(opened.share)}`} note={`Shared by ${from(opened.share)} until ${formatAbsolute(opened.share.expires_at)}`}
        watermark={{ name: me.data?.display_name || "You", code: opened.code }} onClose={() => setOpened(null)} />}
      <section className="card stack" aria-labelledby="swm-h">
        <h2 id="swm-h">Shared with me</h2>
        <p className="small muted">The person who shared something can see when you open it.</p>
        <Async state={list} skeleton="row" empty={(d) => d.length === 0}
          emptyState={<EmptyState k="storehouse" title="Nothing here" text="When a connection shares a vault entry with you, it shows here until its time limit." />}>
          {(rows) => (
            <ul className="vault-rows">
              {rows.map((s) => (
                <li key={s.id} className="spread">
                  <span>
                    <span className="vault-row-title">From <Link href={`/profile/${encodeURIComponent(s.owner_id)}`}>{from(s)}</Link></span>
                    <span className="small muted" style={{ display: "block" }}>Until {formatAbsolute(s.expires_at)}{s.recipient_key_changed ? " · locked to your previous key" : ""}</span>
                  </span>
                  <button type="button" className="btn btn-sm" disabled={busy === s.id} aria-label={`Open what ${from(s)} shared`} onClick={() => void open(s)}>{busy === s.id ? "Opening…" : "Open"}</button>
                </li>
              ))}
            </ul>
          )}
        </Async>
      </section>
    </div>
  );
}

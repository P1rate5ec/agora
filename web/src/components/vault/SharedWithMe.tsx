"use client";
import { formatAbsolute } from "@/lib/format";
import { useState } from "react";
import { vault } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth/AuthProvider";
import { decryptEntry, decryptMeta, unwrapKey, type Identity } from "@/lib/vault/crypto";
import { Watermarked } from "./Watermarked";
import { EmptyState } from "@/components/ui";
import { Skeleton, ErrorState } from "@/components/kit";

export function SharedWithMe({ identity }: { identity: Identity }) {
  const { session } = useAuth();
  const list = useApi(() => vault.sharedWithMe(), []);
  const [opened, setOpened] = useState<{ text: string; watermark: string } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function open(shareId: string) {
    setErr(null);
    let keyChanged = false;
    try {
      const c = await vault.openShare(shareId);
      keyChanged = !!c.recipient_key_changed;
      const k = await unwrapKey(c.wrapped_key, identity);
      const title = c.encrypted_meta ? String((await decryptMeta(c.encrypted_meta, k)).title ?? "") : "";
      const text = await decryptEntry(c.ciphertext, c.nonce, k);
      setOpened({ text: title ? `${title}\n\n${text}` : text, watermark: c.watermark_id });
    } catch (x) {
      setErr(keyChanged ? "This was shared with your previous vault key. Ask the owner to share it again."
        : x instanceof Error ? x.message : "Could not open");
    }
  }
  return (
    <div className="stack">
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {opened && <Watermarked text={opened.text} watermark={opened.watermark} viewer={session?.userId ?? "you"} onClose={() => setOpened(null)} />}
      <section className="card" aria-label="Shared with me">
        <h2>Shared with me</h2>
        {list.error ? <ErrorState message={list.error} onRetry={list.reload} />
          : list.loading || !list.data ? <Skeleton variant="row" count={2} label="Loading shared entries" />
          : list.data.length === 0 ? <EmptyState text="Nothing has been shared with you." />
          : list.data.map((s) => (
            <div key={s.id} className="spread">
              <span>From {s.owner_id} <span className="small muted">until {formatAbsolute(s.expires_at)}</span></span>
              <button className="btn btn-sm" onClick={() => open(s.id)}>Open (view-only)</button>
            </div>
          ))}
      </section>
    </div>
  );
}

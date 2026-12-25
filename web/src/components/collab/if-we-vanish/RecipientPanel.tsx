"use client";
import { useState } from "react";
import { Async } from "@/components/ui";
import { VaultKeyPanel } from "@/components/vault/VaultKeyPanel";
import { ifwevanish, type Deposit, type ReleasedKey } from "@/lib/api/ifwevanish";
import { download } from "@/lib/browserCrypto";
import { useApi } from "@/lib/useApi";
import { b64d, type Identity } from "@/lib/vault/crypto";
import { MyKey } from "./MyKey";
import { Field, Problem, useAct } from "./parts";
import { bytesOf, openFile, rebuildKey } from "./sealing";

/** What a recipient sees: what to have ready now, and how to open it after a release. */
export function RecipientPanel({ d }: { d: Deposit }) {
  const [identity, setIdentity] = useState<Identity | null>(null);
  if (d.state === "cancelled") return null;
  const split = d.mode === "threshold";
  return (
    <section className="card stack" aria-label="Your part as recipient">
      <h2>{d.state === "released" ? "It was released to you" : "You are named to receive this"}</h2>
      {d.state !== "released" && <p style={{ margin: 0 }}>If {d.depositor_name} falls silent and the release agents agree, you can open it here.{split && " For that you need your vault key: keep a backup of it."}</p>}
      {split && <MyKey identity={identity} onIdentity={setIdentity} why={d.state === "released" ? "A release agent who still has to pass a key piece on to you asks for this code on a call."
        : "Before a release, a release agent calls you and asks for this code. Read it out on the call; do not send it in a chat."} />}
      {d.can.includes("receive") && <Receive d={d} identity={identity} onIdentity={setIdentity} />}
    </section>
  );
}

function Receive({ d, identity, onIdentity }: { d: Deposit; identity: Identity | null; onIdentity: (i: Identity | null) => void }) {
  const state = useApi(() => ifwevanish.key(d.id), [d.id]);
  return (
    <Async state={state} skeleton="field">
      {(k) => {
        if (k.mode === "threshold" && !k.shares?.length) {
          return <div className="stack"><p style={{ margin: 0 }}>{k.shares_ready ?? 0} of {k.k} key pieces have arrived for you. Ask the other release agents to pass theirs on, and read them your code.</p>
            <div><button type="button" className="btn btn-sm" onClick={state.reload}>Check again</button></div></div>;
        }
        if (k.mode === "threshold" && !identity) return <><p style={{ margin: 0 }}>The key pieces are here. Unlock your vault key to open the deposit.</p><VaultKeyPanel identity={identity} onIdentity={onIdentity} /></>;
        return <Open k={k} id={d.id} identity={identity} />;
      }}
    </Async>
  );
}

const webAddress = (uri: string | undefined) => (uri && /^https?:\/\//i.test(uri) ? uri : null);

function Open({ k, id, identity }: { k: ReleasedKey; id: string; identity: Identity | null }) {
  const [copy, setCopy] = useState<File | null>(null);
  const [opened, setOpened] = useState<{ name: string; text: string | null } | null>(null);
  const { busy, err, act } = useAct();
  const where = webAddress(k.ciphertext_location.uri);
  async function open() {
    const file = await act(async () => {
      const key = k.mode === "threshold" ? await rebuildKey(k.shares!, identity!, k.share_ref!) : b64d(k.key_b64!);
      const bytes = k.has_copy ? b64d((await ifwevanish.copy(id)).ciphertext_b64) : await bytesOf(copy!);
      const f = await openFile(bytes, key, k.artifact_sha256);
      const short = f.type.startsWith("text/plain") && f.size < 20_000;  // written instructions: show them, too
      return { f, text: short ? new TextDecoder().decode(await bytesOf(f)) : null };
    });
    if (file) { download(file.f, file.f.name); setOpened({ name: file.f.name, text: file.text }); }
  }
  return (
    <div className="stack">
      {!k.has_copy && (
        <>
          <p style={{ margin: 0 }}>First get the encrypted copy: {where ? <a href={where} target="_blank" rel="noopener noreferrer nofollow" style={{ overflowWrap: "anywhere" }}>{where}</a>
            : <span style={{ overflowWrap: "anywhere" }}>{k.ciphertext_location.uri || k.ciphertext_location.notes || "the depositor left no address"}</span>}. Then choose it here.</p>
          <Field label="Encrypted copy">{(p) => <input {...p} type="file" onChange={(e) => setCopy(e.target.files?.[0] ?? null)} />}</Field>
        </>
      )}
      <div><button type="button" className="btn btn-primary" disabled={busy || (!k.has_copy && !copy)} onClick={() => void open()}>{busy ? "Opening…" : "Open and download"}</button></div>
      <Problem text={err} />
      {opened && <p role="status" className="alert">Opened and checked: {opened.name}. It was saved to your downloads. Files from other people can be harmful: look before you run them.</p>}
      {opened?.text && <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }} aria-label="Deposited instructions">{opened.text}</pre>}
    </div>
  );
}

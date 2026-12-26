"use client";
import { useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { toast } from "@/components/kit";
import { Async } from "@/components/ui";
import { VaultKeyPanel } from "@/components/vault/VaultKeyPanel";
import { ifwevanish, type Deposit, type MyShare } from "@/lib/api/ifwevanish";
import { safetyCode } from "@/lib/crypto/recovery";
import { useApi } from "@/lib/useApi";
import type { Identity } from "@/lib/vault/crypto";
import { MyKey } from "./MyKey";
import { Field, Problem, useAct } from "./parts";
import { passOn } from "./sealing";

/** What a release agent sees: accept the part, then, only when a release is due, decide. */
export function AgentPanel({ d, onChange }: { d: Deposit; onChange: (d: Deposit) => void }) {
  const me = d.your_agent;  // from the API: the sign-in session may know this person by another id
  const [identity, setIdentity] = useState<Identity | null>(null);
  const { busy, err, act } = useAct();
  const split = d.mode === "threshold";
  const deciding = d.can.includes("decide");
  async function run(fn: () => Promise<Deposit>, done: string) {
    const n = await act(fn);
    if (n) { onChange(n); toast(done); }
  }
  return (
    <section className="card stack" aria-label="Your part as release agent">
      <h2>You are a release agent</h2>
      {d.state === "active" && !me?.accepted && (
        <>
          <p style={{ margin: 0 }}>{d.depositor_name} asks you to help decide, if they ever fall silent, whether this deposit should be opened. Until then there is nothing to do.{split && " You hold one piece of the key. It is locked to your vault key: do not lose that key."}</p>
          <div><button type="button" className="btn btn-primary" disabled={busy} onClick={() => void run(() => ifwevanish.accept(d.id), "Thank you. The depositor sees that you accepted.")}>I accept</button></div>
        </>
      )}
      {d.state === "active" && me?.accepted && <p style={{ margin: 0 }}>You accepted. We tell you if a decision is needed. If you know that {d.depositor_name} is gone, report it below.</p>}
      {d.state === "release_pending" && <p style={{ margin: 0 }}>Nothing to decide yet: {d.depositor_name} can still answer. Try to reach them yourself, outside Agora too.</p>}
      {split && !deciding && d.state !== "cancelled" && d.state !== "released" && <MyKey identity={identity} onIdentity={setIdentity} why={`${d.depositor_name} may call you and compare this code.`} />}
      {deciding && d.state === "releasable" && (
        <p style={{ margin: 0 }}>Did you try to reach {d.depositor_name}? Agree only if you are convinced that they are gone or that the reported reason is true. After {d.k} agents agree, it cannot be undone.</p>
      )}
      {deciding && !split && !me?.approved && (
        <div><ConfirmButton className="" label="Agree to the release" question="Agree? You can take it back only until enough agents have agreed." yesLabel="Yes, I agree"
          onConfirm={() => run(() => ifwevanish.approve(d.id, []), "Your approval counts.")} /></div>
      )}
      {deciding && split && <PassOn d={d} identity={identity} onIdentity={setIdentity} onChange={onChange} />}
      {d.can.includes("withdraw_approval") && (
        <div className="stack"><p style={{ margin: 0 }}>You agreed to the release. Not enough others did yet.</p>
          <div><ConfirmButton danger={false} label="Take back my approval" question="Take it back?" yesLabel="Take back" onConfirm={() => run(() => ifwevanish.withdrawApproval(d.id), "Your approval was taken back.")} /></div></div>
      )}
      <Problem text={err} />
    </section>
  );
}

/** Split key: agreeing means passing my piece on, locked again to each recipient whose code I checked. */
function PassOn({ d, identity, onIdentity, onChange }: { d: Deposit; identity: Identity | null; onIdentity: (i: Identity | null) => void; onChange: (d: Deposit) => void }) {
  const state = useApi(() => ifwevanish.myShare(d.id), [d.id, d.state, d.can.includes("withdraw_approval")]);
  return (
    <Async state={state} skeleton="field">
      {(s) => {
        const todo = s.recipients.filter((r) => !r.handed_over && !r.enough);
        if (!s.envelope) return <p role="note" className="alert alert-warning">There is no key piece for you in this deposit.</p>;
        if (!s.recipients.length) return <p role="note" className="alert alert-warning">Nobody is named to receive this deposit, so there is nobody to pass your piece to.</p>;
        if (!todo.length) return <p style={{ margin: 0 }}>{s.recipients.every((r) => r.handed_over) ? "You passed your key piece on to every recipient."
          : "The recipients have the key pieces they need. Nothing is left for you to do."}</p>;
        return (
          <>
            {s.key_changed && <p role="note" className="alert alert-warning">Your vault key changed after this deposit was made. Your piece opens only with the earlier key.</p>}
            {!identity ? <><p style={{ margin: 0 }}>{d.state === "released" ? "It was released, but a recipient still needs key pieces. To pass yours on, unlock your vault key first."
              : "To agree, unlock your vault key first. Then you pass your key piece on."}</p><VaultKeyPanel identity={identity} onIdentity={onIdentity} /></>
              : <Codes key={todo.map((r) => r.user_id).join()} d={d} share={s} todo={todo} identity={identity} onDone={(n) => { onChange(n); state.reload(); }} />}
          </>
        );
      }}
    </Async>
  );
}

function Codes({ d, share, todo, identity, onDone }: { d: Deposit; share: MyShare; todo: MyShare["recipients"]; identity: Identity; onDone: (d: Deposit) => void }) {
  const [typed, setTyped] = useState<Record<string, string>>({});
  const { busy, err, act, setErr } = useAct();
  const name = (id: string) => d.names[id] ?? "the recipient";
  async function send() {
    const chosen = todo.filter((r) => r.public_key && (typed[r.user_id] ?? "").trim());
    if (!chosen.length) return setErr("Type the code of at least one recipient.");
    const n = await act(async () => {
      for (const r of chosen) {
        if (typed[r.user_id]!.replace(/\D/g, "") !== (await safetyCode(r.public_key!)).replace(/\D/g, "")) {
          throw new Error(`The code for ${name(r.user_id)} does not match. Ask again, on a call or in person. If it still differs, do not continue: someone may be pretending to be them.`);
        }
      }
      const shares = await Promise.all(chosen.map((r) => passOn(share.envelope!, identity, share.share_ref, { user_id: r.user_id, public_key: r.public_key! })));
      return ifwevanish.approve(d.id, shares);
    });
    if (n) { toast("Your key piece was passed on."); onDone(n); }
  }
  return (
    <form className="stack" aria-label="Agree and pass on your key piece" onSubmit={(e) => { e.preventDefault(); void send(); }}>
      <p style={{ margin: 0 }}>Call each recipient, or meet them. Ask for the code on their page of this deposit and type it here. Do not take a code from a chat message.</p>
      {todo.map((r) => (r.public_key ? (
        <Field key={r.user_id} label={`Code from ${name(r.user_id)}`}>
          {(p) => <input {...p} inputMode="numeric" autoComplete="off" maxLength={40} placeholder="12345 67890 12345 67890 12345" value={typed[r.user_id] ?? ""} onChange={(e) => { setErr(null); setTyped({ ...typed, [r.user_id]: e.target.value }); }} />}
        </Field>
      ) : <p key={r.user_id} role="note" className="alert alert-warning">{name(r.user_id)} has no vault key yet, so you cannot pass your piece to them. Ask them to open this deposit and set one up.</p>))}
      <Problem text={err} />
      <div><button type="submit" className="btn btn-danger" disabled={busy}>{busy ? "Passing it on…" : d.state === "released" ? "Pass my key piece on" : "Agree and pass my key piece on"}</button></div>
    </form>
  );
}

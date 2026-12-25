"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Glyph } from "@/components/Glyph";
import { Async, EmptyState } from "@/components/ui";
import { ErrorLine, State, useAct } from "@/components/evidence/parts";
import s from "@/components/evidence/evidence.module.css";
import { ledger, type Agreement } from "@/lib/api/ledger";
import { useApi } from "@/lib/useApi";

export function AgreementState({ a }: { a: Agreement }) {
  const cur = a.versions.find((v) => v.version === a.current_version);
  if (a.status === "ended") return <State tone="quiet" k="stop">Ended</State>;
  if (a.my_turn) return <State tone="warn" k="write">Waiting for your signature</State>;
  if (cur?.status === "proposed") return <State tone="quiet" k="wait">{cur.signed_by.length} of {cur.parties.length} signed{a.active_version ? ", the signed version still counts" : ""}</State>;
  if (cur?.status === "draft") return <State tone="quiet" k="write">{a.active_version ? "Signed, and a new version is being written" : "Draft"}</State>;
  return <State tone="ok" k="done">Signed by everyone</State>;
}

export function AgreementRows({ list, h: H = "h2" }: { list: Agreement[]; h?: "h2" | "h3" }) {
  return (
    <ul className={s.list}>
      {list.map((a) => (
        <li key={a.id} className={`card ${s.item}`}>
          <Glyph k="promise" size="lg" />
          <div className={s.body}><H className={s.title}><Link href={`/ledger/agreements/${encodeURIComponent(a.id)}`}>{a.title}</Link></H><AgreementState a={a} /></div>
        </li>
      ))}
    </ul>
  );
}

export function Agreements({ groupId }: { groupId: string }) {
  const router = useRouter();
  const list = useApi(() => ledger.agreements(groupId), [groupId]);
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const { busy, error, setError, run } = useAct();
  const create = (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return setError("Give it a name.");
    void run(async () => router.push(`/ledger/agreements/${encodeURIComponent((await ledger.createAgreement({ group_id: groupId, title: title.trim() })).id)}`));
  };
  const form = open && (
    <form className="card stack" onSubmit={create} aria-label="New agreement">
      <div className="field"><label htmlFor="ag-title">Name</label><input id="ag-title" type="text" maxLength={200} autoFocus value={title} placeholder="Our paper together" onChange={(e) => setTitle(e.target.value)} /></div>
      <p className="small muted flush">You start from a short plain-language template with six parts. Nothing counts until everyone in the group has signed.</p>
      <ErrorLine text={error} />
      <div className={s.actions}><button className="btn btn-primary" disabled={busy}>Start writing</button><button type="button" className="btn btn-ghost" onClick={() => setOpen(false)}>Cancel</button></div>
    </form>
  );
  return (
    <div className="stack">
      {!open && !!list.data?.length && <div className="spread"><span /><button type="button" className="btn btn-primary" onClick={() => setOpen(true)}>New agreement</button></div>}
      {form}
      <Async state={list} empty={(d) => !d.length && !open} emptyState={<EmptyState k="promise" title="No agreements yet" text="Agree early on goals, authorship, data and code. It is easier before there is a result to argue about." actions={[{ label: "New agreement", onClick: () => setOpen(true) }]} />}>
        {(d) => <AgreementRows list={[...d].sort((a, b) => Number(b.my_turn) - Number(a.my_turn))} />}
      </Async>
    </div>
  );
}

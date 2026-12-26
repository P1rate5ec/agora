"use client";
import Link from "next/link";
import { ConfirmButton } from "@/components/Confirm";
import { ErrorLine, State, useAct } from "@/components/evidence/parts";
import { PublishButton } from "@/components/evidence/PublicNote";
import s from "@/components/evidence/evidence.module.css";
import { ipregistry, titles, type Change } from "@/lib/api/ipregistry";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { licenceName } from "./words";
import { percent } from "./fields";
import { ReportContent } from "@/components/ReportContent";

export function changeText(c: Change): string {
  const who = (u?: string | null) => (u && c.people[u]) || "Former member";
  const p = c.payload;
  if (c.kind === "transfer") return `${who(c.proposed_by)} wants to give ${percent(p.share_bps ?? 0)}% to ${who(p.to_user_id)}.${p.note ? ` "${p.note}"` : ""}`;
  if (c.kind === "public") return `${who(c.proposed_by)} wants to show this page to every member. That counts as publishing and can end patent rights.`;
  if (c.kind === "terms") return `${who(c.proposed_by)} wants new terms: ${licenceName(p.licence_key ?? "")}${p.field_of_use ? `, for ${p.field_of_use}` : ""}${p.expires_on ? `, until ${formatDay(p.expires_on)}` : ""}.${p.custom_text ? ` "${p.custom_text}"` : ""}`;
  return `${who(c.proposed_by)} wants new shares: ${(p.owners ?? []).map((o) => `${o.user_id ? who(o.user_id) : o.name} ${percent(o.share_bps)}%`).join(", ")}.`;
}
const DONE: Record<Exclude<Change["status"], "open">, string> = { done: "Done", declined: "Someone said no", withdrawn: "Taken back", outdated: "The page changed in the meantime, so this no longer applies" };

/** A change that needs several people's yes. */
export function ChangeCard({ c, onDone, meId }: { c: Change; onDone: () => void; meId?: string }) {
  const { busy, error, run } = useAct();
  const ask = c.kind === "public" && c.status === "open" && c.my_answer_needed;
  const note = useApi(() => (ask ? ipregistry.settings().then((x) => x.disclosure_warning) : Promise.resolve(null)), [ask]);
  const open = c.needed.filter((u) => !c.agreed.includes(u)).map((u) => (u === meId ? "you" : c.people[u] ?? "Former member"));
  const act = async (fn: () => Promise<unknown>, done: string) => { if (await run(fn, done)) onDone(); };
  return (
    <article className="card stack" aria-label="Proposed change">
      {c.item && <h3 className={s.title}><Link href={`/ip-registry/titles/${encodeURIComponent(c.title_id)}`}>{c.item.title}</Link></h3>}
      <p className={s.text}>{changeText(c)}</p>
      <div><ReportContent surface="ipregistry:change" id={c.id} what="this proposal" mine={c.proposed_by === meId} /></div>
      {c.status !== "open" ? <State tone="quiet" k={c.status === "done" ? "done" : "stop"}>{DONE[c.status]}</State> : <p className={s.meta}>Asked {formatDay(c.created_at)}. Waiting for {open.join(", ")}.</p>}
      <ErrorLine text={error} />
      {c.status === "open" && <div className={s.actions}>
        {ask && <PublishButton label="Agree" yesLabel="Agree to make it public" className="btn" busy={busy || !note.data} warning={note.data ?? ""} onYes={() => act(() => titles.agree(c.id, true), "Agreed")} />}
        {c.my_answer_needed && <>{!ask && <ConfirmButton label="Agree" className="" danger={false} yesLabel="Agree" disabled={busy} question={c.kind === "transfer" ? "Agree? The share moves as soon as everyone asked has agreed." : "Agree? It applies as soon as everyone asked has agreed."} onConfirm={() => act(() => titles.agree(c.id), "Agreed")} />}
          <button type="button" className="btn" disabled={busy} onClick={() => void act(() => titles.refuse(c.id), "Declined")}>Say no</button></>}
        {!c.my_answer_needed && (!meId || c.proposed_by === meId) && <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void act(() => titles.refuse(c.id), "Taken back")}>Take it back</button>}
      </div>}
    </article>
  );
}

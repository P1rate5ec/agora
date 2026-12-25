"use client";
// Staff queues that keep a feature running: payment messages, journals, labs, model comparisons, AI limits, servers for
// workspaces, and jobs that can be started by hand. Mostly for admins; the server refuses everyone else.
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { staffQueues, STAFF_JOBS, runStaffJob, type BudgetScope, type BudgetView } from "@/lib/api/staffQueues";
import { money } from "@/components/escrow/DealCard";
import { timeAgo } from "@/components/ui";
import { SegmentedControl, Select } from "@/components/kit";
import { StaffStepUp } from "@/components/StaffStepUp";
import { Id, refusalOf, StaffAction, staffErrorText, StaffPanel, StaffRow, StaffRows, useStaffList, words } from "../staffKit";

export function PaymentQueue() {
  const [show, setShow] = useState<"dead" | "held">("dead");
  const q = useStaffList(() => staffQueues.webhooks(show), [show]);
  return (
    <StaffPanel title="Payment messages" role="admin" state={q} isEmpty={(d) => d.length === 0} empty={show === "dead" ? "No payment message failed." : "No payment message is held."}
      note="Messages from the payment partner that Agora could not book. Fix the cause first, then try again."
      filter={<SegmentedControl label="Show" value={show} onChange={(x) => setShow(x as typeof show)} options={[{ value: "dead", label: "Failed" }, { value: "held", label: "Held" }]} />}>
      {(d) => (
        <StaffRows label="Payment messages">
          {d.map((w) => {
            const amount = w.amount_minor !== null && w.currency ? money(w.amount_minor, w.currency.toUpperCase()) : "no amount";
            return (
              <StaffRow key={w.id} label={`Message ${w.id}`} title={<><strong>{amount}</strong> · {words(w.raw_type || w.kind)}</>} meta={<>{w.provider} · checkout <Id>{w.checkout_id}</Id> · {timeAgo(w.received_at)} · {w.attempts} {w.attempts === 1 ? "try" : "tries"}</>}
                actions={<StaffAction label="Try again" name={`Try again: message ${w.id}`} title="Book this payment message again?" confirm="Try again" danger
                  effect={<p>Agora reads this message again. If it now matches a payment, <strong>{amount}</strong> is booked to the wallet it belongs to. The same payment is never booked twice.</p>}
                  run={async () => { const r = await staffQueues.retryWebhook(w.id); return r.status === "processed" ? "Booked." : `Tried again: it is now ${words(r.status)}.`; }} onDone={q.reload} />}>
                {w.last_error && <p className="small staff-row-text">{w.last_error}</p>}
              </StaffRow>
            );
          })}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

const BOARD = [{ value: "board_member", label: "Board member" }, { value: "handling_editor", label: "Handling editor" }, { value: "editor_in_chief", label: "Editor in chief" }];

export function JournalQueue() {
  const q = useStaffList(staffQueues.journals);
  return (
    <StaffPanel title="Journals" role="admin" state={q} isEmpty={(d) => d.length === 0} empty="No journal yet."
      actions={<StaffAction label="New journal" title="Create a journal?" confirm="Create" effect={<p>It starts in setup: members see nothing until you activate it.</p>}
        fields={[{ name: "name", label: "Name", required: true, maxLength: 200 }, { name: "field", label: "Field", required: true, maxLength: 100 }]}
        run={async (v) => { await staffQueues.createJournal(v.name!, v.field!); return "The journal is in setup."; }} onDone={q.reload} />}>
      {(d) => (
        <StaffRows label="Journals">
          {d.map((j) => (
            <StaffRow key={j.id} label={j.name} title={<strong><Link href={`/publishing/journals/${encodeURIComponent(j.id)}`}>{j.name}</Link></strong>} tags={<span className="tag">{j.status}</span>} meta={<>{j.field} · ISSN {j.issn} · {j.board.length} on the board</>}
              actions={<>
                <StaffAction label="Invite to board" name={`Invite to board of ${j.name}`} title={`Invite someone to the board of ${j.name}?`} confirm="Invite" effect={<p>They get a message and are listed on the journal&apos;s page only after they say yes.</p>}
                  fields={[{ name: "user", label: "Member id", required: true, maxLength: 64 }, { name: "role", label: "Role", options: BOARD, required: true }]}
                  run={async (v) => { await staffQueues.addBoard(j.id, v.user!, v.role!); return "Invitation sent."; }} onDone={q.reload} />
                {j.status !== "active" && <StaffAction label="Activate" name={`Activate ${j.name}`} title={`Activate ${j.name}?`} confirm="Activate" primary disabled={j.activation_problems.length > 0} effect={<p>The journal opens to submissions. This cannot be undone here.</p>}
                  fields={[{ name: "issn", label: "ISSN", maxLength: 9, hint: "Leave empty until one is assigned." }]} run={async (v) => { await staffQueues.activateJournal(j.id, v.issn ?? ""); return "The journal is open."; }} onDone={q.reload} />}
              </>}>
              {j.status !== "active" && j.activation_problems.length > 0 && <ul className="small" aria-label="Before it can open">{j.activation_problems.map((p) => <li key={p}>{p}</li>)}</ul>}
            </StaffRow>
          ))}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

export function LabQueue() {
  const q = useStaffList(staffQueues.labs);
  return (
    <StaffPanel title="Fine-tuning labs" role="admin" state={q} isEmpty={(d) => d.length === 0} empty="No lab yet."
      actions={<StaffAction label="New lab" title="Open a lab?" confirm="Open lab" effect={<p>Groups can ask this lab for help as soon as it exists. Add its experts next.</p>}
        fields={[{ name: "name", label: "Name", required: true, maxLength: 160 }, { name: "field", label: "Field", required: true, maxLength: 80 }, { name: "capacity", label: "Projects at once", type: "number", min: 1, max: 50, initial: "3", required: true }]}
        run={async (v) => { await staffQueues.createLab({ name: v.name!, field: v.field!, capacity: Math.round(Number(v.capacity)) }); return "The lab is open."; }} onDone={q.reload} />}>
      {(d) => (
        <StaffRows label="Fine-tuning labs">
          {d.map((l) => (
            <StaffRow key={l.id} label={l.name} title={<strong>{l.name}</strong>} meta={<>{l.field} · {l.staff.length} {l.staff.length === 1 ? "expert" : "experts"} · up to {l.capacity} projects</>}
              actions={<StaffAction label="Add expert" name={`Add expert to ${l.name}`} title={`Add an expert to ${l.name}?`} confirm="Add" effect={<p>With the lab role on their account they can see and run the projects groups bring to this lab.</p>}
                fields={[{ name: "user", label: "Member id", required: true, maxLength: 64 }, { name: "title", label: "Title", initial: "expert", required: true, maxLength: 80 }]}
                run={async (v) => { await staffQueues.addLabStaff(l.id, v.user!, v.title!); return "Added."; }} onDone={q.reload} />} />
          ))}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

const KEEPS = { name: "keeps", label: "Does the maker keep or train on questions?", required: true, options: [{ value: "yes", label: "Yes, or not sure (it will get no questions)" }, { value: "no", label: "No, their terms say so" }] };
const NAMES = [{ name: "label", label: "Name", required: true, maxLength: 120 }, { name: "vendor", label: "Maker", required: true, maxLength: 120 },
  { name: "domains", label: "The maker's e-mail domains", maxLength: 500, hint: "Separate with commas. People with such an address never judge this model." }];
const domainsOf = (s: string | undefined) => (s ?? "").split(",").map((x) => x.trim()).filter(Boolean);
const COLLECTION = { queued: "collecting", done: "done", failed: "no answers" } as const;

export function VerdictQueue() {
  const q = useStaffList(staffQueues.verdictModels);
  return (
    <>
      <StaffPanel title="Models compared" role="admin" state={q} isEmpty={(d) => d.models.length === 0} empty="No model takes part yet." note="Questions go only to models whose maker keeps nothing and trains on nothing."
        actions={<>
          <StaffAction label="Add a model" title="Add a model?" confirm="Add" effect={<p>From the next collection on it answers every live question. Each answer uses paid AI calls. Name the model that Agora&rsquo;s own AI really uses at this level.</p>}
            fields={[...NAMES, { name: "provider", label: "Runs through", required: true, initial: "builtin:standard", options: [{ value: "builtin:fast", label: "Agora's AI, fast" }, { value: "builtin:standard", label: "Agora's AI, standard" }, { value: "builtin:deep", label: "Agora's AI, most careful" }] }, KEEPS]}
            run={async (v) => { await staffQueues.addVerdictModel({ label: v.label!, vendor: v.vendor!, vendor_domains: domainsOf(v.domains), provider: v.provider!, zero_retention: v.keeps === "no" }); return "Added."; }} onDone={q.reload} />
          <StaffAction label="Connect a maker's API" title="Connect a model through its maker's API?" confirm="Connect" effect={<p>From the next collection on, live questions are sent to this address with your key. The maker bills that key.</p>}
            fields={[...NAMES, { name: "base_url", label: "Web address", required: true, maxLength: 300, hint: "Starts with https://" }, { name: "model_name", label: "The maker's name for the model", required: true, maxLength: 120 },
              { name: "api_style", label: "How it is called", required: true, options: [{ value: "openai", label: "OpenAI style (most makers)" }, { value: "anthropic", label: "Anthropic style" }] },
              { name: "api_key", label: "Access key", required: true, maxLength: 200, secret: true, hint: "Stored encrypted and never shown again." }, KEEPS]}
            run={async (v) => { await staffQueues.addVerdictModel({ label: v.label!, vendor: v.vendor!, vendor_domains: domainsOf(v.domains), provider: "endpoint", zero_retention: v.keeps === "no", base_url: v.base_url!, model_name: v.model_name!, api_style: v.api_style as "openai" | "anthropic", api_key: v.api_key! }); return "Connected."; }} onDone={q.reload} />
          <StaffAction label="Retire old questions" title="Retire questions past their date?" confirm="Retire" effect={<p>Questions past their end date leave the comparison. Votes already given stay counted.</p>}
            run={async () => `${(await staffQueues.rotateVerdicts()).retired} questions retired.`} onDone={q.reload} />
        </>}>
        {(d) => (
          <StaffRows label="Models compared">
            {d.models.map((m) => (
              <StaffRow key={m.id} title={<strong>{m.label}</strong>} meta={<>{m.vendor} · {m.zero_retention ? "keeps nothing" : "gets no questions"}{!m.active && " · paused"}</>}
                actions={<>
                  <StaffAction label={m.active ? "Pause" : "Resume"} name={`${m.active ? "Pause" : "Resume"} ${m.label}`} title={`${m.active ? "Pause" : "Resume"} ${m.label}?`} confirm={m.active ? "Pause" : "Resume"}
                    effect={<p>{m.active ? "It leaves the ranking at the next daily update and gets no more questions. Votes are kept." : "It takes part again, with the votes it already has."}</p>}
                    run={async () => { await staffQueues.changeVerdictModel(m.id, { active: !m.active }); return m.active ? "Paused." : "Taking part again."; }} onDone={q.reload} />
                  <StaffAction label="Correct terms" name={`Correct terms of ${m.label}`} title={`What do the maker's terms for ${m.label} say?`} confirm="Save" fields={[{ ...KEEPS, initial: m.zero_retention ? "no" : "yes" }]}
                    effect={<p>Only a model whose maker keeps nothing and trains on nothing gets questions.</p>}
                    run={async (v) => { await staffQueues.changeVerdictModel(m.id, { zero_retention: v.keeps === "no" }); return "Saved."; }} onDone={q.reload} />
                </>}>
                {m.problem && <p className="small staff-row-text">Cannot answer now: {m.problem}.</p>}
              </StaffRow>
            ))}
          </StaffRows>
        )}
      </StaffPanel>
      <StaffPanel title="Live questions by field" role="admin" state={q} isEmpty={(d) => d.fields.length === 0} empty="No live question.">
        {(d) => (
          <StaffRows label="Live questions by field">
            {d.fields.map((f) => {
              const last = d.collections?.find((c) => c.field === f.field);
              return (
                <StaffRow key={f.field} title={f.field} meta={<>{f.active_questions} live{last && <> · last collection {timeAgo(last.created_at)}: {COLLECTION[last.status]}, {last.answers} answers</>}</>}
                  actions={<StaffAction label="Collect answers" name={`Collect answers for ${f.field}`} title={`Collect answers for ${f.field}?`} confirm="Collect" effect={<p>Every model that keeps nothing answers the questions of this field it has not answered yet. This uses paid AI calls.</p>}
                    run={async () => { const r = await staffQueues.collectVerdicts(f.field); return `${r.queued ? `${r.queued} answers are being collected in the background.` : `${r.answers_created} answers collected.`}${r.problems?.length ? ` Cannot answer: ${r.problems.join("; ")}.` : ""}`; }} onDone={q.reload} />}>
                  {last?.note && <p className="small staff-row-text">{last.note}</p>}
                </StaffRow>
              );
            })}
          </StaffRows>
        )}
      </StaffPanel>
    </>
  );
}

const SCOPES = [{ value: "owner", label: "One member" }, { value: "group", label: "One group" }, { value: "system", label: "All of Agora" }];
const LIMITS = [["daily_tokens", "Tokens a day"], ["monthly_tokens", "Tokens a month"], ["daily_usd", "US$ a day"], ["monthly_usd", "US$ a month"]] as const;

export function BudgetTool() {
  const [scope, setScope] = useState<BudgetScope>("owner");
  const [id, setId] = useState("");
  const [seen, setSeen] = useState<{ scope: BudgetScope; id: string; view: BudgetView } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [stepUp, setStepUp] = useState(false);
  const [busy, setBusy] = useState(false);
  async function look(s: BudgetScope, i: string) {
    setErr(null);
    setBusy(true);
    try {
      setSeen({ scope: s, id: i, view: await staffQueues.budget(s, i) });
    } catch (e) {
      setSeen(null);
      if (refusalOf(e) === "step_up") setStepUp(true);
      else setErr(staffErrorText(e, "Could not read the limits. Try again."));
    } finally {
      setBusy(false);
    }
  }
  const target = scope === "system" ? "system" : id.trim();
  return (
    <StaffPanel title="AI limits" role="admin" note="How much AI one member, one group or all of Agora may use. The lowest limit wins.">
      <form className="stack" onSubmit={(e: FormEvent) => { e.preventDefault(); if (target) void look(scope, target); }}>
        <div className="field"><label htmlFor="bud-scope">Whose limits</label><Select id="bud-scope" value={scope} options={SCOPES} onChange={(x) => { setScope(x as BudgetScope); setSeen(null); }} /></div>
        {scope !== "system" && <div className="field"><label htmlFor="bud-id">{scope === "owner" ? "Member id" : "Group id"}</label><input id="bud-id" value={id} maxLength={64} autoComplete="off" onChange={(e) => { setId(e.target.value); setSeen(null); }} /></div>}
        <div className="row"><button type="submit" className="btn btn-sm" disabled={!target || busy}>{busy ? "Loading…" : "Show limits"}</button></div>
      </form>
      {stepUp && <StaffStepUp />}
      {err && <p role="alert" className="alert alert-error flush">{err}</p>}
      {seen && (
        <div role="group" aria-label="Current limits" className="stack">
          <ul className="plain">{LIMITS.map(([k, label]) => <li key={k} className="spread small"><span>{label}</span><strong>{seen.view.budget[k].toLocaleString("en")}</strong></li>)}</ul>
          <p className="small muted flush">Used: {seen.view.used.day.tokens.toLocaleString("en")} tokens (US${seen.view.used.day.usd.toFixed(2)}) today, {seen.view.used.month.tokens.toLocaleString("en")} (US${seen.view.used.month.usd.toFixed(2)}) this month.</p>
          <div className="row">
            <StaffAction label="Change limits" title="Change these AI limits?" confirm="Save limits" danger={seen.scope === "system"}
              effect={<p>{seen.scope === "system" ? "This applies to every member and group at once, and decides what Agora can spend on AI." : "This applies at once."} 0 stops AI use completely.</p>}
              fields={LIMITS.map(([k, label]) => ({ name: k, label, type: "number" as const, min: 0, required: true, initial: String(seen.view.budget[k]) }))}
              run={async (v) => {
                await staffQueues.setBudget(seen.scope, seen.id, { daily_tokens: Math.round(Number(v.daily_tokens)), monthly_tokens: Math.round(Number(v.monthly_tokens)), daily_usd: Number(v.daily_usd), monthly_usd: Number(v.monthly_usd) });
                return "The limits are saved.";
              }} onDone={() => void look(seen.scope, seen.id)} />
          </div>
        </div>
      )}
    </StaffPanel>
  );
}

export function WorkspaceQueue() {
  const q = useStaffList(staffQueues.operatorTasks);
  const care = useStaffList(staffQueues.workspacesNeedingCare);
  return (
    <>
      <StaffPanel title="Server tasks to do by hand" role="admin" state={q} isEmpty={(d) => d.length === 0} empty="No server task is waiting." note="Do the task in the hosting provider's panel, then report it here. The workspace waits until you do.">
        {(d) => (
          <StaffRows label="Server tasks to do by hand">
            {d.map((t) => (
              <StaffRow key={t.id} label={`Task ${t.id}`} title={<strong>{words(t.action)}</strong>} meta={<>workspace <Id>{t.workspace_id}</Id></>}
                actions={<StaffAction label="Report done" name={`Report done: task ${t.id}`} title="Report this task as done?" confirm="It is done" effect={<p>The workspace moves on as if the provider had finished: <strong>{words(t.action)}</strong>. Only report what you really did.</p>}
                  fields={[{ name: "status", label: "The server is now", required: true, options: [{ value: "running", label: "Running" }, { value: "stopped", label: "Stopped" }, { value: "destroyed", label: "Deleted" }] },
                    { name: "ip", label: "Its address", maxLength: 45 }, { name: "ref", label: "The provider's reference", maxLength: 120 },
                    { name: "sealed", label: "Windows only: the first sign-in, sealed with age to the admins' keys", multiline: true, maxLength: 4000 }]}
                  run={async (v) => { await staffQueues.completeTask(t.id, { status: v.status!, ...(v.ip ? { main_ip: v.ip } : {}), ...(v.ref ? { instance_ref: v.ref } : {}), ...(v.sealed ? { sealed_credentials: v.sealed } : {}) }); return "Reported."; }} onDone={q.reload} />}>
                <TaskDetails d={t.details} />
              </StaffRow>
            ))}
          </StaffRows>
        )}
      </StaffPanel>
      <StaffPanel title="Servers that may need help" role="admin" state={care} isEmpty={(d) => d.length === 0} empty="Every server is fine." note="Stuck, failed, or nobody left in the group. You see ids and states only.">
        {(d) => (
          <StaffRows label="Servers that may need help">
            {d.map((w) => (
              <StaffRow key={w.id} label={`Server ${w.id}`} title={<strong>{w.nobody_left ? "Nobody left in the group" : words(w.state)}</strong>}
                meta={<>workspace <Id>{w.id}</Id>, {words(w.provider)}, {words(w.state)} since {new Date(w.since).toLocaleString()}</>}
                actions={w.nobody_left ? <StaffAction label="Wipe and end" name={`Wipe and end: server ${w.id}`} title="Wipe and end this server?" confirm="Wipe it" danger reason
                  effect={<p>The server and its snapshots are deleted for good. Only possible because the group has no members left.</p>}
                  run={async (v) => { await staffQueues.endWorkspace(w.id, v.reason!); return "The server is being wiped."; }} onDone={care.reload} /> : undefined} />
            ))}
          </StaffRows>
        )}
      </StaffPanel>
      <StaffPanel title="Pay-it-forward pool" role="admin" note="Give a group money from the shared pool toward its workspace. It is a booking between wallets.">
        <div className="row">
          <StaffAction label="Grant from the pool" title="Grant money from the pool?" confirm="Grant" danger reason
            effect={(v) => <p>{Number(v.amount) > 0 ? <strong>{Number(v.amount).toFixed(2)}</strong> : "The amount"} (in the workspace&apos;s currency) moves from the shared pool to the wallet of the group that owns this workspace. One grant per billing period; it cannot be taken back here.</p>}
            fields={[{ name: "workspace", label: "Workspace id", required: true, maxLength: 64 }, { name: "amount", label: "Amount", type: "number", min: 0.01, max: 10000, required: true }]}
            run={async (v) => {
              const r = await staffQueues.poolGrant(v.workspace!, Math.round(Number(v.amount) * 100), v.reason!);
              if (!r.ok) throw new Error("pool");
              return "Granted.";
            }} />
        </div>
      </StaffPanel>
    </>
  );
}

function TaskDetails({ d }: { d: Record<string, unknown> }) {
  const rows = Object.entries(d ?? {}).filter(([, v]) => v !== null && v !== "");
  if (!rows.length) return null;
  return (
    <details><summary className="small">What to enter at the provider</summary>
      <dl className="small">{rows.map(([k, v]) => <div key={k}><dt className="muted">{words(k)}</dt><dd className="staff-row-text">{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd></div>)}</dl>
    </details>
  );
}

export function JobQueue({ modules, admin }: { modules: string[]; admin: boolean }) {
  const jobs = STAFF_JOBS.filter((j) => modules.includes(j.module) && (admin || j.role === "moderator"));
  if (!jobs.length) return null;
  return (
    <StaffPanel title="Run a job now" note="Each of these also runs on its own. Start one by hand after an outage.">
      <StaffRows label="Jobs">
        {jobs.map((j) => <StaffRow key={j.path} label={j.label} title={<strong>{j.label}</strong>} meta={j.does}
          actions={<StaffAction label="Run now" name={`Run now: ${j.label}`} title={`${j.label}: run now?`} confirm="Run now" effect={<p>{j.does} Running it twice does no harm.</p>} run={async () => { await runStaffJob(j.path); return "The job ran."; }} />} />)}
      </StaffRows>
    </StaffPanel>
  );
}

"use client";
// Staff queues where a moderator judges what members made: business pages, favor loops, folklore, front desks,
// research requests, surveys, tickles, published Settle It records and skills. Lists never name who reported something.
import { useState } from "react";
import { staffQueues, type StaffDesk } from "@/lib/api/staffQueues";
import { timeAgo } from "@/components/ui";
import { SegmentedControl } from "@/components/kit";
import { Id, StaffAction, StaffPanel, StaffRow, StaffRows, useStaffList, words } from "../staffKit";

const Reported = ({ n }: { n: number }) => n > 0 ? <span className="tag tag-accent">{n} {n === 1 ? "report" : "reports"}</span> : null;

export function BusinessQueue({ admin }: { admin: boolean }) {
  const [show, setShow] = useState<"unverified" | "suspended" | "all">("unverified");
  const q = useStaffList(() => staffQueues.orgs(show), [show]);
  return (
    <>
      {admin && <PlanRequests />}
      <StaffPanel title="Organisations" state={q} isEmpty={(d) => d.length === 0} empty="No organisation here."
        note="Verify an organisation only after checking that the people behind the page speak for it."
        filter={<SegmentedControl label="Show" value={show} onChange={(x) => setShow(x as typeof show)}
          options={[{ value: "unverified", label: "Not verified" }, { value: "suspended", label: "Suspended" }, { value: "all", label: "All" }]} />}>
        {(d) => (
          <StaffRows label="Organisations">
            {d.map((o) => (
              <StaffRow key={o.slug} label={o.name} title={<strong>{o.name}</strong>} tags={<><span className="tag">{o.kind}</span>{o.verified && <span className="tag">verified</span>}{o.status === "suspended" && <span className="tag tag-accent">suspended</span>}</>}
                meta={<>{o.website || "no website"} · plan {words(o.plan)}{o.created_at && <> · {timeAgo(o.created_at)}</>}</>}
                actions={<>
                  {o.status === "suspended"
                    ? <StaffAction label="Lift suspension" name={`Lift suspension of ${o.name}`} title={`Lift the suspension of ${o.name}?`} confirm="Lift it" reason
                        effect={<p>The page shows again and its people can post briefs and send introductions.</p>} run={async (v) => { await staffQueues.setOrg(o.slug, { status: "active" }, v.reason!); return "The page is back."; }} onDone={q.reload} />
                    : <StaffAction label="Suspend" name={`Suspend ${o.name}`} title={`Suspend ${o.name}?`} confirm="Suspend" danger reason
                        effect={<p>The page and its open briefs stop showing, and its people cannot contact members. Nothing is deleted and it can be lifted.</p>} run={async (v) => { await staffQueues.setOrg(o.slug, { status: "suspended" }, v.reason!); return "Suspended."; }} onDone={q.reload} />}
                  <StaffAction label={o.verified ? "Remove verified" : "Verify"} name={`${o.verified ? "Remove verified from" : "Verify"} ${o.name}`} title={o.verified ? `Remove the verified mark of ${o.name}?` : `Verify ${o.name}?`}
                    confirm={o.verified ? "Remove mark" : "Verify"} primary={!o.verified} reason reasonLabel={o.verified ? undefined : "How you checked (kept in the staff log)"}
                    effect={<p>{o.verified ? "Members no longer see the verified mark on this page." : MARK_PLANS.includes(o.plan) ? "Members see a verified mark: Agora vouches that this organisation is who it says it is."
                      : `You record the check now. Members see the mark only on the Business and Partner plans; this one is on ${planName(o.plan)}.`}</p>}
                    run={async (v) => { await staffQueues.setOrg(o.slug, { verified: !o.verified }, v.reason!); return o.verified ? "The mark is gone." : "Verified."; }} onDone={q.reload} />
                </>}>
                {o.tagline && <p className="small staff-row-text">{o.tagline}</p>}
              </StaffRow>
            ))}
          </StaffRows>
        )}
      </StaffPanel>
    </>
  );
}

const PLANS = [{ value: "startup_free", label: "Startup listing" }, { value: "startup_plus", label: "Startup" }, { value: "business", label: "Business" }, { value: "partner", label: "Partner" }];
/** Plans that show the verified mark (services/agora/modules/business/plans.py, verified_badge). */
const MARK_PLANS = ["business", "partner"];
const planName = (p: string) => PLANS.find((x) => x.value === p)?.label ?? words(p);

function PlanRequests() {
  const q = useStaffList(staffQueues.planRequests);
  return (
    <StaffPanel title="Plan changes" role="admin" state={q} isEmpty={(d) => d.length === 0} empty="No organisation is waiting for a plan." note="Agora does not charge automatically: set the plan after the invoice is settled.">
      {(d) => (
        <StaffRows label="Plan changes">
          {d.map((r) => (
            <StaffRow key={r.id} label={r.name} title={<><strong>{r.name}</strong>: {planName(r.current_plan)} to {planName(r.plan)}</>} meta={<>{r.cycle === "annual" ? "yearly" : "monthly"} billing · asked by <Id>{r.requested_by}</Id>{r.created_at && <> · {timeAgo(r.created_at)}</>}</>}
              actions={<>
                <StaffAction label="Keep current" name={`Keep current plan of ${r.name}`} title="Turn down this plan change?" confirm="Keep current plan" reason reasonLabel="Reason (sent to them and kept in the staff log)"
                  effect={<p>{r.name} stays on {planName(r.current_plan)}. Whoever asked is told, with your reason.</p>} run={async (v) => { await staffQueues.rejectPlan(r.id, v.reason!); return "Turned down."; }} onDone={q.reload} />
                <StaffAction label="Set plan" name={`Set plan of ${r.name}`} title={`Set ${r.name} to ${planName(r.plan)}?`} confirm="Set plan" primary reason reasonLabel="How it was paid (kept in the staff log)"
                  fields={[{ name: "cycle", label: "Paid for", required: true, initial: r.cycle, options: [{ value: "monthly", label: "One month" }, { value: "annual", label: "One year" }] }]}
                  effect={(v) => <p>The limits of {planName(r.plan)} apply at once and run for {v.cycle === "annual" ? "a year" : "a month"}. This does not charge anyone.</p>} run={async (v) => { await staffQueues.setPlan(r.slug, r.plan, v.cycle!, v.reason!); return "The plan is set."; }} onDone={q.reload} />
              </>} />
          ))}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

export function FavorQueue() {
  const q = useStaffList(staffQueues.favors);
  return (
    <StaffPanel title="Favor listings to review" state={q} isEmpty={(d) => d.length === 0} note="Offers and needs the filter stopped before anyone saw them.">
      {(d) => (
        <StaffRows label="Favor listings to review">
          {d.map((i) => (
            <StaffRow key={i.id} label={i.title} title={<strong>{i.title}</strong>} tags={<span className="tag">{i.kind}</span>} meta={<>{words(i.category)} · {i.hours} h{i.region && ` · ${i.region}`} · by <Id>{i.user_id}</Id></>}
              actions={<>
                <StaffAction label="Decline" name={`Decline ${i.title}`} title="Decline this listing?" confirm="Decline" danger effect={<p>Nobody else will see it. The member is told it was declined.</p>}
                  run={async () => { await staffQueues.reviewFavor(i.id, false); return "Declined."; }} onDone={q.reload} />
                <StaffAction label="Approve" name={`Approve ${i.title}`} title="Approve this listing?" confirm="Approve" primary effect={<p>It can be matched with other members now. The member is told.</p>}
                  run={async () => { await staffQueues.reviewFavor(i.id, true); return "Approved."; }} onDone={q.reload} />
              </>}>
              <p className="small staff-row-text">{i.description}</p>
              {!!i.review_reasons?.length && <p className="small flush">Stopped for: {i.review_reasons.map(words).join(", ")}</p>}
            </StaffRow>
          ))}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

export function FolkloreQueue() {
  const [show, setShow] = useState<"hidden" | "taken_down">("hidden");
  const q = useStaffList(() => staffQueues.folklore(show), [show]);
  return (
    <StaffPanel title="Folklore entries" state={q} isEmpty={(d) => d.length === 0} empty={show === "hidden" ? "No entry was hidden by reports." : "No entry was taken down."}
      note="Entries hidden by reports. Writers and reporters are anonymous, to staff as well."
      filter={<SegmentedControl label="Show" value={show} onChange={(x) => setShow(x as typeof show)} options={[{ value: "hidden", label: "Hidden" }, { value: "taken_down", label: "Taken down" }]} />}>
      {(d) => (
        <StaffRows label="Folklore entries">
          {d.map((s) => (
            <StaffRow key={s.id} label={`Entry on ${s.scope_name}`} title={<strong>{s.scope_name}</strong>} tags={<Reported n={s.reports} />} meta={s.reasons.length ? <>reasons: {s.reasons.join(", ")}</> : undefined}
              actions={<>
                {s.status === "hidden" && <StaffAction label="Take down" name={`Take down the entry on ${s.scope_name}`} title="Take this entry down?" confirm="Take down" danger effect={<p>Nobody sees it any more. It stays on file and can be restored from &quot;Taken down&quot;.</p>}
                  run={async () => { await staffQueues.moderateFolklore(s.id, "takedown"); return "Taken down."; }} onDone={q.reload} />}
                <StaffAction label="Restore" name={`Restore the entry on ${s.scope_name}`} title="Restore this entry?" confirm="Restore" effect={<p>Its reports are cleared and it shows again if enough members still confirm it.</p>}
                  run={async () => { await staffQueues.moderateFolklore(s.id, "restore"); return "Restored."; }} onDone={q.reload} />
              </>}>
              <p className="small staff-row-text">{s.text}</p>
            </StaffRow>
          ))}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

export function DeskQueue() {
  const [show, setShow] = useState<"unverified" | "reported" | "taken_down">("unverified");
  const q = useStaffList(() => staffQueues.desks(show), [show]);
  const asked = useStaffList(staffQueues.deskQuestions);
  return (
    <>
      <StaffPanel title="Front desks" state={q} isEmpty={(d) => d.length === 0} empty="No desk here." note="A desk speaks for a paper. Verify it only when its owner is an author."
        filter={<SegmentedControl label="Show" value={show} onChange={(x) => setShow(x as typeof show)}
          options={[{ value: "unverified", label: "Not verified" }, { value: "reported", label: "Reported" }, { value: "taken_down", label: "Taken down" }]} />}>
        {(d) => <StaffRows label="Front desks">{d.map((x) => <Desk key={x.id} x={x} onDone={q.reload} />)}</StaffRows>}
      </StaffPanel>
      <StaffPanel title="Reported desk questions" state={asked} isEmpty={(d) => d.length === 0} empty="No public question was reported.">
        {(d) => (
          <StaffRows label="Reported desk questions">
            {d.map((x) => (
              <StaffRow key={x.id} label={`Question on ${x.desk_title}`} title={x.text} tags={<Reported n={x.report_count} />} meta={<>on {x.desk_title}</>}
                actions={<StaffAction label="Hide" name={`Hide the question on ${x.desk_title}`} title="Hide this question?" confirm="Hide" danger effect={<p>The question and its answer leave the desk&apos;s public page. This cannot be undone here.</p>}
                  run={async () => { await staffQueues.hideDeskQuestion(x.desk_id, x.id); return "Hidden."; }} onDone={asked.reload} />}>
                {x.answer && <p className="small staff-row-text">{x.answer}</p>}
              </StaffRow>
            ))}
          </StaffRows>
        )}
      </StaffPanel>
    </>
  );
}

function Desk({ x, onDone }: { x: StaffDesk; onDone: () => void }) {
  return (
    <StaffRow label={x.title} title={<strong>{x.title}</strong>} tags={<Reported n={x.report_count} />} meta={<>{x.doi ?? x.arxiv_id ?? "no paper id"} · owner <Id>{x.owner_id}</Id>{x.takedown_reason && <> · taken down: {x.takedown_reason}</>}</>}
      actions={x.status === "taken_down"
        ? <StaffAction label="Restore" name={`Restore ${x.title}`} title="Restore this desk?" confirm="Restore" effect={<p>{x.verified ? "The desk opens again at once." : "The desk goes back to waiting for a check."}</p>} run={async () => { await staffQueues.restoreDesk(x.id); return "Restored."; }} onDone={onDone} />
        : <>
            <StaffAction label="Take down" name={`Take down ${x.title}`} title="Take this desk down?" confirm="Take down" danger reason effect={<p>The desk&apos;s public page closes and nobody can ask it anything. Its notes and questions are kept.</p>}
              run={async (v) => { await staffQueues.takeDownDesk(x.id, v.reason!); return "Taken down."; }} onDone={onDone} />
            {!x.verified && <StaffAction label="Verify" name={`Verify ${x.title}`} title="Verify this desk?" confirm="Verify" primary effect={<p>The desk opens and shows that member <Id>{x.owner_id}</Id> is a checked author of this paper.</p>}
              run={async () => { await staffQueues.verifyDesk(x.id); return "Verified."; }} onDone={onDone} />}
          </>} />
  );
}

export function ProamQueue() {
  const q = useStaffList(staffQueues.proam);
  return (
    <StaffPanel title="Research requests to review" state={q} isEmpty={(d) => d.length === 0} note="Requests to amateurs that the safety filter stopped. Look for risk to people, animals or the law.">
      {(d) => (
        <StaffRows label="Research requests to review">
          {d.map((r) => (
            <StaffRow key={r.id} label={r.title} title={<strong>{r.title}</strong>} tags={<span className="tag">{words(r.kind)}</span>} meta={<>by <Id>{r.requester_id}</Id>{r.region && ` · ${r.region}`}{!!r.required_equipment?.length && ` · needs ${r.required_equipment.map(words).join(", ")}`}</>}
              actions={<>
                <StaffAction label="Turn down" name={`Turn down ${r.title}`} title="Turn this request down?" confirm="Turn down" danger reason reasonLabel="Reason (the member sees this)" effect={<p>It never opens to volunteers. The member is told, with your reason.</p>}
                  run={async (v) => { await staffQueues.reviewProam(r.id, false, v.reason!); return "Turned down."; }} onDone={q.reload} />
                <StaffAction label="Approve" name={`Approve ${r.title}`} title="Approve this request?" confirm="Approve" primary reason reasonLabel="What you checked (the member sees this)" effect={<p>It opens to volunteers now. The member is told.</p>}
                  run={async (v) => { await staffQueues.reviewProam(r.id, true, v.reason!); return "Approved."; }} onDone={q.reload} />
              </>}>
              <p className="small staff-row-text">{r.specs}</p>
              {r.safety_notes && <p className="small flush">Safety: {r.safety_notes}</p>}
              {r.data_format && <p className="small flush">Asks to get back: {Object.entries(r.data_format.fields).map(([name, f]) => [name, f.unit, f.values?.join("/")].filter(Boolean).join(" ")).join(", ")}{!!r.required_skills?.length && ` · skills: ${r.required_skills.join(", ")}`}</p>}
              {!!r.review_reasons?.length && <p className="small flush">Stopped for: {r.review_reasons.map(words).join(", ")}</p>}
            </StaffRow>
          ))}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

export function SurveyQueue() {
  const q = useStaffList(staffQueues.reportedSurveys);
  return (
    <StaffPanel title="Reported surveys" state={q} isEmpty={(d) => d.length === 0} empty="No survey was reported." note="A survey pauses by itself after several reports. Sponsored surveys are approved under Surveys & polls, Ad review.">
      {(d) => (
        <StaffRows label="Reported surveys">
          {d.map((s) => (
            <StaffRow key={s.id} label={s.title} title={<strong>{s.title}</strong>} tags={<><Reported n={s.reports} /><span className="tag">{s.status}</span>{s.payment_hold && <span className="tag tag-accent">{s.payment_hold === "open" ? "payment contested" : "payment taken back"}</span>}</>} meta={<>{s.questions.length} {s.questions.length === 1 ? "question" : "questions"}{s.sponsored && " · sponsored"}</>}
              actions={<>
                <StaffAction label="Remove" name={`Remove ${s.title}`} title="Remove this survey?" confirm="Remove" danger reason effect={<p>Nobody can open or answer it any more. This cannot be undone here.</p>}
                  run={async (v) => { await staffQueues.moderateSurvey(s.id, "remove", v.reason!); return "Removed."; }} onDone={q.reload} />
                {s.status === "paused" && s.payment_hold !== "open" && <StaffAction label="Reopen" name={`Reopen ${s.title}`} title="Reopen this survey?" confirm="Reopen" reason effect={<p>Members can answer it again.</p>}
                  run={async (v) => { await staffQueues.moderateSurvey(s.id, "restore", v.reason!); return "Open again."; }} onDone={q.reload} />}
              </>}>
              {s.description && <p className="small staff-row-text">{s.description}</p>}
            </StaffRow>
          ))}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

const TICKLE_PART = { tickle: "Whole tickle", proposal: "Proposal", canon: "Canon entry", evidence: "Link" } as const;
const TICKLE_GONE = {
  tickle: "The tickle and everything in it is deleted for the whole group. This cannot be undone.",
  proposal: "The proposal and its votes close and its words are erased. This cannot be undone.",
  canon: "The entry shows as removed and its words, with every earlier version, are erased. This cannot be undone.",
  evidence: "The link and what members said about it are deleted. This cannot be undone.",
} as const;

export function TickleQueue() {
  const q = useStaffList(staffQueues.reportedTickles);
  return (
    <StaffPanel title="Reported in tickles" state={q} isEmpty={(d) => d.length === 0} empty="Nothing in a tickle was reported." note="Fiction can be dark without breaking a rule. You see only the reported words, not the rest of a private tickle.">
      {(d) => (
        <StaffRows label="Reported in tickles">
          {d.map((x) => {
            const part = TICKLE_PART[x.target];
            const short = x.text.length > 40 ? `${x.text.slice(0, 40)}…` : x.text;
            return (
              <StaffRow key={`${x.target}${x.target_id}`} label={`${part}: ${short}`} title={<strong>{part}</strong>} tags={<><Reported n={x.reports} />{x.visibility === "private" && <span className="tag">group only</span>}</>}
                meta={<>latest reason: {words(x.reason)} · written by <Id>{x.author_id}</Id> · {timeAgo(x.created_at)}</>}
                actions={<>
                  <StaffAction label="Keep" name={`Keep: ${short}`} title="Keep this as it is?" confirm="Keep it" reason effect={<p>It leaves this list. A new report brings it back.</p>}
                    run={async (v) => { await staffQueues.moderateTickle(x.target, x.target_id, "keep", v.reason!); return "Kept."; }} onDone={q.reload} />
                  <StaffAction label="Remove" name={`Remove: ${short}`} title={`Remove this ${part.toLowerCase()}?`} confirm="Remove" danger reason effect={<p>{TICKLE_GONE[x.target]} Its author is told.</p>}
                    run={async (v) => { await staffQueues.moderateTickle(x.target, x.target_id, "remove", v.reason!); return "Removed."; }} onDone={q.reload} />
                </>}>
                <p className="small staff-row-text">{x.text}</p>
              </StaffRow>
            );
          })}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

export function RecordQueue() {
  const q = useStaffList(staffQueues.reportedRecords);
  return (
    <StaffPanel title="Reported records" state={q} isEmpty={(d) => d.length === 0} empty="No published record was reported." note="Published Settle It records only. Look for names, private details or abuse, not for who was right.">
      {(d) => (
        <StaffRows label="Reported records">
          {d.map((x) => (
            <StaffRow key={x.id} label={x.topic} title={<strong>{x.topic}</strong>} tags={<Reported n={x.reports} />}
              actions={<>
                <StaffAction label="Keep" name={`Keep ${x.topic}`} title="Keep this record public?" confirm="Keep it" reason effect={<p>It leaves this list. A new report brings it back.</p>}
                  run={async (v) => { await staffQueues.moderateRecord(x.id, "keep", v.reason!); return "Kept."; }} onDone={q.reload} />
                <StaffAction label="Take down" name={`Take down ${x.topic}`} title="Take this record down?" confirm="Take down" danger reason effect={<p>Other members can no longer read it and it cannot be published again. The two people keep their own copy and are told.</p>}
                  run={async (v) => { await staffQueues.moderateRecord(x.id, "take_down", v.reason!); return "Taken down."; }} onDone={q.reload} />
              </>}>
              <ul className="small staff-row-text">{x.words.map((w, i) => <li key={i}>{w}</li>)}</ul>
            </StaffRow>
          ))}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

export function SkillQueue() {
  const q = useStaffList(staffQueues.skills);
  return (
    <StaffPanel title="Published AI skills" role="admin" state={q} isEmpty={(d) => d.length === 0} empty="No skill is published." note="Revoke a skill that turned out to be unsafe.">
      {(d) => (
        <StaffRows label="Published AI skills">
          {d.map((s) => (
            <StaffRow key={s.version_id} label={`${s.name} ${s.version}`} title={<><strong>{s.name}</strong> {s.version}</>} meta={<>{s.installs} active {s.installs === 1 ? "install" : "installs"}</>}
              actions={<StaffAction label="Revoke" name={`Revoke ${s.name} ${s.version}`} title={`Revoke ${s.name} ${s.version}?`} confirm="Revoke for good" danger reason reasonLabel="Reason (public, on the revocation list)"
                effect={<p>It is switched off for {s.installs} {s.installs === 1 ? "install" : "installs"} at once and nobody can install this version again. This cannot be undone; the author can publish a new version.</p>}
                run={async (v) => { await staffQueues.revokeSkill(s.version_id, v.reason!); return "Revoked everywhere."; }} onDone={q.reload} />}>
              <p className="small staff-row-text">{s.description}</p>
            </StaffRow>
          ))}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

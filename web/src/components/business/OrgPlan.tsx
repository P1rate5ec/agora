"use client";
import { useState } from "react";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { SegmentedControl } from "@/components/kit";
import { business, priceLabel, type OrgKind, type Role } from "@/lib/api/business";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { PlanCards } from "./Plans";
import { ActionNote, useAction } from "./useAction";

export function OrgPlan({ slug, kind, role, version }: { slug: string; kind: OrgKind; role: Role; version: number }) {
  const usage = useApi(() => business.usage(slug), [slug, version]);
  const plans = useApi(() => business.plans());
  const [cycle, setCycle] = useState<"monthly" | "annual">("monthly");
  const act = useAction();
  return (
    <div className="stack">
      <Async state={usage}>
        {(u) => (
          <>
            <dl className="kv">
              <div><dt>Plan</dt><dd>{u.label}{u.renews_at ? ` · ${u.cycle === "annual" ? "yearly" : "monthly"}, until ${formatDay(u.renews_at)}` : ""}</dd></div>
              <div><dt>Open briefs</dt><dd>{u.open_briefs} of {u.open_briefs_quota}</dd></div>
              <div><dt>Intro requests this month</dt><dd>{u.intros_used} of {u.intros_quota}</dd></div>
              <div><dt>Seats</dt><dd>{u.seats_quota}</dd></div>
            </dl>
            {u.pending_request && (
              <div className="row">
                <span className="small" role="status">You asked for {plans.data?.plans.find((p) => p.id === u.pending_request!.plan)?.label ?? "a new plan"} ({u.pending_request.cycle === "annual" ? "yearly" : "monthly"}). Agora will reply.</span>
                {role !== "member" && (
                  <ConfirmButton label="Cancel request" yesLabel="Cancel it" question="Cancel the plan request?"
                    onConfirm={async () => { await act.run(async () => { await business.cancelPlanRequest(slug); usage.reload(); }); }} />
                )}
              </div>
            )}
            {role !== "member" && (
              <Async state={plans}>
                {(info) => {
                  const mine = info.plans.filter((p) => p.kinds.includes(kind));
                  return (
                    <details>
                    <summary>Compare and change plan</summary>
                    <div className="stack" style={{ marginTop: "var(--space-3)" }}>
                      <PlanCards info={{ ...info, plans: mine }} />
                      <SegmentedControl label="Billing" value={cycle} onChange={(v) => setCycle(v as "monthly" | "annual")}
                        options={[{ value: "monthly", label: "Monthly" }, { value: "annual", label: "Yearly (2 months free)" }]} />
                      <div className="row">
                        {mine.filter((p) => p.id !== u.plan).map((p) => {
                          const price = priceLabel(p, cycle === "annual" ? p.annual_price_minor : null);
                          return (
                            <ConfirmButton key={p.id} label={`Request ${p.label}`} danger={false} yesLabel="Send request"
                              question={`Ask for ${p.label} (${price})? Nothing is charged now; Agora sends an invoice first.`}
                              onConfirm={async () => { await act.run(async () => { await business.requestPlan(slug, p.id, cycle); usage.reload(); }, "Staff confirm plan changes after billing is set up."); }} />
                          );
                        })}
                      </div>
                    </div>
                    </details>
                  );
                }}
              </Async>
            )}
          </>
        )}
      </Async>
      <ActionNote error={act.error} note={act.note} />
    </div>
  );
}

/** Example deals of the escrow mock: one for every side and state, seen as u_ada. */
import type { Deal, DealPerson, Milestone } from "../escrowTypes";

export type MockDeal = Deal & { log: { action: string; by: string; user?: string; at: string; to?: string; data?: Record<string, unknown> }[]; hidden?: boolean };
export const NAMES: Record<string, DealPerson> = {
  u_ada: { name: "Ada Okafor" }, u_grace: { name: "Grace Lindqvist" }, u_lin: { name: "Lin Haoran" }, u_sofia: { name: "Sofía Ramírez" }, u_kwame: { name: "Kwame Mensah" },
  u_noor: { name: "Noor Haddad" }, u_tomas: { name: "Tomás Vidal" }, u_ines: { name: "Inês Rocha" }, g_bayes: { name: "Bayesian Methods Reading Group", is_group: true },
};
export const at = (hours: number) => new Date(Date.now() + hours * 3_600_000).toISOString();
const KEY = (n: number) => `02${String(n).repeat(64)}`;
const FILE = "9f2c1c0e7a5b4d3f8e6a7b9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b7c8d9e";

const step = (id: string, position: number, amount_minor: number, description: string, more: Partial<Milestone> = {}): Milestone =>
  ({ id, position, amount_minor, description, condition: "both_sign_off", params: {}, deadline: null, state: "pending", evidence: null, payout: {}, ...more });
const paid = (gross: number, separate = true) => {
  const fee = Math.floor((gross * 300 + 5000) / 10000);
  return { outcome: "release", status: "paid", gross, fee, seller_net: separate ? gross : gross - fee, buyer_refund: 0 };
};
function deal(id: string, more: Partial<MockDeal> & { milestones: Milestone[] }): MockDeal {
  const total = more.milestones.reduce((s, m) => s + m.amount_minor, 0);
  return {
    id, state: "proposed", title: "Deal", description: "", purpose: "analysis", rail: "card", currency: "USD", total_minor: total, fee_bps: 300, buyer_id: "u_ada", seller_id: "u_grace",
    created_by: "u_ada", buyer_signed: true, seller_signed: true, dispute_id: null, arbiter: { user_id: "u_lin", status: "accepted" }, payout_ready: true,
    card: { deliverable: more.milestones[0]!.description, check: { kind: "buyer_accepts" }, licence: { terms: "CC-BY-4.0" }, review_window_hours: 72, grace_hours: 24, delivery_deadline: null, expertise: [] },
    updated_at: at(-2), log: [{ action: "created", by: "buyer", user: "u_ada", at: at(-90), to: "draft" }], ...more,
  };
}

export function seedDeals(): MockDeal[] {
  const paidLog = (who = "u_ada") => [{ action: "created", by: "buyer", user: who, at: at(-90), to: "draft" }, { action: "proposed", by: "buyer", user: who, at: at(-89) }, { action: "accepted", by: "system", at: at(-80) }, { action: "funded", by: "system", at: at(-78) }];
  return [
    deal("deal_1", {
      title: "Re-analyse the soil core dataset", description: "Mixed-effects re-analysis with code.", buyer_signed: false,
      card: { deliverable: "R notebook + report reproducing Table 2", check: { kind: "buyer_accepts" }, licence: { terms: "CC-BY-4.0 for the code", ipregistry_record_ids: [] }, review_window_hours: 72, grace_hours: 24, delivery_deadline: at(24 * 20), expertise: ["R", "lme4"] },
      milestones: [step("ms_1", 0, 40000, "Data cleaning"), step("ms_2", 1, 80000, "Final analysis")],
    }),
    deal("deal_review", {
      title: "Label 2,000 pond photos", state: "in_progress", log: [...paidLog(), { action: "delivered", by: "seller", at: at(-3), data: { milestone_id: "rv_2" } }],
      card: { deliverable: "A CSV with one label per photo", licence: { terms: "Only for the buyer's own research" }, review_window_hours: 72, grace_hours: 24, expertise: [] },
      milestones: [step("rv_1", 0, 15000, "First 500 photos", { state: "released", payout: paid(15000), evidence: { note: "First batch, in our chat.", delivered_at: at(-50), sha256: [FILE] } }),
        step("rv_2", 1, 45000, "Remaining photos", { state: "delivered", auto_release_at: at(69), check: { automatic: false, passed: true, why: "" }, evidence: { note: "Done. 14 photos were too dark to label; they are marked.", delivered_at: at(-3), sha256: [FILE.replace("9f", "1a")] } })],
    }),
    deal("deal_changed", {
      title: "Statistics review for a grant", state: "proposed", buyer_id: "u_sofia", seller_id: "u_ada", created_by: "u_sofia", buyer_signed: true, seller_signed: false, arbiter: null, payout_ready: false,
      last_change: { by_role: "buyer", at: at(-5), changes: [{ field: "total_minor", before: 25000, after: 30000 }, { field: "card.delivery_deadline", before: at(240), after: at(168) }, { field: "milestones.0.description", before: "Written review", after: "Written review and a 30 minute call" }] },
      card: { deliverable: "Two pages on the analysis plan", licence: { terms: "" }, review_window_hours: 48, grace_hours: 0, delivery_deadline: at(168), expertise: [] },
      milestones: [step("ch_1", 0, 30000, "Written review and a 30 minute call")],
    }),
    deal("deal_work", {
      title: "Clean two years of buoy data", state: "in_progress", buyer_id: "u_kwame", seller_id: "u_ada", created_by: "u_kwame", arbiter: null, log: paidLog("u_kwame"),
      card: { deliverable: "Clean daily series and the script", licence: { terms: "MIT for the script" }, review_window_hours: 72, grace_hours: 24, delivery_deadline: at(120), expertise: [] },
      milestones: [step("wk_1", 0, 20000, "Clean series", { auto_refund_at: at(144), evidence: { rounds: 1, changes: [{ note: "March 2024 is missing in the file.", at: at(-6) }], changes_due: at(66) } }), step("wk_2", 1, 10000, "The script", { auto_refund_at: at(144) })],
    }),
    deal("deal_failed", {
      title: "Translate a field protocol", state: "in_progress", buyer_id: "u_lin", seller_id: "u_ada", created_by: "u_lin", arbiter: null, currency: "EUR", log: paidLog("u_lin"),
      milestones: [step("fl_1", 0, 9000, "Translation", { state: "payout_failed", payout: { ...paid(9000), status: "failed" }, evidence: { note: "Final version sent.", delivered_at: at(-30) } })],
    }),
    deal("deal_split", {
      title: "Build a sampling map", state: "disputed", arbiter: null, dispute_id: "dsp_split",
      log: [...paidLog(), { action: "disputed", by: "buyer", user: "u_ada", at: at(-20) }],
      dispute: { id: "dsp_split", via: "local", open: true, opened_by_role: "buyer", opened_at: at(-20), decide_by: null, decider: "staff", mediator_named: false, can_withdraw: true, resolution: null,
        notes: [{ role: "buyer", text: "The map leaves out the northern sites that the terms name.", file_hashes: [], yours: true, at: at(-20) }, { role: "seller", text: "The coordinates of those sites were never sent.", file_hashes: [FILE], yours: false, at: at(-18) }] },
      settlement: { id: "off_1", by_role: "seller", buyer_bps: 4000, open_minor: 50000, note: "I keep the part that is done.", at: at(-4) },
      milestones: [step("sp_1", 0, 50000, "Interactive map", { state: "delivered", check: { automatic: false, passed: true, why: "" }, evidence: { note: "Map and tiles.", delivered_at: at(-26) } })],
    }),
    deal("deal_judge", {
      title: "Digitise old herbarium labels", state: "disputed", buyer_id: "u_sofia", seller_id: "u_kwame", created_by: "u_sofia", arbiter: { user_id: "u_ada", status: "accepted" }, dispute_id: "dsp_judge", log: paidLog("u_sofia"),
      card: { deliverable: "A table of 300 labels with date and place", licence: { terms: "CC0" }, review_window_hours: 72, grace_hours: 24, expertise: ["Botany"] },
      dispute: { id: "dsp_judge", via: "arbiter", open: true, opened_by_role: "buyer", opened_at: at(-30), decide_by: at(24 * 12), decider: "arbiter", can_withdraw: false, resolution: null,
        notes: [{ role: "buyer", text: "Only 210 of the 300 labels are in the table.", file_hashes: [FILE], yours: false, at: at(-30) }, { role: "seller", text: "90 labels cannot be read. I sent photos of them.", file_hashes: [], yours: false, at: at(-28) }] },
      milestones: [step("jd_1", 0, 36000, "Table of labels", { state: "delivered", check: { automatic: false, passed: true, why: "" }, evidence: { note: "Table, 210 rows, and photos.", delivered_at: at(-40), sha256: [FILE] } })],
    }),
    deal("deal_group", {
      title: "Peer check of our shared model", state: "accepted", buyer_group_id: "g_bayes", seller_id: "u_kwame", arbiter: null, funding_vote: null,
      milestones: [step("gr_1", 0, 60000, "Written check with code comments")],
    }),
    deal("deal_btc", {
      title: "Simulate a spreading process", state: "accepted", rail: "crypto", currency: "BTC", network: "regtest", seller_id: "u_kwame", keys_fixed: false, payout_ready: undefined,
      address: "bcrt1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3qzf4jry", descriptor: `wsh(sortedmulti(2,${KEY(1)},${KEY(2)},${KEY(3)}))`,
      pubkeys: { buyer: KEY(1), seller: KEY(2), arbiter: KEY(3) }, payout_address_set: { buyer: true, seller: true }, your_payout_address: "bcrt1qw508d6qejxtdg4y5r3zarvary0c5xw7kygt080",
      milestones: [step("bt_1", 0, 250000, "Simulation and write-up")],
    }),
    deal("deal_cosign", {
      title: "Benchmark three solvers", state: "in_progress", rail: "crypto", currency: "BTC", network: "regtest", buyer_id: "u_lin", seller_id: "u_ada", created_by: "u_lin", arbiter: { user_id: "u_kwame", status: "accepted" }, keys_fixed: true, log: paidLog("u_lin"),
      address: "bcrt1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3qzf4jry", pubkeys: { buyer: KEY(4), seller: KEY(5), arbiter: KEY(6) }, payout_address_set: { buyer: true, seller: true }, your_payout_address: "bcrt1qw508d6qejxtdg4y5r3zarvary0c5xw7kygt080",
      spends: [{ psbt_id: "sp_mock1", outcome: "release", status: "pending", milestone_ids: ["co_1"], needs: ["buyer", "seller"], signed: ["buyer"], any_second_key: false, summary: { outputs: { seller: 484600, agora_fee: 15000 }, miner_fee: 400 } }],
      milestones: [step("co_1", 0, 500000, "Benchmark report", { state: "releasing", payout: { psbt_id: "sp_mock1", outcome: "release", gross: 500000, fee: 15000, seller_net: 485000, buyer_refund: 0 }, evidence: { note: "Report and raw timings.", delivered_at: at(-12) } })],
    }),
    deal("deal_asked", {
      title: "Port a model to a new framework", rail: "crypto", currency: "BTC", network: "regtest", buyer_id: "u_sofia", seller_id: "u_kwame", created_by: "u_sofia", arbiter: { user_id: "u_ada", status: "nominated" }, buyer_signed: false, seller_signed: false,
      pubkeys: { buyer: null, seller: null, arbiter: null }, milestones: [step("as_1", 0, 800000, "Ported model with the same test results")],
    }),
    deal("deal_done", {
      title: "Proofread a methods section", state: "closed", outcome: "released", arbiter: null, log: [...paidLog(), { action: "delivered", by: "seller", at: at(-60), data: { milestone_id: "dn_1" } }, { action: "release_approved", by: "buyer", user: "u_ada", at: at(-58), data: { milestone_id: "dn_1" } }, { action: "milestone_released", by: "system", at: at(-57), data: { milestone_id: "dn_1" } }, { action: "released", by: "system", at: at(-57) }, { action: "closed", by: "system", at: at(-57) }],
      milestones: [step("dn_1", 0, 7500, "Comments in the margin", { state: "released", payout: paid(7500), evidence: { note: "All comments are in.", delivered_at: at(-60) } })],
    }),
  ];
}

import { expect, it } from "vitest";
import { tableLink as evidenceLink } from "../notifTable";

it("opens the thing a notification is about", () => {
  expect(evidenceLink("seal.approval_requested", { seal_id: "s 1" })).toBe("/seals/s%201");
  expect(evidenceLink("seal.withdrawn", {})).toBe("/seals");
  expect(evidenceLink("ledger.agreement_proposed", { agreement_id: "a", group_id: "g" })).toBe("/ledger/agreements/a");
  expect(evidenceLink("ledger.contribution_disputed", { contribution_id: "c", group_id: "g" })).toBe("/ledger?group=g");
  expect(evidenceLink("ipregistry.contributor_added", { record_id: "r" })).toBe("/ip-registry/records/r");
  expect(evidenceLink("ipregistry.change_proposed", { title_id: "t" })).toBe("/ip-registry/titles/t");
  expect(evidenceLink("ipregistry.title_removed", { title_id: "t" })).toBe("/ip-registry");
  expect(evidenceLink("cleantitle.report_attached", { deal_id: "d", report_id: "r" })).toBe("/clean-title/r");
  expect(evidenceLink("escrow_funded", { deal_id: "d" })).toBe("/escrow/d");
});

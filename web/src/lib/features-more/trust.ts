// Trust features between groups and around deals: Blind Validation, If We Vanish, Look Then Pay, Clean Title, Human
// Hand, Rulebooks, Neutral Ground, Forgetful Referee, Traveling Analysis, IP registry, Seals, Settle It, references.
import type { Extension } from "./index";
import { act, area, date, idInPath, num, person, req, tags, text, view } from "./dsl";
import type { Field, Section } from "../features";

const B = "/blindvalidation/studies/{pid}";
const sealed = (label: string): Field => ({ name: "payload_b64", label, type: "file-b64", required: true,
  hint: "Encrypt the file for the other party before choosing it. It is stored sealed and only opened as the study's rules allow." });

export const TRUST: Record<string, Extension> = {
  "blind-validation": {
    patch: { "Commission a validation": { showCreate: true, hint: "Keep the study id from the answer: both sides open the study with it." } },
    sections: [{
      title: "Open a study", lookup: { label: "Study id", hint: "The commissioning team shares the study id with the lab." },
      detail: [
        view("Study", B),
        act("Invite a lab", "Invite lab", `${B}/lab`, [req(person("lab_id", "Lab contact"))]),
        act("Lab: accept the invitation", "Accept", `${B}/lab/accept`),
        act("Team: seal the prediction", "Seal prediction", `${B}/prediction`, [sealed("Prediction file")], { hint: "Sealed before the lab starts, so nobody can adjust it afterwards." }),
        { ...view("Protocol", `${B}/protocol`), create: { label: "Lab: propose protocol", path: `${B}/protocol`, fields: [sealed("Protocol file")] } },
        act("Team: agree to the protocol", "Agree", `${B}/protocol/agree`),
        act("Fund the study", "Fund through escrow", `${B}/fund`, [], { show: true, hint: "No money moves until payments are switched on for this server." }),
        act("Lab: submit the result", "Submit result", `${B}/result`, [sealed("Result file"), req(text("protocol_sha256", "SHA-256 of the agreed protocol", { example: "a".repeat(64) }))]),
        view("Opened prediction and result", `${B}/opened`, "Available once both are in."),
        act("Publish the outcome", "Publish", `${B}/publish`, [], { show: true, hint: "Published whatever the result is: that is the point of a blind validation." }),
      ],
    }, {
      title: "Read a published validation", lookup: { label: "Study id" },
      detail: [view("Published record", "/blindvalidation/public/{pid}")],
    }],
  },
};

const D = "/escrow/deals/{pid}";
/** The rest of a deal's page (web/src/app/(app)/escrow/[dealId]): the steps the Deal Card itself does not carry. */
export const ESCROW_DEAL: Section[] = [
  act("Edit the Deal Card", "Save changes", `${D}/card`, [
    area("deliverable", "Deliverable"), num("review_window_hours", "Review window (hours)", { initial: "72" }), num("grace_hours", "Grace period (hours)", { initial: "24" }),
    date("delivery_deadline", "Delivery deadline", { example: "2027-01-31T00:00:00Z" }), tags("expertise", "Expertise an arbiter needs"),
  ], { method: "PATCH", hint: "Only while the deal is a draft. Changing the card clears both signatures." }),
  act("Name an arbiter", "Name arbiter", `${D}/arbiter`, [req(person("arbiter_id", "Arbiter"))], { hint: "Someone both sides accept, with no stake in the deal. They must accept before the deal starts." }),
  act("Draw arbiter candidates", "Draw candidates", `${D}/arbiter/draw`, [], { show: true, hint: "If you cannot agree on a name: a short list is drawn and each side strikes candidates in turn." }),
  act("Strike a candidate", "Strike", `${D}/arbiter/strike`, [req(text("candidate_id", "Candidate id", { hint: "From the drawn list." }))], { show: true }),
  act("Group purchase: ask the group to vote", "Open funding vote", `${D}/funding-vote`, [], { show: true, hint: "When a group is the buyer, its members vote before the group's wallet funds the deal." }),
  act("Retry a failed payout", "Retry payout", `${D}/milestones/{milestone_id}/retry-payout`, [idInPath("milestone_id", "Milestone id")], { show: true }),
  view("History", `${D}/audit`, "Every state change and who made it."),
  view("Evidence pack", `${D}/evidence-pack`, "The signed terms, deliveries and decisions, for a dispute or your own records."),
];

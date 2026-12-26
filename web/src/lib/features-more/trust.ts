// Trust features that still use the shared screens: Human Hand, references. The others have their own.
import type { Extension } from "./index";
import { act, area, button, check, choice, date, idInPath, json, list, myGroup, num, person, req, tags, text, view } from "./dsl";
import type { Section } from "../features";

export const TRUST: Record<string, Extension> = {
};

const H = "/humanhand/records/{pid}";

Object.assign(TRUST, {
  "human-hand": {
    patch: {
      "My records": {
        hint: "Open a record to log who did what by hand, where AI was used, and to seal and export it.",
        detail: [
          view("Record", H),
          act("Log a human contribution", "Add entry", `${H}/entries`, [
            req(text("category", "Category", { hint: "A category key from the list above.", example: "conception" })),
            req(text("happened_at", "When", { example: "2026-11-02" })), area("summary", "What was done"), person("user_id", "Who (leave empty for yourself)"),
          ], { show: true }),
          act("Confirm an entry about me", "Confirm entry", "/humanhand/entries/{entry_id}/confirm", [idInPath("entry_id", "Entry id")]),
          act("Log an AI use", "Add AI use", `${H}/ai-uses`, [req(text("agent_or_model", "Agent or model")), tags("tasks", "Tasks it did")]),
          act("Import AI uses from the agent audit log", "Import", `${H}/ai-uses/import`, [], { show: true }),
          act("Seal the record", "Seal", `${H}/seal`, [], { show: true, hint: "A sealed record can no longer be edited; its timestamp proves when it existed." }),
          view("Export: inventorship summary", `${H}/export/inventorship`),
          view("Export: journal AI-use statement", `${H}/export/journal`),
        ],
      },
    },
  },
  references: {
    patch: {
      Labs: {
        create: { label: "Add a lab", path: "/labrefs/labs", fields: [req(text("name", "Lab name")), req(text("pi_orcid", "Lab head's ORCID iD", { example: "0000-0002-1825-0097" })), text("institution_domain", "Institution's web domain")] },
        actions: [button("Ask about this lab", "/labrefs/inquiries", { body: { lab_id: "{id}" } })],
        detail: [
          view("Who can answer", "/labrefs/labs/{pid}/availability"),
          act("I worked here", "Claim affiliation", "/labrefs/labs/{pid}/affiliations", [choice("evidence", "How this can be checked", ["coauthorship", "email_domain", "orcid_employment"], { required: true }), choice("status", "Status", ["former", "current"])], { show: true }),
        ],
      },
      "My inquiries": {
        actions: [button("Close", "/labrefs/inquiries/{id}/close", { showIf: { key: "status", values: ["open"] } })],
        detail: [view("Inquiry", "/labrefs/inquiries/{pid}")],
      },
      Inbox: {
        actions: [
          button("Accept", "/labrefs/invites/{id}/respond", { body: { accept: true }, showIf: { key: "status", values: ["pending"] } }),
          button("Decline", "/labrefs/invites/{id}/respond", { body: { accept: false }, showIf: { key: "status", values: ["pending"] } }),
        ],
      },
    },
    sections: [
      list("My affiliations", "/labrefs/affiliations/me", { titleKeys: ["lab_name", "lab_id"], metaKeys: ["status", "verified", "open_to_questions"], actions: [
        button("Open to questions", "/labrefs/affiliations/{id}", { method: "PATCH", body: { open_to_questions: true } }),
        button("Not open to questions", "/labrefs/affiliations/{id}", { method: "PATCH", body: { open_to_questions: false } }),
      ] }),
      { title: "Open a conversation", lookup: { label: "Conversation id", hint: "From your inquiry or your inbox." }, detail: [
        view("Conversation", "/labrefs/threads/{pid}"),
        act("Write", "Send message", "/labrefs/threads/{pid}/messages", [req(area("body", "Message"))]),
        act("Answer the standard questions", "Save answers", "/labrefs/threads/{pid}/answers", [
          req(num("mentoring", "Mentoring (1 to 5)", { initial: "3" })), req(num("authorship_fairness", "Fair authorship (1 to 5)", { initial: "3" })),
          req(num("funding_stability", "Funding stability (1 to 5)", { initial: "3" })), req(num("hours", "Typical hours per week", { initial: "45" })),
          choice("would_join_again", "Would you join again?", ["yes", "no", "unsure"], { required: true }),
        ]),
        act("Report this conversation", "Report", "/labrefs/threads/{pid}/report", [text("reason", "Reason", { initial: "abuse" }), check("close", "Also close the conversation", { initial: "off" })]),
      ] },
    ],
  },
} satisfies Record<string, Extension>);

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

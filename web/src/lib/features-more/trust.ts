// Trust features between groups and around deals: Blind Validation, If We Vanish, Look Then Pay, Clean Title, Human
// Hand, Rulebooks, Neutral Ground, Forgetful Referee, Traveling Analysis, IP registry, Seals, Settle It, references.
import type { Extension } from "./index";
import { act, area, button, check, choice, date, idInPath, json, list, myGroup, num, person, req, tags, text, view } from "./dsl";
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

const V = "/ifwevanish/deposits/{pid}";
const L = "/lookthenpay";
const H = "/humanhand/records/{pid}";
const N = "/neutralground/sessions/{pid}";
const R = "/referee/sessions/{pid}";
const T = "/travelinganalysis/packages/{pid}";
const S = "/settleit/disputes/{pid}";
const SHA = (name: string, label: string): Field => ({ name, label, type: "text", required: true, hint: "64 hexadecimal characters.", example: "a".repeat(64) });

Object.assign(TRUST, {
  "if-we-vanish": {
    patch: { "New deposit": { showCreate: true, hint: "Keep the deposit id from the answer: you open the deposit with it." } },
    sections: [{
      title: "Open a deposit", lookup: { label: "Deposit id" },
      detail: [
        view("Deposit", V),
        act("Still here", "Send heartbeat", `${V}/heartbeat`, [text("note", "Note")], { hint: "While heartbeats arrive on time, nothing is released." }),
        act("Add a beneficiary", "Add beneficiary", `${V}/beneficiaries`, [req(person("user_id", "Member")), text("licence_ref", "Licence reference"), date("active_until", "Licence ends", { example: "2028-01-31T00:00:00Z" })]),
        act("End a beneficiary's licence", "End licence", `${V}/beneficiaries/{user_id}`, [{ ...person("user_id", "Member"), required: true, inPath: true }], { method: "DELETE" }),
        act("Beneficiary: report a breach", "Report breach", `${V}/breach`, [req(area("evidence", "What happened"))], { hint: "Starts the challenge period; the depositor can answer before anything is released." }),
        act("Withdraw a breach report", "Withdraw report", `${V}/breach/withdraw`),
        act("Beneficiary: report that the depositor is gone", "Report dissolution", `${V}/dissolution`, [req(area("evidence", "What you know"))]),
        act("Release agent: approve the release", "Approve release", `${V}/approve-release`, [], { show: true }),
        view("Released key", `${V}/key`, "Only after a release, and only for beneficiaries."),
      ],
    }],
  },
  "look-then-pay": {
    patch: { "List a dataset": { showCreate: true, hint: "Keep the listing id from the answer and share it with buyers." } },
    sections: [{
      title: "Open a listing", lookup: { label: "Listing id" },
      detail: [
        view("Listing", `${L}/listings/{pid}`),
        act("Buy after checking", "Start a purchase", `${L}/listings/{pid}/purchase`, [], { show: true, hint: "You get a purchase id. Nothing is paid until the checks you see have passed." }),
        act("Seller: withdraw the listing", "Withdraw", `${L}/listings/{pid}/withdraw`),
      ],
    }, {
      title: "Open a purchase", lookup: { label: "Purchase id" },
      detail: [
        view("Purchase", `${L}/purchases/{pid}`),
        act("Seller: deposit the key", "Deposit key", `${L}/purchases/{pid}/deposit`, [
          { name: "key_b64", label: "Decryption key file", type: "file-b64", required: true, hint: "Held sealed; released to the buyer only when the payment is released." },
          text("ciphertext_location", "Where the encrypted data is"), person("arbiter_id", "Arbiter (optional)"),
        ]),
        act("Seller: place the data in the sealed room", "Upload data", `${L}/purchases/{pid}/artifact`, [{ name: "file", label: "Data file", type: "upload-raw", required: true }], { show: true }),
        act("Run the agreed checks", "Run checks", `${L}/purchases/{pid}/check`, [], { show: true, hint: "The checks run on the real data in a sealed room; the buyer sees only pass or fail." }),
        act("Buyer: pay", "Fund through escrow", `${L}/purchases/{pid}/fund`, [], { show: true, hint: "No money moves until payments are switched on for this server." }),
        view("Key", `${L}/purchases/{pid}/key`, "For the buyer, after the payment is released."),
        act("Walk away", "Abandon purchase", `${L}/purchases/{pid}/abandon`),
      ],
    }],
  },
  "clean-title": {
    patch: { "Run a check": { showCreate: true } },
    sections: [
      act("Reports for an item", "Show reports", "/cleantitle/items/{item_id}/reports", [idInPath("item_id", "IP registry title id")], { method: "GET", show: true }),
      { title: "Open a report", lookup: { label: "Report id" }, detail: [
        view("Report", "/cleantitle/reports/{pid}"),
        act("Attach to an escrow deal", "Attach", "/cleantitle/reports/{pid}/attach", [req(text("deal_id", "Deal id"))]),
      ] },
    ],
  },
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
  rulebooks: {
    sections: [
      act("Preview how the rules split credit", "Preview", "/rulebooks/groups/{group_id}/preview", [text("subject_id", "Ledger subject (optional)")], { method: "GET", show: true }),
      act("Propose a rulebook", "Put to a vote", "/rulebooks/groups/{group_id}/propose", [
        req(text("template", "Template key", { hint: "A key from the templates above.", example: "equal" })), json("params", "Settings", { initial: "{}" }),
      ], { show: true, hint: "The group votes; nothing changes until the vote passes." }),
      act("Object to the defaults on a title", "Object", "/rulebooks/titles/{title_id}/object", [idInPath("title_id", "IP registry title id"), req(area("reason", "Why"))]),
    ],
  },
  "neutral-ground": {
    patch: {
      Sessions: {
        hint: "Open a session to stage data, run the agreed job and sign what may leave the room.",
        detail: [
          view("Session", N),
          act("List what we will bring", "Save manifest", `${N}/manifest`, [
            req(myGroup("group_id", "Your group")),
            req(json("items", "Files", { initial: "[{\"name\": \"\", \"sha256\": \"\", \"size\": 0}]", example: [{ name: "data.csv", sha256: "a".repeat(64), size: 10 }] })),
          ]),
          act("Stage a file in the room", "Upload", `${N}/inputs`, [
            req(myGroup("group_id", "Your group")), req(text("name", "File name, as in your manifest", { example: "data.csv" })),
            { name: "file", label: "File", type: "upload-raw", required: true },
          ], { show: true, hint: "The file goes into the sealed room. The other group never sees it." }),
          { ...list("Runs", `${N}/runs`, { titleKeys: ["summary", "id"], metaKeys: ["status", "exit_code", "created_at"] }), create: { label: "Run a job", path: `${N}/runs`, fields: [
            req(tags("command", "Command", { hint: "Program and arguments, separated by commas.", example: ["python", "compare.py"] })), text("summary", "What it does"), num("timeout_s", "Time limit (seconds)", { initial: "600" }),
          ] } },
          act("Ask to take a result out", "Request export", `${N}/exports`, [req(text("artifact_name", "File name in the room")), SHA("sha256", "Its SHA-256"), area("summary", "What it contains")],
            { show: true, hint: "Both groups must sign before anything leaves." }),
          act("Sign an export", "Sign", "/neutralground/exports/{export_id}/sign", [idInPath("export_id", "Export id")], { show: true }),
          act("See an export request", "Open request", "/neutralground/exports/{export_id}", [idInPath("export_id", "Export id")], { method: "GET", show: true }),
          act("Read a signed export", "Open export", "/neutralground/exports/{export_id}/content", [idInPath("export_id", "Export id")], { method: "GET", show: true }),
          view("Audit trail", `${N}/audit`),
          act("Wipe the room", "Wipe now", `${N}/wipe`, [], { hint: "Erases everything staged in the room. Rooms are also wiped when they expire." }),
        ],
      },
    },
  },
  "forgetful-referee": {
    patch: {
      Sessions: {
        hint: "Two sides each give a secret; the referee answers only the agreed questions, then forgets both.",
        actions: [button("Cancel", "/referee/sessions/{id}/cancel", { danger: true, showIf: { key: "status", values: ["proposed", "approved"] } })],
        detail: [
          view("Session", R),
          act("Change the questions", "Save questions", `${R}/questions`, [req(tags("questions", "Questions", { hint: "Separate with commas. Changing them needs both approvals again." }))], { method: "PUT" }),
          act("Approve this version", "Approve", `${R}/approve`, [req(num("version", "Version you read", { initial: "1" }))]),
          act("Give my secret", "Submit secret", `${R}/secret`, [req(area("content", "Your side's text", { hint: "Seen only by the sealed referee, never by the other side or stored after the answer." }))], { show: true }),
          view("Audit trail", `${R}/audit`),
        ],
      },
    },
    sections: [
      act("Check questions before proposing", "Screen questions", "/referee/screen", [req(tags("questions", "Questions"))], { show: true, hint: "Flags questions that would leak a secret outright." }),
    ],
  },
  "traveling-analysis": {
    patch: {
      Packages: {
        hint: "Your code travels to the data; only results the data's owners release come back.",
        detail: [
          view("Package", T),
          act("Upload the code archive", "Upload archive", `${T}/archive`, [{ name: "file", label: "Archive file (tar.gz)", type: "upload-raw", required: true }], { show: true }),
          act("Data owner: review", "Record review", `${T}/review`, [check("approve", "Approve this analysis"), num("min_count", "Smallest group size a result may show", { initial: "10" }), text("note", "Note")]),
          act("Run", "Run the analysis", `${T}/run`, [], { show: true }),
          act("See a result", "Open result", "/travelinganalysis/results/{result_id}", [idInPath("result_id", "Result id")], { method: "GET", show: true }),
          act("Data owner: release or withhold a result", "Decide", "/travelinganalysis/results/{result_id}/decide", [idInPath("result_id", "Result id"), check("release", "Release this result to the analysts")]),
          view("Audit trail", `${T}/audit`),
        ],
      },
    },
  },
  seals: {
    patch: {
      "My seals": {
        detail: [
          view("Seal", "/seal/{pid}"), view("Proof", "/seal/{pid}/proof", "The chain entry and any outside timestamps."),
          act("Check a file against this seal", "Verify", "/seal/{pid}/verify", [{ name: "sha256", label: "File", type: "file-sha256", required: true, hint: "Hashed in your browser; the file is not uploaded." }], { show: true }),
          act("Approve release", "Approve", "/seal/{pid}/approve", [], { show: true }),
          view("Released content", "/seal/{pid}/payload", "Only once the seal's release rule is met."),
        ],
      },
    },
    sections: [
      act("Seal a file", "Create seal", "/seal/hash", [{ name: "sha256", label: "File", type: "file-sha256", required: true, hint: "Hashed in your browser; the file is not uploaded." }, text("kind", "Kind", { initial: "generic" })], { show: true }),
    ],
  },
  "settle-it": {
    patch: {
      "My disagreements": {
        hint: "Open a disagreement to write each side's claim, agree on a decisive test and record its result.",
        detail: [
          view("Disagreement", S),
          act("Answer the invitation", "Accept", `${S}/respond`, [check("accept", "I accept settling this by a test")]),
          act("My claim", "Save my claim", `${S}/claim`, [area("claim", "What I claim"), area("prediction", "What I predict the test will show"), area("would_change_mind", "What would change my mind")], { method: "PUT" }),
          act("Propose the test", "Propose test", `${S}/tests`, [
            req(area("protocol", "Protocol")), req(json("success_criteria", "What each outcome means", { initial: "{\"a\": \"\", \"b\": \"\"}", example: { a: "effect above 5%", b: "effect below 1%" } })),
            req(area("inconclusive_criteria", "What counts as inconclusive")),
          ], { show: true }),
          act("Sign the test", "Sign", `${S}/sign`, [req(num("version", "Version you read", { initial: "1" }))]),
          view("Labs that could run it", `${S}/lab-candidates`),
          act("Propose a lab", "Propose lab", `${S}/lab`, [req(person("lab_user_id", "Lab contact")), num("amount_minor", "Fee (cents, optional)", { example: 5000 }), choice("currency", "Currency", ["USD", "CAD", "EUR"])]),
          act("Approve the proposed lab", "Approve lab", `${S}/lab/approve`), act("Reject the proposed lab", "Reject lab", `${S}/lab/reject`),
          act("Lab: answer", "Answer", `${S}/lab/answer`, [check("accept", "We will run this test")]),
          act("Lab: record the result", "Save result", `${S}/result`, [
            req(text("outcome", "Outcome", { hint: "One of the outcomes named in the signed test, or inconclusive.", example: "a" })), area("observations", "Observations"), text("data_sha256", "SHA-256 of the data (optional)", { example: "a".repeat(64) }),
          ]),
          act("Add a short response", "Post response", `${S}/responses`, [req(area("text", "Response"))]),
          act("Publish", "Save", `${S}/publish`, [check("publish", "I agree to publish this record")], { method: "PUT", hint: "Published only when both sides agree." }),
        ],
      },
    },
    sections: [{ title: "Read a published record", lookup: { label: "Record id" }, detail: [view("Published record", "/settleit/public/{pid}")] }],
  },
  references: {
    patch: {
      Labs: {
        create: { label: "Add a lab", path: "/labrefs/labs", fields: [req(text("name", "Lab name")), req(text("pi_orcid", "Lab head's ORCID iD", { example: "0000-0002-1825-0097" })), text("institution", "Institution"), text("institution_domain", "Institution's web domain")] },
        actions: [button("Ask about this lab", "/labrefs/inquiries", { body: { lab_id: "{id}", understood: true } })],
        detail: [
          view("Who can answer", "/labrefs/labs/{pid}/availability"),
          act("I worked here", "Claim affiliation", "/labrefs/labs/{pid}/affiliations", [choice("evidence", "How this can be checked", ["coauthorship", "orcid_employment"], { required: true }), choice("status", "Status", ["former", "current"])], { show: true }),
        ],
      },
      "My inquiries": {
        actions: [button("Close", "/labrefs/inquiries/{id}/close", { showIf: { key: "status", values: ["open"] } })],
        detail: [view("Inquiry", "/labrefs/inquiries/{pid}")],
      },
      Inbox: {
        actions: [
          button("Accept", "/labrefs/invites/{id}/respond", { body: { accept: true, understood: true }, showIf: { key: "status", values: ["pending"] } }),
          button("Decline", "/labrefs/invites/{id}/respond", { body: { accept: false }, showIf: { key: "status", values: ["pending"] } }),
        ],
      },
    },
    sections: [
      list("My affiliations", "/labrefs/affiliations/me", { titleKeys: ["lab_name", "lab_id"], metaKeys: ["status", "verified", "open_to_questions"], actions: [
        button("Open to questions", "/labrefs/affiliations/{id}", { method: "PATCH", body: { open_to_questions: true } }),
        button("Not open to questions", "/labrefs/affiliations/{id}", { method: "PATCH", body: { open_to_questions: false } }),
        button("Remove", "/labrefs/affiliations/{id}", { method: "DELETE", danger: true }),
      ] }),
      { title: "Open a conversation", lookup: { label: "Conversation id", hint: "From your inquiry or your inbox." }, detail: [
        view("Conversation", "/labrefs/threads/{pid}"),
        act("Write", "Send message", "/labrefs/threads/{pid}/messages", [req(area("body", "Message"))]),
        act("Answer the standard questions", "Save answers", "/labrefs/threads/{pid}/answers", [
          num("mentoring", "Mentoring (1 to 5)", { initial: "3" }), num("authorship_fairness", "Fair authorship (1 to 5)", { initial: "3" }),
          num("funding_stability", "Funding stability (1 to 5)", { initial: "3" }), num("hours", "Sustainable hours (1 to 5)", { initial: "3" }),
          choice("would_join_again", "Would you join again?", ["yes", "no", "unsure"]),
        ]),
        act("Report this conversation", "Report", "/labrefs/threads/{pid}/report", [text("reason", "Reason", { initial: "other" }), text("details", "What happened"), check("close", "Also close the conversation", { initial: "off" })]),
      ] },
    ],
  },
  "ip-registry": {
    patch: {
      "My records": {
        detail: [
          view("Record", "/ipregistry/records/{pid}"), view("Export", "/ipregistry/records/{pid}/export"),
          act("Who can see it", "Save visibility", "/ipregistry/records/{pid}/visibility", [choice("visibility", "Visibility", ["private", "group", "public"], { required: true }), myGroup("group_id", "Group (for group visibility)")], { method: "PATCH" }),
        ],
      },
    },
    sections: [
      list("Licences", "/ipregistry/licences", { titleKeys: ["name", "key"], metaKeys: ["key", "summary"] }),
      act("A group's records", "Show records", "/ipregistry/groups/{group_id}", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("Register a title", "Create title", "/ipregistry/titles", [
        req(text("title", "Title")), choice("item_kind", "Kind", ["dataset", "model", "code", "analysis"], { required: true }),
        { name: "sha256", label: "File", type: "file-sha256", required: true, hint: "Hashed in your browser; the file is not uploaded." },
        area("ownership_basis", "Why you own it"), choice("visibility", "Who can see it", ["private", "group", "public"]), myGroup("group_id", "Group (optional)"),
      ], { show: true, hint: "Titles are switched on by the server after legal review. Keep the title id from the answer." }),
      { title: "Open a title", lookup: { label: "Title id" }, detail: [
        view("Title", "/ipregistry/titles/{pid}"), view("History", "/ipregistry/titles/{pid}/history"),
        view("Trail", "/ipregistry/items/{pid}/trail", "Where the item came from and what was built on it."), view("Trail export", "/ipregistry/items/{pid}/trail/export"),
        act("Co-owner: sign", "Co-sign", "/ipregistry/titles/{pid}/cosign"),
        act("Attach licence terms", "Attach terms", "/ipregistry/titles/{pid}/terms", [req(text("licence_key", "Licence key", { hint: "A key from the licences above.", example: "CC-BY-4.0" })), text("field_of_use", "Field of use"), area("custom_text", "Custom terms")], { show: true }),
        act("Built on another title", "Add link", "/ipregistry/titles/{pid}/derived-from", [text("parent_title_id", "Parent title id"), text("licence", "Licence you rely on"), text("consent_ref", "Consent reference")], { show: true }),
        act("Dispute this title", "Open dispute", "/ipregistry/titles/{pid}/dispute", [req(area("statement", "What is wrong"))], { show: true }),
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

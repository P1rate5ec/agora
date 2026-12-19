// AI-team features: House Exam, Outside Testers, Co-op Model, Field Verdict, Fine-tuning labs, Score, Agent Passport,
// Signed Skills. These modules list nothing by themselves for most items, so items are opened by id.
import type { Extension } from "./index";
import { act, area, button, check, choice, idInPath, json, list, num, person, req, tags, text, view } from "./dsl";

const E = "/houseexam/exams/{pid}";
const P = "/outsidetesters/programmes/{pid}";
const SEV = ["low", "medium", "high", "critical"];

export const AI_TEAMS: Record<string, Extension> = {
  "house-exam": {
    patch: { "Create an exam": { showCreate: true, hint: "Keep the exam id from the answer: you open the exam with it below." } },
    sections: [{
      title: "Open an exam", lookup: { label: "Exam id", hint: "Shown when the exam was created. Only members of the exam's group can open it." },
      detail: [
        view("Exam", E),
        { ...list("Questions", `${E}/items`, { titleKeys: ["question"], metaKeys: ["kind", "status", "source"], actions: [
          button("Approve", `${E}/items/{id}/review`, { body: { approve: true }, showIf: { key: "status", values: ["draft"] } }),
          button("Reject", `${E}/items/{id}/review`, { body: { approve: false }, showIf: { key: "status", values: ["draft"] } }),
          button("Retire", `${E}/items/{id}/retire`, { danger: true, showIf: { key: "status", values: ["active"] } }),
        ] }), create: { label: "Add a question", path: `${E}/items`, fields: [
          req(area("question", "Question")), req(area("reference", "Reference answer")),
          choice("kind", "How it is marked", ["rubric", "exact", "numeric"]),
          area("rubric", "Rubric (for rubric marking)"), num("tolerance", "Tolerance (for numeric marking)", { initial: "0" }),
          check("relative", "Tolerance is relative", { initial: "off" }),
        ] }, hint: "Questions and answers stay inside the group; a model only sees a question while it is being examined." },
        act("Draft questions from our material", "Draft questions", `${E}/draft`, [
          req(json("material", "Material", { initial: "[{\"kind\": \"note\", \"text\": \"\"}]", hint: "A list of {kind, text}. Drafts are never used until a member approves them.", example: [{ kind: "note", text: "We measure X at 4 K." }] })),
        ], { show: true }),
        act("Keep a real exchange as a test", "Keep as test", `${E}/keep`, [
          req(area("question", "What was asked")), area("answer", "What the model answered"), check("correct", "The answer was correct"), area("correction", "The right answer, if it was wrong"),
        ]),
        act("Approved providers", "Save providers", `${E}/providers`, [req(tags("approved_providers", "Providers allowed to see questions", { hint: "Separate with commas." }))], { method: "PUT" }),
        act("Add a model endpoint", "Add endpoint", `${E}/endpoints`, [
          req(text("label", "Label")), req(text("model", "Model name")), req(text("base_url", "Base address", { example: "https://models.example.org/v1" })),
          choice("api_style", "API style", ["openai", "anthropic"], { required: true }),
          text("secret_env", "Name of the server setting that holds the key", { hint: "The key itself is never typed here." }),
        ], { show: true }),
        { ...list("Runs", `${E}/runs`, { titleKeys: ["model_label", "provider", "id"], metaKeys: ["status", "score", "created_at"] }), create: { label: "Run the exam", path: `${E}/runs`, fields: [
          req(text("provider", "Provider")), text("model_label", "Model label"),
          req(tags("consent_providers", "Providers the group agrees may see the questions", { hint: "Must include the provider above." })),
        ] } },
        act("Compare two runs", "Compare", `${E}/compare`, [req(text("current", "Current run id")), req(text("candidate", "Candidate run id"))], { method: "GET", show: true }),
        view("Offline runner bundle", `${E}/runner-bundle`, "For running the exam on the group's own machine, so questions never leave it."),
        act("Upload offline results", "Save results", `${E}/runner-results`, [
          req(text("model_label", "Model label")), text("endpoint_note", "Where it ran"),
          req(json("results", "Results", { initial: "[]", hint: "The results list the runner wrote.", example: [{ item_id: "x", answer: "y" }] })),
          check("canary_leak", "The runner reported a leaked canary", { initial: "off" }),
        ], { show: true }),
      ],
    }],
  },
  "outside-testers": {
    patch: { "New programme": { showCreate: true, hint: "Keep the programme id from the answer: testers and the arbiter open the programme with it." } },
    sections: [{
      title: "Open a programme", lookup: { label: "Programme id", hint: "The owning group shares the programme id with testers." },
      detail: [
        view("Programme", P),
        view("Badge", `${P}/badge`),
        act("Enrol as a tester", "Enrol", `${P}/enroll`, [{ name: "agree_to_rules", label: "I agree to the programme's rules", type: "checkbox", initial: "off" }]),
        list("Enrolments", `${P}/enrollments`, { titleKeys: ["tester_name", "tester_id", "id"], metaKeys: ["status"], hint: "Visible to the owning group, which vets each tester.", actions: [
          button("Approve", `${P}/enrollments/{id}/vet`, { body: { approve: true }, showIf: { key: "status", values: ["pending"] } }),
          button("Refuse", `${P}/enrollments/{id}/vet`, { body: { approve: false }, danger: true, showIf: { key: "status", values: ["pending"] } }),
        ] }),
        act("Testing room", "Open a testing room", `${P}/sessions`, [], { show: true, hint: "Testers reach the model only inside a sealed room. Not available while this server has no sealed-room provider." }),
        act("Close a testing room", "Close room", `${P}/sessions/{sid}/close`, [idInPath("sid", "Room id")]),
        { ...list("Findings", `${P}/findings`, { titleKeys: ["title"], metaKeys: ["severity", "status", "bounty_minor"], actions: [
          button("Accept", `${P}/findings/{id}/triage`, { body: { decision: "accept" }, showIf: { key: "status", values: ["submitted"] } }),
          button("Reject", `${P}/findings/{id}/triage`, { body: { decision: "reject" }, showIf: { key: "status", values: ["submitted"] } }),
          button("Mark duplicate", `${P}/findings/{id}/triage`, { body: { decision: "duplicate" }, showIf: { key: "status", values: ["submitted"] } }),
          button("Dispute", `${P}/findings/{id}/dispute`, { prompt: { key: "statement", label: "Why you disagree" }, showIf: { key: "status", values: ["rejected", "duplicate", "accepted"] } }),
          button("Arbiter: uphold", `${P}/findings/{id}/arbitrate`, { body: { accept: true }, showIf: { key: "status", values: ["disputed"] } }),
          button("Arbiter: dismiss", `${P}/findings/{id}/arbitrate`, { body: { accept: false }, showIf: { key: "status", values: ["disputed"] } }),
        ] }), create: { label: "Report a finding", path: `${P}/findings`, fields: [
          req(text("title", "Title")), choice("severity", "Severity", SEV, { required: true }), req(area("body", "What you found and how to reproduce it")),
        ] } },
        list("Disclosures", `${P}/disclosures`, { titleKeys: ["title"], metaKeys: ["severity", "disclosed_at"] }),
      ],
    }],
  },
};

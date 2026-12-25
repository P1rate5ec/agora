// Research tools, Discover and AI features: Front Desk (owner side), fine-tuning labs, Grant Shelf loans, Unfinished
// Business, the ledger's agreements, Making Of, Many Hands, Missing Piece, Near-Miss, Co-op Model, data finder,
// Favor Loops, Field Verdict, Folklore, agents, bots, assists and the anomaly drawer.
import type { Extension } from "./index";
import { act, area, button, check, choice, date, idInPath, json, list, myGroup, num, person, req, tags, text, view } from "./dsl";

const F = "/frontdesk/desks/{pid}";
const FT = "/ftlabs/engagements/{pid}";
const HI = "/handover/interviews/{pid}";
const LA = "/ledger/agreements/{pid}";
const MS = "/makingof/stories/{pid}";
const MH = "/manyhands/studies/{pid}";
const C = "/coopmodel/coops/{pid}";
const sha = (name: string, label: string) => req(text(name, label, { hint: "64 hexadecimal characters.", example: "a".repeat(64) }));

export const RESEARCH: Record<string, Extension> = {
  "front-desk": {
    patch: {
      "My desks": {
        hint: "Open a desk to write the notes it may answer from, answer what it could not, and see how it is used.",
        detail: [
          { ...view("Desk", F), create: { label: "Away settings", method: "PATCH", path: F, fields: [
            check("away", "I am away", { initial: "off" }), text("away_message", "Away message"), choice("digest", "When to tell me about new questions", ["instant", "daily"]),
          ] } },
          { ...list("Notes the desk may answer from", `${F}/notes`, { titleKeys: ["title"], metaKeys: ["kind", "quotable"], actions: [
            button("Edit", `${F}/notes/{id}`, { method: "PATCH", fields: [text("title", "Title"), area("body", "Text"), check("quotable", "The desk may quote this word for word", { initial: "off" })] }),
            button("Delete", `${F}/notes/{id}`, { method: "DELETE", danger: true }),
          ] }), create: { label: "Add a note", path: `${F}/notes`, fields: [
            req(text("title", "Title")), req(area("body", "Text")), choice("kind", "Kind", ["other", "protocol", "reagent", "instrument", "parameter", "pitfall", "code_data", "faq"]), check("quotable", "The desk may quote this word for word", { initial: "off" }),
          ] }, hint: "The desk answers only from these notes and the paper. Notes that are not quotable are never shown to askers." },
          list("Questions waiting for you", `${F}/questions?status=open`, { titleKeys: ["text", "question"], metaKeys: ["status", "created_at"], actions: [
            button("Answer", `${F}/questions/{id}/answer`, { fields: [
              req(area("text", "Your answer")), check("publish", "Show this question and answer on the desk", { initial: "off" }),
              check("save_as_note", "Keep the answer as a note for next time", { initial: "off" }), text("note_title", "Note title"),
            ] }),
            button("Publish", `${F}/questions/{id}/publish`, { body: { published: true } }),
            button("Keep as a note", `${F}/questions/{id}/save-note`),
            button("Hide", `${F}/questions/{id}/hide`),
            button("Dismiss", `${F}/questions/{id}/dismiss`, { danger: true }),
          ] }),
          act("Try the desk", "Ask", `${F}/ask`, [req(area("text", "Question"))], { show: true, hint: "See what a visitor would get." }),
          view("Usage", `${F}/stats`),
          act("Send me the digest now", "Send digest", `${F}/digest/send`),
          act("Let a co-author help", "Add helper", `${F}/staff`, [req(person("user_id", "Member"))]),
          act("Remove a helper", "Remove helper", `${F}/staff/{user_id}`, [{ ...person("user_id", "Member"), required: true, inPath: true }], { method: "DELETE" }),
          act("Prove you are an author", "Verify", `${F}/verify`, [], { show: true }),
        ],
      },
    },
  },
  "fine-tuning-labs": {
    patch: {
      Labs: {
        detail: [
          act("Start an engagement with this lab", "Request engagement", "/ftlabs/labs/{pid}/engagements", [
            req(myGroup("group_id", "Your group")), req(text("base_model", "Base model")), req(area("goal", "Goal")),
            choice("training_location", "Where training runs", ["group_workspace", "agora_managed"]),
          ], { show: true }),
          act("Lab staff: add an expert", "Add expert", "/ftlabs/labs/{pid}/staff", [req(person("user_id", "Member")), text("title", "Title", { initial: "expert" })]),
        ],
      },
      "My engagements": {
        hint: "Open an engagement to agree the scope, list data sources, run jobs and take the hand-over.",
        detail: [
          view("Engagement", FT),
          act("Scope and acceptance test", "Propose scope", `${FT}/scope`, [
            req(text("acceptance_exam_id", "House Exam id used as the acceptance test")), req(num("acceptance_threshold", "Score needed to accept (0 to 1)", { initial: "0.8", example: 0.8 })),
            num("price_minor", "Price (cents)", { initial: "0" }), choice("currency", "Currency", ["USD", "CAD", "EUR"]),
          ], { show: true }),
          act("Agree to the scope", "Agree", `${FT}/agree`),
          act("Add a data source", "Add source", `${FT}/sources`, [
            req(json("descriptor", "What the data is", { initial: "{\"name\": \"\", \"rows\": 0}", example: { name: "lab notes", rows: 10 } })), req(text("licence", "Licence")),
            req(text("consent_basis", "Consent basis", { hint: "Why you may use this data for training." })),
          ], { show: true, hint: "Only a description and a hash are recorded here. The data stays where training runs." }),
          act("Start a training job", "Start job", `${FT}/jobs`, [req(json("spec", "Job settings", { initial: "{}", example: { epochs: 1 } }))], { show: true }),
          act("Score a run on the acceptance test", "Evaluate", `${FT}/evals`, [req(text("run_id", "Run id"))], { show: true }),
          act("Model or data card", "Save card", `${FT}/cards`, [choice("kind", "Card", ["model", "dataset"], { required: true }), req(json("content", "Content", { initial: "{}", example: { summary: "x" } }))]),
          act("Hand over the weights", "Hand over", `${FT}/handover`, [sha("weights_sha256", "SHA-256 of the weights"), text("note", "Note")], { show: true }),
        ],
      },
    },
  },
  "grant-shelf": {
    patch: {
      "My applications": {
        actions: [button("Remove", "/grantshelf/applications/{id}", { method: "DELETE", danger: true })],
      },
      "Search the shelf": {
        actions: [button("Ask to borrow", "/grantshelf/applications/{id}/loans", { fields: [req(text("part", "Which part", { hint: "For example: summary, case for support, budget.", example: "summary" })), area("message", "Message to the owner")] })],
      },
      "Loan requests to me": {
        actions: [button("Decline", "/grantshelf/loans/{id}/decline"), button("Revoke", "/grantshelf/loans/{id}/revoke", { danger: true }), button("Who opened it", "/grantshelf/loans/{id}/access-log", { method: "GET", show: true })],
      },
    },
    sections: [
      view("Before you share: redaction checklist", "/grantshelf/redaction-checklist"),
      list("What I borrowed", "/grantshelf/loans/mine", { titleKeys: ["part", "id"], metaKeys: ["state", "expires_at"], actions: [
        button("Accept the lending terms", "/grantshelf/loans/{id}/accept-terms"),
        button("Say thanks", "/grantshelf/loans/{id}/thanks", { prompt: { key: "text", label: "Thank-you note" } }),
      ] }),
    ],
  },
  "unfinished-business": {
    patch: {
      "Exit interviews": {
        detail: [
          view("Interview", HI),
          act("Answer the next question", "Save answer", `${HI}/answer`, [req(area("text", "Your answer"))], { show: true }),
          act("Draft the handover document", "Write draft", `${HI}/draft`, [], { show: true, hint: "Written by AI from your answers. You edit and approve it before anyone else sees it." }),
          act("Edit the draft", "Save draft", `${HI}/draft`, [req(area("text", "Handover document"))], { method: "PUT" }),
          act("Approve or discard", "Decide", `${HI}/decide`, [check("approve", "Approve and file this handover with the group")]),
        ],
      },
      "Projects on offer": {
        actions: [
          button("I am interested", "/handover/offers/{id}/interest", { body: { interested: true } }),
          button("Not for me", "/handover/offers/{id}/interest", { body: { interested: false } }),
          button("Accept the terms", "/handover/offers/{id}/accept", { body: { accept: true } }),
        ],
      },
    },
    sections: [
      act("A group's handovers", "Show", "/handover/groups/{group_id}/handovers", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("A group's stalled projects", "Show", "/handover/groups/{group_id}/stalled", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("Offer a stalled project", "Offer project", "/handover/groups/{group_id}/stalled", [
        { ...myGroup("group_id", "Group"), required: true, inPath: true }, req(text("title", "Title")), area("summary", "Where it stands"),
        tags("skills", "Skills needed"), req(text("credit_offered", "Credit offered", { hint: "For example: first authorship on the paper." })),
      ], { show: true }),
      act("Find people for a stalled project", "Find matches", "/handover/stalled/{project_id}/match", [idInPath("project_id", "Project id")], { show: true }),
      act("Offer terms to a match", "Send terms", "/handover/stalled/{project_id}/matches/{match_id}/terms", [idInPath("project_id", "Project id"), idInPath("match_id", "Match id"), req(area("terms", "Terms"))]),
    ],
  },
  ledger: {
    patch: {
      "Collaboration agreements": {
        detail: [
          view("Agreement", LA),
          act("Start an amendment", "Amend", `${LA}/amend`, [text("change_note", "What changes")], { show: true }),
          act("Edit the draft", "Save", LA, [text("change_note", "What changed"), tags("authorship_order", "Authorship order (member ids)", { example: ["$me"] }), json("sections", "Sections", { initial: "{}" })], { method: "PATCH" }),
          act("Withdraw my signature", "Withdraw", `${LA}/withdraw`), act("End the agreement", "End", `${LA}/end`),
        ],
      },
    },
    sections: [
      view("Agreement template", "/ledger/agreements/template"),
      view("How contribution kinds map to credit roles", "/ledger/groups/{group_id}/credit-mapping"),
      act("Change a mapping", "Save mapping", "/ledger/groups/{group_id}/credit-mapping/{kind}", [idInPath("kind", "Contribution kind"), req(tags("roles", "Credit roles", { example: ["Investigation"] }))], { method: "PUT" }),
      act("Credit for one piece of work", "Show credit", "/ledger/groups/{group_id}/credit/{subject_id}", [idInPath("subject_id", "Subject id")], { method: "GET", show: true }),
    ],
  },
  "making-of": {
    patch: {
      Stories: {
        hint: "A story is drafted by AI only from items members opted in. Nothing is published until every person named approves.",
        detail: [
          view("Story", MS), view("Timeline", `${MS}/timeline`),
          act("Correct the claims", "Save claims", `${MS}/claims`, [req(json("claims", "Claims", { initial: "[]", example: [{ text: "We tried X first.", sources: [] }] }))], { method: "PUT" }),
          act("Draft again", "Redraft", `${MS}/redraft`, [], { show: true }),
          act("Approve my part", "Approve", `${MS}/approve`), act("Publish", "Publish", `${MS}/publish`, [], { show: true }),
          act("Keep it private", "Keep private", `${MS}/keep-private`),
        ],
      },
    },
    sections: [
      act("Take an item back", "Revoke opt-in", "/makingof/optins/revoke", [{ name: "group_id", label: "Group", type: "text", fixed: "{group_id}" }, req(text("item_kind", "Kind of item", { example: "post" })), req(text("item_id", "Item id"))]),
    ],
  },
  "many-hands": {
    patch: {
      "Open studies": {
        detail: [
          view("Study", MH), view("Participating labs", `${MH}/labs`), view("Progress", `${MH}/progress`),
          act("Join with my group", "Join", `${MH}/join`, [req(myGroup("group_id", "Group")), req(text("signed_name", "Sign with your name")), req(text("terms_hash", "Terms hash", { hint: "Shown on the study: it proves which terms you signed." }))]),
          act("Decline the invitation", "Decline", `${MH}/decline`),
          act("Submit our data", "Submit", `${MH}/submissions`, [
            req(num("protocol_version", "Protocol version you followed", { initial: "1" })), req(json("data", "Rows", { initial: "[]", example: [{ n: 20 }] })),
            req(tags("deviations", "Deviations from the protocol", { hint: "Write none if there were none.", example: ["none"] })),
          ], { show: true }),
          view("Our submissions", `${MH}/submissions/mine`),
          act("Leave the study", "Drop out", `${MH}/dropout`, [text("reason", "Reason")]),
          view("Results", `${MH}/results`, "Released to everyone at once, after the freeze."),
        ],
      },
      Mine: {
        detail: [
          view("Study", MH),
          act("Edit the plan", "Save", MH, [area("summary", "Summary"), area("protocol", "Protocol"), area("authorship_terms", "Authorship terms"), date("deadline", "Deadline", { example: "2027-06-30T00:00:00Z" })], { method: "PATCH" }),
          act("Invite labs", "Find and invite", `${MH}/recruit`, [text("query", "Who to look for"), num("limit", "How many", { initial: "20" })], { show: true }),
          act("Freeze the protocol", "Freeze", `${MH}/freeze`, [], { hint: "After the freeze the protocol cannot change and labs can start." }),
          act("Release the results", "Release", `${MH}/release`, [], { show: true }),
        ],
      },
    },
    sections: [view("Terms template", "/manyhands/terms-template")],
  },
  "missing-piece": {
    patch: {
      "My requests": {
        detail: [
          view("Request", "/missingpiece/requests/{pid}"),
          list("People who could help", "/missingpiece/requests/{pid}/helpers", { titleKeys: ["display_name", "name", "user_id"], metaKeys: ["why", "status"], itemKey: "user_id", actions: [
            button("How to reach them", "/missingpiece/requests/{pid}/helpers/{id}/connect", { method: "GET", show: true }),
            button("Invite to a group", "/missingpiece/requests/{pid}/helpers/{id}/invite", { fields: [req(myGroup("group_id", "Group"))] }),
          ] }),
          act("Pass it to someone I know", "Refer", "/missingpiece/requests/{pid}/refer", [req(person("user_id", "Member"))]),
        ],
      },
    },
    sections: [
      { ...view("Pings", "/missingpiece/settings"), create: { label: "Save", method: "PUT", path: "/missingpiece/settings", fields: [check("pings_enabled", "Tell me when my skills match someone's request")] } },
    ],
  },
  opportunities: {
    patch: {
      Opportunities: {
        detail: [
          view("People who fit", "/missingpiece/opportunities/{pid}/matches"),
          act("Assemble a team", "Invite team", "/missingpiece/opportunities/{pid}/team", [text("name", "Team name"), req(tags("user_ids", "Member ids", { example: ["$user"] }))], { show: true }),
        ],
      },
    },
  },
  replicate: {
    patch: {
      "Replication challenges": {
        detail: [
          view("Challenge", "/missingpiece/replications/{pid}"),
          act("Report a replication result", "Submit result", "/missingpiece/replications/{pid}/results", [
            choice("outcome", "Outcome", ["replicated", "partially", "not_replicated"], { required: true }), area("report", "Report"), tags("artifact_hashes", "Hashes of your data or code"),
          ], { show: true }),
          act("Author: respond to a result", "Respond", "/missingpiece/replications/results/{rid}/respond", [idInPath("rid", "Result id"), req(area("response", "Response"))]),
          act("Close the challenge", "Close", "/missingpiece/replications/{pid}/close"),
        ],
      },
    },
  },
  "near-miss": {
    patch: { "My reports": { actions: [button("Delete", "/nearmiss/reports/{id}", { method: "DELETE", danger: true })] } },
    sections: [
      view("How reports are handled", "/nearmiss/config"),
      list("Shared pools", "/nearmiss/pools?group_id={group_id}", { titleKeys: ["name", "id"], metaKeys: ["size", "status"] }),
      list("Tests from other groups' near misses", "/nearmiss/tests?group_id={group_id}", { titleKeys: ["title", "id"], metaKeys: ["severity"], actions: [
        button("We passed", "/nearmiss/tests/{id}/results", { body: { group_id: "{group_id}", passed: true } }),
        button("We failed", "/nearmiss/tests/{id}/results", { body: { group_id: "{group_id}", passed: false } }),
      ] }),
    ],
  },
  "co-op-model": {
    patch: {
      "My co-ops": {
        create: { label: "Found a co-op", path: "/coopmodel/coops", fields: [req(myGroup("group_id", "Founding group")), req(text("name", "Name")), text("base_model", "Base model"), area("purpose", "Purpose")] },
        detail: [
          view("Co-op", C),
          { ...list("Applications", `${C}/applications`, { titleKeys: ["group_name", "group_id"], metaKeys: ["status"] }), create: { label: "Apply with my group", path: `${C}/applications`, fields: [req(myGroup("group_id", "Group"))] } },
          { ...list("Contributions", `${C}/contributions`, { titleKeys: ["name"], metaKeys: ["group_id", "weight", "status"], actions: [
            button("Withdraw", "/coopmodel/contributions/{id}/withdraw", { danger: true }),
          ] }), create: { label: "Contribute data", path: `${C}/contributions`, fields: [
            req(myGroup("group_id", "Group")), req(text("name", "Name")), sha("sha256", "SHA-256 of the data"), num("weight", "Weight", { initial: "1" }),
          ] }, hint: "Only a description and a hash are recorded. The data never leaves your group's own storage." },
          act("Propose a decision", "Put to a vote", `${C}/proposals`, [req(text("title", "Title")), choice("action", "Decision", ["admit_member", "start_round", "release_model", "license_outsider", "distribute_revenue"], { required: true }), json("payload", "Details", { initial: "{}" })], { show: true }),
          view("Training rounds", `${C}/rounds`), view("Model versions", `${C}/versions`), view("Licences", `${C}/licenses`), view("Statements", `${C}/statements`),
          act("Preview a revenue split", "Preview", `${C}/revenue/preview`, [req(text("version_id", "Model version id")), req(num("amount_minor", "Amount (cents)", { initial: "10000" }))], { show: true }),
          act("Record a finished training round", "Complete round", "/coopmodel/rounds/{round_id}/complete", [idInPath("round_id", "Round id"), sha("model_sha256", "SHA-256 of the trained model")], { show: true }),
          act("Leave the co-op", "Leave", `${C}/leave`, [req(myGroup("group_id", "Group"))]),
        ],
      },
    },
  },
  "who-has-this-data": {
    patch: {
      "My requests": { hint: "Requests you sent. The holder decides whether to reveal who they are." },
    },
    sections: [
      act("My group's data cards", "Show cards", "/datafinder/groups/{group_id}/cards", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("Describe data my group holds", "Add card", "/datafinder/groups/{group_id}/cards", [
        { ...myGroup("group_id", "Group"), required: true, inPath: true }, req(text("modality", "Kind of data", { example: "RNA-seq" })), text("organism", "Organism or subject"),
        choice("size_bucket", "Size", ["small", "medium", "large", "very_large"], { required: true }), choice("access_terms", "Access terms", ["on_request", "open", "collaboration", "paid", "restricted"], { required: true }), choice("rights_status", "Who holds the rights", ["unclear", "group", "institution"]), tags("conditions", "Conditions"), check("share_conditions", "Show the conditions in searches"),
      ], { show: true, hint: "A card says what kind of data exists, never the data itself or who holds it." }),
      act("Remove a card", "Remove", "/datafinder/cards/{card_id}", [idInPath("card_id", "Card id")], { method: "DELETE" }),
      act("Ask a holder", "Send request", "/datafinder/hits/{hit_id}/request", [idInPath("hit_id", "Hit id from your search"), area("message", "Message")], { show: true }),
      act("Requests to my group", "Show requests", "/datafinder/groups/{group_id}/requests", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("Answer a request", "Decide", "/datafinder/requests/{request_id}/decide", [idInPath("request_id", "Request id"), check("reveal", "Reveal my group to the asker")]),
      act("Turn a request into an escrow deal", "Create deal", "/datafinder/requests/{request_id}/deal", [idInPath("request_id", "Request id"), req(text("title", "Title")), req(num("amount_minor", "Amount (cents)", { initial: "10000" })), choice("currency", "Currency", ["USD", "EUR", "GBP"])], { show: true }),
    ],
  },
  "favor-loops": {
    patch: {
      "My offers and asks": { actions: [button("Remove", "/favorloops/items/{id}", { method: "DELETE", danger: true })] },
      "My loops": {
        actions: [button("Join this loop", "/favorloops/loops/{id}/respond", { body: { accept: true } }), button("Pass", "/favorloops/loops/{id}/respond", { body: { accept: false } })],
        detail: [
          view("Loop", "/favorloops/loops/{pid}"),
          act("Confirm a favour", "Confirm", "/favorloops/legs/{leg_id}/confirm", [idInPath("leg_id", "Leg id"), choice("status", "What happened", ["done", "failed"], { required: true }), text("note", "What the help was and what it unblocked", { hint: "Needed when you confirm: it becomes an assist on their profile." })]),
        ],
      },
    },
  },
  "field-verdict": {
    patch: { "My questions": { actions: [button("Retire", "/fieldverdict/questions/{id}/retire", { danger: true })] } },
    sections: [
      act("Leaderboard for a field", "Show leaderboard", "/fieldverdict/leaderboard/{field}", [idInPath("field", "Field")], { method: "GET", show: true }),
      act("Judge a blind match-up", "Get a match-up", "/fieldverdict/fields/{field}/matchup", [idInPath("field", "Field")], { method: "GET", show: true, hint: "Two unnamed models answer the same question. Keep the match-up id to vote." }),
      act("Vote", "Vote", "/fieldverdict/matchups/{mid}/vote", [idInPath("mid", "Match-up id"), choice("choice", "Better answer", ["A", "B", "tie"], { required: true })], { show: true }),
      act("Declare a conflict of interest", "Declare", "/fieldverdict/conflicts", [req(text("vendor", "Model vendor you work with or for"))], { hint: "You are never shown that vendor's models to judge." }),
    ],
  },
  folklore: {
    patch: {
      Entries: { actions: [button("Report", "/folklore/entries/{id}/report", { prompt: { key: "reason", label: "Reason" } })] },
      "My statements": { actions: [button("Withdraw", "/folklore/statements/{id}/withdraw", { danger: true })] },
    },
    sections: [
      list("Statements to check", "/folklore/reviews", { titleKeys: ["text"], metaKeys: ["scope_kind", "scope_name"], actions: [
        button("I can confirm this", "/folklore/reviews/{id}", { body: { vote: "confirm" } }), button("I dispute this", "/folklore/reviews/{id}", { body: { vote: "dispute" } }), button("I cannot say", "/folklore/reviews/{id}", { body: { vote: "abstain" } }),
      ] }),
    ],
  },
  agents: {
    sections: [
      act("Brief me", "Write a brief", "/agents/personal/brief", [choice("period", "Period", ["daily", "weekly"])], { show: true }),
      view("Suggestions from my agent", "/agents/personal/suggestions"),
      act("Pre-screen a conversation", "Start pre-screen", "/agents/prescreen", [req(person("other_user_id", "With")), num("turns", "Turns (2 to 4)", { initial: "4" })],
        { show: true, hint: "Your agent and theirs exchange a few questions; both of you read the transcript before deciding to talk. Both must have agents turned on." }),
      act("Read a pre-screen", "Open", "/agents/prescreen/{prescreen_id}", [idInPath("prescreen_id", "Pre-screen id")], { method: "GET", show: true }),
      view("What my agents did", "/agents/audit"),
      act("Put several agents on one question", "Create agent room", "/agents/rooms", [
        req(text("name", "Room name")), req(area("question", "Question")), req(tags("agent_ids", "Agent ids", { hint: "At least two agents you may use.", example: ["$agent", "$agent"] })), num("max_rounds", "Rounds at most (1 to 5)", { initial: "3" }),
      ], { show: true, hint: "Every message in the room is labelled AI. Keep the room id from the answer." }),
      { title: "Open an agent room", lookup: { label: "Room id" }, detail: [
        view("Room", "/agents/rooms/{pid}"),
        act("Run a round", "Run", "/agents/rooms/{pid}/run", [num("rounds", "Rounds (1 to 5)", { initial: "1" })], { show: true }),
      ] },
      act("AI spending limit", "Save limit", "/agents/budgets/{scope_type}/{scope_id}", [
        { ...choice("scope_type", "For", ["user", "group"]), required: true, inPath: true }, idInPath("scope_id", "Member or group id"),
        num("daily_tokens", "Tokens per day", { initial: "20000" }), num("monthly_tokens", "Tokens per month", { initial: "200000" }),
      ], { method: "PUT", show: true }),
    ],
  },
  bots: {
    sections: [
      list("Bots I made", "/bots/mine", { titleKeys: ["name", "handle"], metaKeys: ["kind", "status", "is_public"], actions: [
        button("Edit", "/bots/{id}", { method: "PATCH", fields: [text("description", "Description"), text("webhook_url", "Webhook address", { example: "https://bots.example.org/hook" }), check("is_public", "Listed in the directory", { initial: "off" })] }),
        button("New secret", "/bots/{id}/rotate-secret", { show: true }),
        button("Delete", "/bots/{id}", { method: "DELETE", danger: true }),
      ] }),
    ],
  },
  assists: {
    patch: {
      Received: {
        actions: [
          button("Show on my profile", "/assists/{id}/visibility", { body: { visible: true } }), button("Hide", "/assists/{id}/visibility", { body: { visible: false } }),
          button("Proof", "/assists/{id}/verify", { method: "GET", show: true }),
        ],
      },
    },
    sections: [view("Export my assists", "/assists/me/export")],
  },
  "anomaly-drawer": {
    patch: { "My anomalies": { actions: [button("Delete", "/anomaly/entries/{id}", { method: "DELETE", danger: true })], detail: [view("Entry", "/anomaly/entries/{pid}")] } },
  },
};

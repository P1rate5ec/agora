// Research tools and Discover: Front Desk (owner side), Grant Shelf loans, the ledger's agreements, Many Hands,
// Missing Piece, Near-Miss, Co-op Model and data finder.
import type { Extension } from "./index";
import { act, area, button, check, choice, idInPath, json, list, myGroup, num, person, req, tags, text, view } from "./dsl";

const F = "/frontdesk/desks/{pid}";
const LA = "/ledger/agreements/{pid}";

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
  "who-has-this-data": {
    patch: {
      "My requests": { hint: "Requests you sent. The holder decides whether to reveal who they are." },
    },
    sections: [
      act("My group's data cards", "Show cards", "/datafinder/groups/{group_id}/cards", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("Describe data my group holds", "Add card", "/datafinder/groups/{group_id}/cards", [
        { ...myGroup("group_id", "Group"), required: true, inPath: true }, req(text("modality", "Kind of data", { example: "RNA-seq" })), text("organism", "Organism or subject"),
        choice("size_bucket", "Size", ["small", "medium", "large", "very_large"], { required: true }), choice("access_terms", "Access terms", ["on_request", "open", "collaboration", "paid", "restricted"], { required: true }), choice("rights_status", "Who holds the rights", ["unclear", "group", "institution"]), tags("conditions", "Conditions"),
      ], { show: true, hint: "A card says what kind of data exists, never the data itself or who holds it." }),
      act("Remove a card", "Remove", "/datafinder/cards/{card_id}", [idInPath("card_id", "Card id")], { method: "DELETE" }),
      act("Ask a holder", "Send request", "/datafinder/hits/{hit_id}/request", [idInPath("hit_id", "Hit id from your search"), area("message", "Message")], { show: true }),
      act("Requests to my group", "Show requests", "/datafinder/groups/{group_id}/requests", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("Answer a request", "Decide", "/datafinder/requests/{request_id}/decide", [idInPath("request_id", "Request id"), check("reveal", "Reveal my group to the asker")]),
      act("Turn a request into an escrow deal", "Create deal", "/datafinder/requests/{request_id}/deal", [idInPath("request_id", "Request id"), req(text("title", "Title")), req(num("amount_minor", "Amount (cents)", { initial: "10000" })), choice("currency", "Currency", ["USD", "EUR", "GBP"])], { show: true }),
    ],
  },
};

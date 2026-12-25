// Research tools and Discover: Front Desk (owner side), Grant Shelf loans, the ledger's agreements, Making Of,
// Many Hands, Missing Piece, Near-Miss, Co-op Model, data finder,
// Favor Loops, Field Verdict, Folklore, agents, bots, assists and the anomaly drawer.
// Research tools, Discover and AI features: fine-tuning labs, Grant Shelf loans, Unfinished
// Business, the ledger's agreements, Making Of, Many Hands, Missing Piece, Near-Miss, Co-op Model, data finder,
// Field Verdict, Folklore, agents, bots, assists and the anomaly drawer.
import type { Extension } from "./index";
import { act, area, button, check, choice, idInPath, json, list, myGroup, num, person, req, tags, text, view } from "./dsl";

const LA = "/ledger/agreements/{pid}";
const sha = (name: string, label: string) => req(text(name, label, { hint: "64 hexadecimal characters.", example: "a".repeat(64) }));

export const RESEARCH: Record<string, Extension> = {
  "grant-shelf": {
    patch: {
      "My applications": {
        actions: [button("Remove", "/grantshelf/applications/{id}", { method: "DELETE", danger: true })],
      },
      "Search the shelf": {
        actions: [button("Ask to borrow", "/grantshelf/applications/{id}/loans", { fields: [choice("part", "Which part", ["aims_page", "full_text", "reviewer_summary"], { required: true }), area("message", "Message to the owner")] })],
      },
      "Loan requests to me": {
        actions: [button("Decline", "/grantshelf/loans/{id}/decline", { showIf: { key: "state", values: ["requested"] } }), button("Revoke", "/grantshelf/loans/{id}/revoke", { danger: true }), button("Who opened it", "/grantshelf/loans/{id}/access-log", { method: "GET", show: true })],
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
        ],
      },
      Inbox: { detail: [act("Suggest someone who may know", "Suggest", "/missingpiece/requests/{pid}/refer", [req(person("user_id", "Member"))])] },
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
        choice("size_bucket", "Size", ["small", "medium", "large", "very_large"], { required: true }), choice("access_terms", "Access terms", ["on_request", "open", "collaboration", "paid", "restricted"], { required: true }), choice("rights_status", "Who holds the rights", ["unclear", "group", "institution"]), tags("conditions", "Conditions"), check("share_conditions", "Show the conditions in searches"),
      ], { show: true, hint: "A card says what kind of data exists, never the data itself or who holds it." }),
      act("Remove a card", "Remove", "/datafinder/cards/{card_id}", [idInPath("card_id", "Card id")], { method: "DELETE" }),
      act("Ask a holder", "Send request", "/datafinder/hits/{hit_id}/request", [idInPath("hit_id", "Hit id from your search"), area("message", "Message")], { show: true }),
      act("Requests to my group", "Show requests", "/datafinder/groups/{group_id}/requests", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("Answer a request", "Decide", "/datafinder/requests/{request_id}/decide", [idInPath("request_id", "Request id"), check("reveal", "Reveal my group to the asker")]),
      act("Turn a request into an escrow deal", "Create deal", "/datafinder/requests/{request_id}/deal", [idInPath("request_id", "Request id"), req(text("title", "Title")), req(num("amount_minor", "Amount (cents)", { initial: "10000" })), choice("currency", "Currency", ["USD", "EUR", "GBP"])], { show: true }),
    ],
  },
};

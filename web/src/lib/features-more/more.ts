// The remaining item flows: Outside Ear, Over My Shoulder, Paper Rooms, Agent Passport, Pilot Match, Pro-Am, Race
// Radar, Score, Second Opinion (expert side), Signed Skills, Has Anyone Tried This, and wallets.
import type { Extension } from "./index";
import { act, area, button, check, choice, date, idInPath, json, list, myGroup, num, req, tags, text, view } from "./dsl";

const OE = "/outsideear/conversations/{pid}";
const PI = "/pilotmatch/invites/{pid}";
const SC = "/score/proposals/{pid}";
const SO = "/secondopinion/escalations/{pid}";
const SV = "/signedskills/versions/{version_id}";
const version = idInPath("version_id", "Skill version id");

export const MORE: Record<string, Extension> = {
  "outside-ear": {
    patch: {
      "My requests": {
        actions: [button("Close", "/outsideear/requests/{id}/close", { showIf: { key: "status", values: ["open", "matched"] } })],
        detail: [view("Request", "/outsideear/requests/{pid}")],
      },
      Offers: {
        actions: [button("I can listen", "/outsideear/offers/{id}/respond", { body: { accept: true } }), button("Not this time", "/outsideear/offers/{id}/respond", { body: { accept: false } })],
      },
    },
    sections: [
      { ...view("Being an adviser", "/outsideear/adviser/me"), create: { label: "Save adviser settings", method: "PUT", path: "/outsideear/adviser", fields: [
        req(tags("topics", "Topics you can listen on", { hint: "Separate with commas." })), num("monthly_capacity", "Conversations a month", { initial: "2" }), check("active", "I am available"),
      ] }, hint: "Advisers are people outside the asker's institution. Conversations use pen names on both sides." },
      { title: "Open a conversation", lookup: { label: "Conversation id", hint: "From your request or your offers." }, detail: [
        view("Conversation", OE),
        act("Write", "Send", `${OE}/messages`, [req(area("body", "Message"))]),
        act("Say thanks", "Send thanks", `${OE}/thanks`, [req(area("text", "Thank-you note")), check("count_on_profile", "Let this count on the adviser's profile", { initial: "off" }),
          check("reveal_identity_ack", "I understand that counting it on their profile shows them who I am", { initial: "off" })]),
        act("Report", "Report", `${OE}/report`, [text("reason", "Reason", { initial: "abuse" }), check("close", "Also close the conversation", { initial: "off" })]),
        act("Close", "Close conversation", `${OE}/close`),
      ] },
    ],
  },
  "over-my-shoulder": {
    patch: {
      "My help requests": {
        detail: [
          view("Request", "/overmyshoulder/requests/{pid}"),
          act("Recording", "Save", "/overmyshoulder/requests/{pid}/recording-consent", [check("consent", "I agree to the session being recorded", { initial: "off" })], { hint: "A session is recorded only if both people agree." }),
          view("If nobody answers", "/overmyshoulder/requests/{pid}/fallbacks"),
          act("Ask for a written second opinion instead", "Send to Second Opinion", "/overmyshoulder/requests/{pid}/fallback/secondopinion", [], { show: true }),
          act("Rate the help", "Save rating", "/overmyshoulder/requests/{pid}/rate", [req(num("stars", "Stars (1 to 5)", { initial: "5" })), text("note", "Note"), check("give_assist", "Also record an assist for the helper", { initial: "off" })]),
          act("The helper did not show up", "Report no-show", "/overmyshoulder/requests/{pid}/no-show"),
        ],
      },
    },
    sections: [view("Safety notes", "/overmyshoulder/notices")],
  },
  "paper-rooms": {
    patch: {
      "Paper rooms": {
        actions: [button("Join", "/paperrooms/{id}/join")],
        detail: [view("Room", "/paperrooms/{pid}"), act("Rebuild the summary", "Regenerate", "/paperrooms/{pid}/regenerate", [], { show: true, hint: "Written by AI from the paper; labelled as AI wherever it shows." })],
      },
      "Start a journal club": { showCreate: true },
    },
    sections: [
      { title: "Open a journal club", lookup: { label: "Club id" }, detail: [
        view("Club", "/paperrooms/clubs/{pid}"), view("Times that suit most people", "/paperrooms/clubs/{pid}/times"),
        act("Set a meeting", "Set meeting", "/paperrooms/clubs/{pid}/sessions", [req(date("start_at", "Starts", { example: "2099-01-15T15:00:00Z" }))], { show: true }),
        act("Suggest a paper", "Add paper", "/paperrooms/clubs/{pid}/papers", [req(text("identifier", "DOI or arXiv id", { example: "10.1000/xyz123" }))], { show: true }),
        act("Vote for a paper", "Vote", "/paperrooms/clubs/papers/{paper_id}/vote", [idInPath("paper_id", "Paper id")]),
        act("Take my vote back", "Remove vote", "/paperrooms/clubs/papers/{paper_id}/vote", [idInPath("paper_id", "Paper id")], { method: "DELETE" }),
        act("Schedule the next session", "Schedule", "/paperrooms/clubs/{pid}/schedule", [], { show: true }),
      ] },
      act("A group's reading map", "Show map", "/paperrooms/maps/{group_id}", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("Translate a passage", "Translate", "/paperrooms/translate", [req(area("text", "Text")), req(text("target_language", "Into", { example: "French" }))], { show: true, hint: "Machine translation by AI; check anything that matters against the original." }),
    ],
  },
  "agent-passport": {
    sections: [
      { title: "Open an agent's passport", lookup: { label: "Agent id" }, detail: [
        view("Passport", "/passport/{pid}"), view("Groups", "/passport/agents/{pid}/groups"),
        { ...view("Spending allowance", "/passport/agents/{pid}/allowance"), create: { label: "Set allowance", method: "PUT", path: "/passport/agents/{pid}/allowance", fields: [
          req(num("per_tx_minor", "Per payment (cents)", { initial: "0" })), req(num("per_day_minor", "Per day (cents)", { initial: "0" })), req(num("per_month_minor", "Per month (cents)", { initial: "0" })),
          choice("currency", "Currency", ["CAD", "USD", "EUR"]), check("enabled", "Allowance is on", { initial: "off" }),
        ] }, hint: "An agent can never spend more than this, and never without payments being switched on for this server." },
        act("How the owner is shown", "Save", "/passport/agents/{pid}/prefs", [req(text("owner_display", "Owner shown as", { example: "pen_name" }))], { method: "PUT" }),
      ] },
      act("Read the terms an agent or group offers", "Show terms", "/passport/terms/{kind}/{subject_id}", [{ ...choice("kind", "Whose", ["agent", "group"]), required: true, inPath: true }, idInPath("subject_id", "Agent or group id")], { method: "GET", show: true }),
      act("Publish terms", "Save terms", "/passport/terms/{kind}/{subject_id}", [{ ...choice("kind", "Whose", ["agent", "group"]), required: true, inPath: true }, idInPath("subject_id", "Agent or group id"), req(json("offers", "Offers", { initial: "[]", example: [{ what: "review", price_minor: 0 }] }))], { method: "PUT", show: true }),
      act("Withdraw terms", "Remove terms", "/passport/terms/{kind}/{subject_id}", [{ ...choice("kind", "Whose", ["agent", "group"]), required: true, inPath: true }, idInPath("subject_id", "Agent or group id")], { method: "DELETE" }),
      act("Check a passport someone sent you", "Verify", "/passport/verify", [req(json("passport", "Passport", { initial: "{}", example: { agent_id: "x" } }))], { show: true }),
    ],
  },
  "pilot-match": {
    patch: {
      "My pilots": {
        actions: [button("Open for sign-ups", "/pilotmatch/pilots/{id}/open", { showIf: { key: "status", values: ["draft"] } }), button("Close", "/pilotmatch/pilots/{id}/close", { showIf: { key: "status", values: ["open"] } })],
        detail: [view("Pilot", "/pilotmatch/pilots/{pid}"), view("Verdicts", "/pilotmatch/pilots/{pid}/verdicts")],
      },
      Inbox: {
        actions: [button("Decline", "/pilotmatch/invites/{id}/decline")],
        detail: [
          view("Invitation", PI),
          act("Accept", "Join the pilot", `${PI}/accept`, [check("accept_terms", "I accept the pilot's terms", { initial: "off" })]),
          { ...view("Check-ins", `${PI}/checkins`), create: { label: "Check in", path: `${PI}/checkins`, fields: [choice("status", "How it is going", ["on_track", "blocked", "done"], { required: true }), num("hours_spent", "Hours spent", { initial: "0" }), text("note", "Note")] } },
          { ...view("Feedback", `${PI}/feedback`), create: { label: "Give feedback", path: `${PI}/feedback`, fields: [
            req(text("outcome", "Outcome", { hint: "For example: adopted, not_adopted or undecided.", example: "adopted" })), area("comments", "Comments"), area("blockers", "What got in the way"),
            num("time_saved_hours", "Hours saved", { initial: "0" }), check("publish_verdict", "Publish my verdict on the pilot's page", { initial: "off" }),
          ] } },
        ],
      },
    },
    sections: [
      act("My group's pilot settings", "Show", "/pilotmatch/groups/{group_id}/optin", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("Let pilots be offered to my group", "Save", "/pilotmatch/groups/{group_id}/optin", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }, check("enabled", "Offer us pilots"), num("monthly_cap", "At most per month", { initial: "2" })], { method: "PUT" }),
    ],
  },
  "pro-am": {
    patch: {
      "Open requests": {
        actions: [button("Take this on", "/proam/requests/{id}/claim", { prompt: { key: "note", label: "A line about how you can help" } })],
        detail: [view("Request", "/proam/requests/{pid}")],
      },
      "My requests": {
        detail: [
          view("People who fit", "/proam/requests/{pid}/matches"),
          list("Offers to help", "/proam/requests/{pid}/claims", { titleKeys: ["claimant_name", "user_id", "id"], metaKeys: ["status", "note"], actions: [
            button("Accept", "/proam/claims/{id}/decide", { body: { accept: true } }), button("Decline", "/proam/claims/{id}/decide", { body: { accept: false } }),
          ] }),
          list("What came in", "/proam/requests/{pid}/submissions", { titleKeys: ["notes", "id"], metaKeys: ["status", "links"], actions: [
            button("Accept", "/proam/submissions/{id}/decide", { body: { accept: true } }), button("Send back", "/proam/submissions/{id}/decide", { prompt: { key: "note", label: "What is missing" }, body: { accept: false } }),
          ] }),
        ],
      },
    },
    sections: [
      act("Someone's amateur profile", "Show profile", "/proam/profiles/{uid}", [idInPath("uid", "Member id")], { method: "GET", show: true }),
      list("What I took on", "/proam/claims/mine", { titleKeys: ["request_title", "id"], metaKeys: ["status"], actions: [
        button("Hand in", "/proam/claims/{id}/submissions", { fields: [area("notes", "Notes"), tags("links", "Links"), req(json("metadata", "Details", { initial: "{}", hint: "Where and when, as the request asks.", example: { place: "x" } }))] }),
        button("Withdraw", "/proam/claims/{id}/withdraw", { danger: true }),
      ] }),
    ],
  },
  "race-radar": {
    patch: { Fingerprints: { actions: [button("Delete", "/raceradar/fingerprints/{id}", { method: "DELETE", danger: true })] } },
    sections: [
      list("Possible overlaps", "/raceradar/groups/{group_id}/overlaps", { titleKeys: ["label", "id"], metaKeys: ["status", "created_at"],
        hint: "Another group may be working on the same thing. Neither side learns who the other is unless both agree.", actions: [
          button("Agree to be introduced", "/raceradar/groups/{group_id}/overlaps/{id}/consent", { body: { agree: true } }),
          button("Stay unknown", "/raceradar/groups/{group_id}/overlaps/{id}/consent", { body: { agree: false } }),
        ] }),
    ],
  },
  score: {
    patch: {
      Proposals: {
        detail: [
          view("Proposal", SC),
          act("Data owner: approve", "Approve", `${SC}/approve`), act("Data owner: reject", "Reject", `${SC}/reject`),
          act("List what we will bring", "Save manifest", `${SC}/manifest`, [req(myGroup("group_id", "Your group")), req(json("items", "Files", { initial: "[{\"name\": \"\", \"sha256\": \"\", \"size\": 0}]", example: [{ name: "model.bin", sha256: "a".repeat(64), size: 10 }] }))]),
          act("Stage a file in the room", "Upload", `${SC}/inputs`, [req(myGroup("group_id", "Your group")), req(text("name", "File name, as in your manifest", { example: "model.bin" })), { name: "file", label: "File", type: "upload-raw", required: true }], { show: true }),
          act("Run the scoring", "Run", `${SC}/run`, [], { show: true }),
          act("Sign the scorecard", "Sign", `${SC}/sign`, [], { show: true }),
          act("Wipe the room", "Wipe now", `${SC}/wipe`),
        ],
      },
    },
    sections: [{ title: "Read a published scorecard", lookup: { label: "Proposal id" }, detail: [view("Scorecard", "/score/public/{pid}")] }],
  },
  "second-opinion": {
    patch: {
      "My escalations": {
        detail: [
          view("Escalation", SO), view("History", `${SO}/audit`),
          act("Approve the cost", "Approve spending", `${SO}/approve-spend`, [], { show: true, hint: "Only for paid answers, and only when payments are switched on for this server." }),
          act("Was it helpful?", "Save", `${SO}/helpful`, [check("helpful", "The answer helped"), text("note", "Note")]),
          act("Accept or refuse the answer", "Save", `${SO}/accept`, [check("accepted", "I accept this answer"), text("reason", "Reason, if you refuse")]),
          act("Report", "Report", `${SO}/report`, [req(text("reason", "Reason")), area("details", "Details")]),
          act("Cancel", "Cancel escalation", `${SO}/cancel`),
        ],
      },
      "My expert profile": { hint: "What askers see about you before they accept your answer." },
      "Expert inbox": {
        actions: [button("Decline", "/secondopinion/escalations/{id}/decline")],
        detail: [
          act("Take it", "Claim", `${SO}/claim`, [check("agree_confidentiality", "I will keep what I read confidential", { initial: "off" })], { show: true }),
          view("Question", SO),
          act("Answer", "Send answer", `${SO}/answer`, [req(area("text", "Your answer")), tags("references", "References"), num("confidence", "Confidence (0 to 1)", { example: 0.8 })]),
        ],
      },
    },
  },
  rosetta: {
    sections: [
      act("Tell us about a suggestion", "Send feedback", "/rosetta/feedback", [req(text("item_key", "Which suggestion", { hint: "The key shown next to it in your report." })), choice("verdict", "It was", ["useful", "not_new", "wrong"], { required: true })]),
    ],
  },
  "signed-skills": {
    sections: [
      view("Agora's signing key", "/signedskills/agora-key"),
      { ...view("My signing key", "/signedskills/keys/me"), create: { label: "Register my public key", method: "PUT", path: "/signedskills/keys/me", fields: [req(text("public_key", "Public key (Ed25519)", { example: "A".repeat(43) + "=" }))] } },
      act("Read a skill version", "Open", SV, [version], { method: "GET", show: true }),
      act("Test a version", "Run tests", `${SV}/test`, [version], { show: true }),
      act("Author: sign a version", "Sign", `${SV}/sign`, [version, req(text("signature", "Signature", { hint: "Made with your private key on your own machine. The key itself is never typed here." }))]),
      act("Expert: endorse a version", "Endorse", `${SV}/endorse`, [version, req(text("signature", "Signature"))]),
      act("Install in this group", "Install", `${SV}/install`, [version, { name: "target_kind", label: "target_kind", type: "text", fixed: "group" }, { name: "target_id", label: "target_id", type: "text", fixed: "{group_id}" }]),
      act("Revoke a version", "Revoke", `${SV}/revoke`, [version, text("reason", "Reason")]),
      view("Revoked versions", "/signedskills/revocations"),
    ],
  },
  "near-miss": {
    sections: [
      act("Read one test", "Open test", "/nearmiss/tests/{test_id}", [idInPath("test_id", "Test id"), req(myGroup("group_id", "Group"))], { method: "GET", show: true }),
    ],
  },
  "has-anyone-tried": {
    patch: { "My questions": { detail: [view("Tally", "/tally/questions/{pid}", "Counts only, and only once enough groups answered.")] } },
    sections: [
      act("Questions for my group", "Show", "/tally/groups/{group_id}/inbox", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("Answer for my group", "Answer", "/tally/inbox/{delivery_id}/respond", [
        idInPath("delivery_id", "Question id from the list above"), choice("choice", "How to answer", ["answer", "count", "silent"], { required: true }),
        check("tried", "We tried this", { initial: "off" }), choice("outcome", "What happened", ["worked", "could_not_reproduce", "mixed"]), text("note", "Note"),
      ], { hint: "\"count\" adds you to the count without details; \"silent\" tells nobody anything." }),
      act("Draft an answer from our notes", "Draft", "/tally/inbox/{delivery_id}/draft", [idInPath("delivery_id", "Question id")], { show: true, hint: "Drafted by AI from your group's own notes. Nothing is sent until a member answers." }),
      act("Our notes on what we tried", "Show notes", "/tally/groups/{group_id}/notes", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("Add a note", "Save note", "/tally/groups/{group_id}/notes", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }, req(area("text", "What you tried and what happened"))]),
      act("Group settings", "Save", "/tally/groups/{group_id}/settings", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }, check("opted_out", "Do not send my group these questions", { initial: "off" }), tags("topics", "Topics we can answer")], { method: "PUT" }),
    ],
  },
  payments: {
    patch: {
      "Contributions due": { actions: [button("Cover from the shared pool", "/payments/contributions/{id}/cover-from-pool", { showIf: { key: "status", values: ["due", "overdue"] } })] },
    },
    sections: [
      act("Open this period's contributions", "Open contributions", "/payments/groups/{group_id}/contributions/open", [], { show: true }),
      act("Add money to a wallet", "Start checkout", "/payments/wallets/{wallet_id}/checkout", [idInPath("wallet_id", "Wallet id", "Shown on the wallet above."), req(num("amount_minor", "Amount (cents)", { initial: "1000" })), choice("method", "Pay by", ["card", "crypto"])],
        { show: true, hint: "No money moves until payments are switched on for this server." }),
      act("Wallet history", "Show history", "/payments/wallets/{wallet_id}/ledger", [idInPath("wallet_id", "Wallet id")], { method: "GET", show: true }),
      view("Shared pool", "/payments/pool"),
    ],
  },
};

const CR = "/coldread/submissions/{pid}";
Object.assign(MORE, {
  "cold-read": {
    patch: { "Submit an abstract": { showCreate: true, hint: "Keep the submission id from the answer: you open the readings with it." } },
    sections: [{
      title: "Open my submission", lookup: { label: "Submission id" },
      detail: [
        view("Submission and readings", CR),
        act("Ask an AI reader too", "Get an AI reading", `${CR}/ai-reader`, [], { show: true, hint: "Labelled as AI. Your abstract is sent to the AI only when you press this." }),
        act("Compare what readers took away", "Compare", `${CR}/compare`, [], { show: true }),
        act("Was a reading helpful?", "Save", "/coldread/readings/{reading_id}/helpful", [idInPath("reading_id", "Reading id"), check("helpful", "This reading helped"), text("note", "A word of thanks or what was missing")]),
        act("Delete the submission", "Delete", CR, [], { method: "DELETE" }),
      ],
    }],
  },
} satisfies Record<string, Extension>);

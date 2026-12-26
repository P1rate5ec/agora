// The remaining item flows: Paper Rooms, Agent Passport, Pilot Match, Pro-Am, Race
// Radar, Score, Second Opinion (expert side), Has Anyone Tried This, and wallets.
import type { Extension } from "./index";
import { act, area, button, check, choice, idInPath, list, myGroup, num, req, tags, text, view } from "./dsl";

const PI = "/pilotmatch/invites/{pid}";
const SO = "/secondopinion/escalations/{pid}";

export const MORE: Record<string, Extension> = {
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
        view("Club", "/paperrooms/clubs/{pid}"),
        act("Suggest a paper", "Add paper", "/paperrooms/clubs/{pid}/papers", [req(text("identifier", "DOI or arXiv id", { example: "10.1000/xyz123" }))], { show: true }),
        act("Vote for a paper", "Vote", "/paperrooms/clubs/papers/{paper_id}/vote", [idInPath("paper_id", "Paper id")]),
        act("Take my vote back", "Remove vote", "/paperrooms/clubs/papers/{paper_id}/vote", [idInPath("paper_id", "Paper id")], { method: "DELETE" }),
        act("Schedule the next session", "Schedule", "/paperrooms/clubs/{pid}/schedule", [], { show: true }),
      ] },
      act("A group's reading map", "Show map", "/paperrooms/maps/{group_id}", [{ ...myGroup("group_id", "Group"), required: true, inPath: true }], { method: "GET", show: true }),
      act("Translate a passage", "Translate", "/paperrooms/translate", [req(area("text", "Text")), req(text("target_language", "Into", { example: "French" }))], { show: true, hint: "Machine translation by AI; check anything that matters against the original." }),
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
  "near-miss": {
    sections: [
      act("Read one test", "Open test", "/nearmiss/tests/{test_id}", [idInPath("test_id", "Test id"), req(myGroup("group_id", "Group"))], { method: "GET", show: true }),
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

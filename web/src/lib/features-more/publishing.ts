// Publishing: the manuscript page (versions, authors, checks, review round, preprint, badges), the reviewer's side of
// an invitation, and community journals. Routes: services/agora/modules/publishing/router.py.
import type { Extension } from "./index";
import { act, area, button, check, choice, idInPath, list, num, person, req, tags, text, view } from "./dsl";
import type { Field } from "../features";

const M = "/publishing/manuscripts/{pid}";
const LICENSES = ["CC-BY-4.0", "CC0-1.0", "CC-BY-SA-4.0", "CC-BY-NC-4.0"];
const content = (label: string): Field => req(area("content", label, { hint: "Markdown or LaTeX, as chosen when the manuscript was created." }));

export const PUBLISHING: Record<string, Extension> = {
  publishing: {
    notices: [
      "Deposits to outside archives only happen when this server is connected to them. Sending works to ORCID is not available yet.",
    ],
    patch: {
      "This group's manuscripts": {
        hint: "Open a manuscript to write versions, confirm authors, run checks, invite reviewers and post a preprint.",
        create: { label: "New manuscript", path: "/publishing/manuscripts", fields: [
          { name: "group_id", label: "Group", type: "text", fixed: "{group_id}" },
          req(text("title", "Title")),
          area("abstract", "Abstract"),
          area("content", "Text", { hint: "You can leave this empty and add a version later." }),
          choice("format", "Format", ["markdown", "latex"]),
          choice("license", "Licence", LICENSES),
          tags("keywords", "Keywords", { hint: "Separate with commas." }),
          tags("funding", "Funding", { hint: "One funder or grant per comma." }),
          tags("references", "References", { hint: "DOIs, separated by commas." }),
        ] },
        detail: [
          { ...view("Manuscript", `${M}?content=true`), create: { label: "Edit details", method: "PATCH", path: M, fields: [
            text("title", "Title"), area("abstract", "Abstract"), choice("license", "Licence", LICENSES, { example: "CC0-1.0" }),
            tags("keywords", "Keywords"), tags("funding", "Funding"), tags("references", "References"),
          ] } },
          act("New version", "Save new version", `${M}/versions`, [content("Text"), text("note", "What changed")]),
          act("Figures", "Upload figure", `${M}/figures`, [{ name: "file", label: "Image file", type: "upload", required: true }],
            { show: true, hint: "The answer shows the address to use for the figure in your text." }),
          act("Authors from the ledger", "Update author list", `${M}/authors/sync`, [],
            { show: true, hint: "Builds the author list and roles from the group's contribution ledger." }),
          act("Confirm my authorship", "I confirm I am an author", `${M}/authors/confirm`,
            [check("orcid_consent", "Also list this work on my ORCID record when that becomes available", { initial: "off" })]),
          view("Integrity report", `${M}/integrity`, "Similarity, citation and image checks. Every author can read it."),
          act("Ready for review", "Mark as ready", `${M}/ready`, [], { hint: "Needs every author's confirmation." }),
          list("Suggested reviewers", `${M}/reviewers/suggest?limit=10`, { titleKeys: ["display_name", "name", "user_id"], metaKeys: ["why", "score", "conflict"],
            hint: "People with matching expertise and no recorded conflict of interest. Inviting is always your decision." }),
          { ...list("Review invitations", `${M}/invitations`, { titleKeys: ["reviewer_name", "alias", "reviewer_id"], metaKeys: ["status", "due_at"] }),
            create: { label: "Invite a reviewer", path: `${M}/invitations`, fields: [
              req(person("reviewer_id", "Reviewer")), text("why", "Why this reviewer"), num("due_days", "Days to review", { initial: "21" }),
            ] } },
          list("Reviews", `${M}/reviews`, { titleKeys: ["recommendation", "alias"], metaKeys: ["reviewer_name", "alias", "signed", "summary"],
            actions: [button("Reply to this review", "/publishing/reviews/{id}/responses", { prompt: { key: "text", label: "Your reply" } })] }),
          act("Close the review round", "Close round", `${M}/close-round`),
          act("Revision", "Submit revision", `${M}/revision`, [content("Revised text"), text("note", "Summary of changes")]),
          act("Preprint", "Post preprint", `${M}/preprint`, [
            choice("target", "Archive", ["zenodo", "arxiv", "biorxiv", "medrxiv"]),
            check("post_to_feed", "Announce it on my feed"),
          ], { show: true, hint: "Zenodo deposits are made by this server when it is connected. For the other archives you get a package to submit yourself, then record the identifier below." }),
          act("Record an outside deposit", "Save identifier", `${M}/deposits/{dep_id}/confirm`, [
            idInPath("dep_id", "Deposit id", "Shown in the answer when you posted the preprint."),
            req(text("identifier", "Identifier the archive gave you", { hint: "For example an arXiv id or a DOI." })),
          ]),
          { ...view("Open-science badges", `${M}/badges`), create: { label: "Claim a badge", path: `${M}/badges/open`, fields: [
            choice("kind", "Badge", ["open_data", "open_code"], { required: true }),
            req(text("url", "Where the data or code is", { example: "https://example.org/data" })),
            text("sha256", "SHA-256 of the archive (optional)"),
            text("ip_record_id", "IP registry record (optional)", { hint: "A public dataset or code record you own, under an open licence." }),
          ] } },
        ],
      },
      "Review invitations": {
        hint: "Invitations to review someone else's manuscript. You see the manuscript after you accept.",
        actions: [
          button("Accept", "/publishing/invitations/{id}/respond", { body: { accept: true }, showIf: { key: "status", values: ["invited"] } }),
          button("Accept, stay anonymous", "/publishing/invitations/{id}/respond", { body: { accept: true, anonymous: true }, showIf: { key: "status", values: ["invited"] } }),
          button("Decline", "/publishing/invitations/{id}/respond", { body: { accept: false }, showIf: { key: "status", values: ["invited"] } }),
        ],
        detail: [
          view("Manuscript to review", "/publishing/invitations/{pid}/manuscript", "Available once you have accepted."),
          act("My review", "Submit review", "/publishing/invitations/{pid}/review", [
            choice("recommendation", "Recommendation", ["accept", "minor", "major", "reject"], { required: true }),
            area("summary", "Summary"), area("strengths", "Strengths"), area("weaknesses", "Weaknesses"), area("comments", "Comments to the authors"),
            check("signed", "Sign the review with my name"),
            check("orcid_credit", "Credit this review on my ORCID record when that becomes available", { initial: "off" }),
          ]),
        ],
      },
    },
    sections: [
      act("Start a community journal", "Create journal", "/publishing/journals", [req(text("name", "Journal name")), req(text("field", "Field"))],
        { show: true, hint: "A journal stays a draft until an editorial board has written its policies and it has a real ISSN. Keep the journal id from the answer." }),
      {
        title: "Open a journal", lookup: { label: "Journal id", hint: "The id is shown when a journal is created; board members can share it." },
        detail: [
          view("Journal", "/publishing/journals/{pid}"),
          act("Editorial board", "Add board member", "/publishing/journals/{pid}/board", [
            req(person("user_id", "Member")), choice("role", "Role", ["editor_in_chief", "handling_editor", "board_member"], { required: true }),
          ]),
          act("Activate", "Activate journal", "/publishing/journals/{pid}/activate", [text("issn", "ISSN", { example: "2049-3630" })],
            { hint: "Refused while the policies or the ISSN are still placeholders." }),
          act("Select a manuscript", "Select for this journal", "/publishing/journals/{pid}/submissions", [req(text("manuscript_id", "Manuscript id"))], { show: true }),
          act("Authors' consent", "I consent to publication here", "/publishing/journals/{pid}/submissions/{sid}/consent", [idInPath("sid", "Submission id")]),
          act("Editorial decision", "Record decision", "/publishing/journals/{pid}/submissions/{sid}/decision", [
            idInPath("sid", "Submission id"), choice("decision", "Decision", ["accept", "reject", "revise"], { required: true }), req(area("reasoning", "Reasoning")),
          ]),
          act("Publish", "Publish in this journal", "/publishing/journals/{pid}/submissions/{sid}/publish", [idInPath("sid", "Submission id")], { show: true }),
        ],
      },
    ],
  },
};

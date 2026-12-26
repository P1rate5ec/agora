import type { PublicPaper } from "@/lib/api/publishing";

/** The one public paper of mock mode (/paper/demo). Fictional. */
export const MOCK_PAPER: PublicPaper = {
  id: "demo", title: "Priors that survive a second look", abstract: "How to choose a prior you can defend when a colleague asks why.", keywords: ["statistics"], license: "CC-BY-4.0", format: "markdown",
  doi: "10.5072/zenodo.1007", is_test: true, withdrawn: false, withdrawn_reason: "", authors: [{ name: "Ada Okafor", roles: [] }], references: ["Okafor A. (2023) Bayesian calibration of plankton models."], funding: [],
  content: "# Why priors fail\n\nA prior is a *claim*. State it **before** the data.\n\n- Say where it comes from.\n- Show what happens with another one.",
  versions: [{ number: 1, doi: "10.5072/zenodo.1007", is_test: true, date: "2026-12-10" }],
  reviews: [{ id: "r1", round: 1, recommendation: "minor", signed: false, reviewer: "Reviewer 1", date: "2026-12-18", doi: "10.5072/agora.review.r1", doi_status: "test", is_test: true, summary: "Practical and short.", strengths: "Clear examples.", weaknesses: "", comments: "",
    responses: [{ author_name: "Ada Okafor", text: "Thank you, we added a second example.", date: "2026-12-19" }] }],
  articles: [{ id: "a1", journal: "Open Ocean Notes", issn: "2049-3630", doi: "10.5072/agora.article.a1", doi_status: "test", is_test: true, date: "2026-12-22" }],
  statement: "Posting a preprint is open publication, not a patent, not legal advice, not a peer-review guarantee.",
};

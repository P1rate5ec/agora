// Everything members write for others can be reported from a screen. The list is the server's (reportable.json, kept
// current by services/tests/moderation/test_reportable_web.py); a new entry fails here until a screen offers
// <ReportContent surface="…"/>, or OWN / WITH below says which control covers it.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { expect, it } from "vitest";
import surfaces from "./fixtures/reportable.json";

const SRC = join(process.cwd(), "src");
const C = "components";
/** The feature's own report button: file and the call in it. */
const OWN: Record<string, [string, string]> = {
  "anomaly:entry": [`${C}/anomaly/MatchView.tsx`, "anomaly.report("],
  "byoagent:agent": [`${C}/groups/GroupMembers.tsx`, 'surface="agents:agent" agent'],
  "business:org": [`${C}/business/OrgDetail.tsx`, "business.report("],
  "coldread:reading": [`${C}/coldread/ReadingCard.tsx`, "coldread.reportReading("],
  "coldread:submission": [`${C}/coldread/Reader.tsx`, "coldread.reportAbstract("],
  "folklore:statement": [`${C}/folklore/BrowseEntries.tsx`, "folklore.report("],
  "frontdesk:desk": ["app/desk/[slug]/ReportDesk.tsx", "<ReportReasonForm"],
  "frontdesk:question": [`${C}/frontdesk/QuestionCard.tsx`, "frontdesk.reportAsker("],
  "ideamarket:idea": [`${C}/ideamarket/IdeaView.tsx`, "ideaMarket.report("],
  "labrefs:thread": [`${C}/labrefs/ConversationPage.tsx`, "labrefs.report("],
  "lookthenpay:listing": [`${C}/lookthenpay/ListingView.tsx`, "<ReportButton"],
  "nearmiss:test": [`${C}/nearmiss/TestsTab.tsx`, "nearmiss.flag("],
  "profile:profile": [`${C}/profile/ProfileActions.tsx`, "<BlockReport"],
  "questions:question": [`${C}/questions/QuestionSheets.tsx`, "questions.report("],
  "questions:post": [`${C}/questions/QuestionSheets.tsx`, "questions.reportPost("],
  "secondopinion:question": [`${C}/secondopinion/Detail.tsx`, "secondopinion.report("],
  "surveys:survey": [`${C}/surveys/TakeSurvey.tsx`, "surveys.report("],
  "surveys:comment": [`${C}/surveys/Discussion.tsx`, "surveys.reportComment("],
  "tally:question": [`${C}/collab/has-anyone-tried/GroupInbox.tsx`, "<ReportForm"],
  "tickles:canon": [`${C}/tickles/Canon.tsx`, '<Report target="canon"'],
  "tickles:evidence": [`${C}/tickles/Reality.tsx`, '<Report target="evidence"'],
  "tickles:proposal": [`${C}/tickles/ProposalCard.tsx`, '<Report target="proposal"'],
  "tickles:tickle": [`${C}/tickles/TickleDetail.tsx`, '<Report target="tickle"'],
};
/** Shown only inside something else that has a control (`within` in the server's list): staff see each part under the
 * whole and can point the report at it. The pen name is only seen in a conversation, which can be reported. */
const WITH: Record<string, string> = { "profile:pen_name": "labrefs:thread",
  ...Object.fromEntries(Object.entries(surfaces as Record<string, { within?: string }>).flatMap(([ref, s]) => (s.within ? [[ref, s.within]] : []))) };
/** No screen of the web app shows it to anybody but its author. Two exceptions, on purpose: `surveys:answer` (written answers
 * are listed word for word without an id, because an id would tie one person's answers together) and `questions:ban`
 * (told to the banned person in a notice). */
const NOT_ON_SCREEN = ["bots:skill", "bots:swap", "byoagent:exchange", "feed:dead_end",
  "passport:terms", "passport:test", "questions:ban", "raceradar:watch", "reputation:award", "requests:rating",
  "surveys:answer", "workspaces:export"];

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? (/^(__tests__|mock)$/.test(f) ? [] : files(p)) : /\.tsx?$/.test(f) && !/\.test\./.test(f) ? [p] : [];
  });
}
const all = files(SRC).map((p) => ({ path: relative(SRC, p).replace(/\\/g, "/"), text: readFileSync(p, "utf8") }));
const direct = (ref: string) => all.some((f) => new RegExp(`(surface[=:] ?|report: )"${ref}"`).test(f.text));

it.each(Object.keys(surfaces))("%s can be reported from a screen", (ref) => {
  if (direct(ref) || NOT_ON_SCREEN.includes(ref)) return;
  const at = WITH[ref] ?? ref;
  const own = OWN[at];
  if (own) expect(all.find((f) => f.path === own[0])?.text ?? "", own[0]).toContain(own[1]);
  else expect(direct(at), `${ref}: place <ReportContent surface="${at}" …/>`).toBe(true);
});

it("names nothing the server does not know", () => {
  const used = all.flatMap((f) => [...f.text.matchAll(/(?:surface[=:] ?|report: )"([a-z]+:[a-z_]+)"/g)].map((m) => m[1]!));
  for (const ref of [...used, ...Object.keys(OWN), ...Object.keys(WITH), ...Object.values(WITH), ...NOT_ON_SCREEN]) expect(Object.keys(surfaces), ref).toContain(ref);
});

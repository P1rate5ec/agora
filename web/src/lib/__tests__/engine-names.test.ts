// What members read. No names of the engines behind chat, the feed, video or sign-in; no promise of things that do not
// exist; no claim about safety, privacy or matching that nobody can prove; no words for programmers; no blame.
// Comments and identifiers are fine; the licence list must name the engines.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import ts from "typescript";
import { expect, it } from "vitest";

const SRC = join(process.cwd(), "src");
const NAMES = /\b(Zulip|Mastodon|Jitsi|Keycloak)\b/;
const EXEMPT = /(__tests__|\.test\.tsx?$|^lib\/api\/mock\/|^content\/legal\/licences\.ts$)/;
const PROMISES = /\b(coming soon|stay tuned|work in progress|under construction|not implemented|lorem ipsum|TODO|TBD)\b/i;
const CLAIMS = /\b(100 ?% (secure|safe|private|anonymous|accurate)|completely (secure|safe|anonymous|private)|unhackable|unbreakable|military[- ]grade|bank[- ]grade|guaranteed (safe|secure|private|match\w*)|impossible to (hack|trace|leak)|(your )?perfect match|risk[- ]free|the most secure|the safest)\b/i;
const PROGRAMMER = /\b(payload|webhook|endpoint|enum|UUID|boolean|undefined|NaN|stack trace|null pointer|HTTP \d{3}|snake_case|minor units|basis points|(user|group|member|item)_id)\b/;
const BLAME = /\b(you (did|entered|typed) (it |this )?wrong|your (fault|mistake)|illegal (value|input|character)|you failed to|invalid user|bad request)\b/i;
/** Sentences that need such a word: a file format's own rule, a team's own record. */
const NEEDED = [/^Empty cells, NA, NaN, null/];
/** The policy's blanks for the lawyer. They have to be filled in before launch; that is not a wording fault. */
const LAWYERS_BLANKS = /^content\/legal\/privacy\.ts: /;

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? files(p) : /\.tsx?$/.test(f) ? [p] : [];
  });
}

function shownText(path: string, sentences = false): string[] {
  const source = readFileSync(path, "utf8");
  if (!NAMES.test(source)) return []; // nothing to find, so nothing to parse (parsing every file took over 5 seconds)
  const out: string[] = [];
  const visit = (n: ts.Node) => {
    if (ts.isStringLiteralLike(n) || ts.isJsxText(n) || ts.isTemplateHead(n) || ts.isTemplateMiddle(n) || ts.isTemplateTail(n)) out.push(n.text);
    ts.forEachChild(n, visit);
  };
  visit(ts.createSourceFile(path, source, ts.ScriptTarget.Latest, true));
  // A sentence starts with a capital and has a space: field names, class names and paths in the code are not read by anybody.
  return sentences ? out.map((t) => t.trim()).filter((t) => /^[A-Z“"…].*\s/s.test(t) && !/[{};]\s*\S*[=(]|=>/.test(t)) : out;
}

const shown = files(SRC).filter((p) => !EXEMPT.test(relative(SRC, p).replace(/\\/g, "/")));
const saying = (rule: RegExp, sentences = false) => shown.flatMap((p) => shownText(p, sentences).filter((t) => rule.test(t) && !NEEDED.some((n) => n.test(t.trim())))
  .map((t) => `${relative(SRC, p).replace(/\\/g, "/")}: ${t.trim().slice(0, 80)}`));

it("no member-facing string names an engine", () => {
  expect(saying(NAMES)).toEqual([]);
});

it("promises nothing that is not there", () => {
  expect(saying(PROMISES, true).filter((f) => !LAWYERS_BLANKS.test(f))).toEqual([]);
});

it("claims nothing about safety, privacy or matching that nobody can prove", () => {
  expect(saying(CLAIMS)).toEqual([]);
});

it("speaks plain English: no programmer's words, no blame", () => {
  expect([...saying(PROGRAMMER, true), ...saying(BLAME, true)]).toEqual([]);
});

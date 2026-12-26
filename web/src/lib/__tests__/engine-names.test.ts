// Members never see the names of the engines behind chat, the feed, video or sign-in. Comments and identifiers are
// fine; the licence list must name them.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import ts from "typescript";
import { expect, it } from "vitest";

const SRC = join(process.cwd(), "src");
const NAMES = /\b(Zulip|Mastodon|Jitsi|Keycloak)\b/;
const EXEMPT = /(__tests__|\.test\.tsx?$|^lib\/api\/mock\/|^content\/legal\/licences\.ts$)/;

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? files(p) : /\.tsx?$/.test(f) ? [p] : [];
  });
}

function shownText(path: string): string[] {
  const source = readFileSync(path, "utf8");
  if (!NAMES.test(source)) return []; // nothing to find, so nothing to parse (parsing every file took over 5 seconds)
  const out: string[] = [];
  const visit = (n: ts.Node) => {
    if (ts.isStringLiteralLike(n) || ts.isJsxText(n) || ts.isTemplateHead(n) || ts.isTemplateMiddle(n) || ts.isTemplateTail(n)) out.push(n.text);
    ts.forEachChild(n, visit);
  };
  visit(ts.createSourceFile(path, source, ts.ScriptTarget.Latest, true));
  return out;
}

it("no member-facing string names an engine", () => {
  const found = files(SRC).filter((p) => !EXEMPT.test(relative(SRC, p).replace(/\\/g, "/")))
    .flatMap((p) => shownText(p).filter((t) => NAMES.test(t)).map((t) => `${relative(SRC, p)}: ${t.trim().slice(0, 80)}`));
  expect(found).toEqual([]);
});

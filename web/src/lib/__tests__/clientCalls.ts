/** Finds every call the app makes to the Agora API by reading its source: `http.get(...)`, `request("GET", ...)`,
 * `upload(...)` and the small per-file wrappers. A path part that is only known at run time becomes `{}`. */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import ts from "typescript";

export interface ClientCall { file: string; line: number; method: string; path: string }
const VERBS: Record<string, string> = { get: "GET", post: "POST", put: "PUT", patch: "PATCH", del: "DELETE", upload: "POST" };
const SKIP = /(__tests__|\.test\.tsx?$|^lib\/api\/(mock\/|http\.ts$|tools\.ts$|mastodon\.ts$)|^components\/Feature(Screen|Parts)\.tsx$)/;
const HOLE = "{}";

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((f) => {
    const p = join(dir, f);
    return statSync(p).isDirectory() ? files(p) : /\.tsx?$/.test(f) ? [p] : [];
  });
}

interface Def { e: ts.Expression; env: Env }
type Env = Map<string, Def>;

/** The strings an expression can be: literals, templates, `+`, `a ? b : c`, and the file's own constants and path
 * helpers, called with these arguments. */
function strings(e: ts.Expression, env: Env, depth = 0): string[] {
  const go = (x: ts.Expression, at = env) => strings(x, at, depth + 1);
  const pairs = (a: string[], b: string[]) => a.flatMap((x) => b.map((y) => x + y));
  if (depth > 12) return [HOLE];
  if (ts.isStringLiteralLike(e)) return [e.text];
  if (ts.isParenthesizedExpression(e) || ts.isAsExpression(e) || ts.isNonNullExpression(e)) return go(e.expression);
  if (ts.isTemplateExpression(e)) return e.templateSpans.reduce((acc, s) => pairs(pairs(acc, go(s.expression)), [s.literal.text]), [e.head.text]);
  if (ts.isConditionalExpression(e)) return [...go(e.whenTrue), ...go(e.whenFalse)];
  if (ts.isBinaryExpression(e) && e.operatorToken.kind === ts.SyntaxKind.PlusToken) return pairs(go(e.left), go(e.right));
  if (ts.isIdentifier(e)) {
    const d = env.get(e.text);
    return d && !ts.isArrowFunction(d.e) ? go(d.e, d.env) : [HOLE];
  }
  const d = ts.isCallExpression(e) && ts.isIdentifier(e.expression) ? env.get(e.expression.text) : undefined;
  if (!d || !ts.isCallExpression(e) || !ts.isArrowFunction(d.e) || ts.isBlock(d.e.body)) return [HOLE];
  const inner: Env = new Map(d.env);
  d.e.parameters.forEach((p, i) => {
    if (!ts.isIdentifier(p.name)) return;
    const given = e.arguments[i];
    if (given) inner.set(p.name.text, { e: given, env });
    else if (p.initializer) inner.set(p.name.text, { e: p.initializer, env: d.env });
    else inner.delete(p.name.text);
  });
  return go(d.e.body, inner);
}

export function clientCalls(src: string): ClientCall[] {
  const out: ClientCall[] = [];
  for (const p of files(src)) {
    const file = relative(src, p).replace(/\\/g, "/");
    const text = readFileSync(p, "utf8");
    if (SKIP.test(file) || !/\b(http|request|upload)\b/.test(text)) continue;
    const tree = ts.createSourceFile(p, text, ts.ScriptTarget.Latest, true);
    const defs: Env = new Map();
    // The file's own get()/put() that call nothing of the API (a key store on this device) are no requests.
    const local = new Set(tree.statements.filter(ts.isFunctionDeclaration).filter((f) => !/\b(http|request|upload)\b/.test(f.getText(tree))).map((f) => f.name?.text));
    for (const s of tree.statements) {
      if (ts.isVariableStatement(s)) for (const d of s.declarationList.declarations) if (ts.isIdentifier(d.name) && d.initializer) defs.set(d.name.text, { e: d.initializer, env: defs });
    }
    const visit = (n: ts.Node) => {
      ts.forEachChild(n, visit);
      if (!ts.isCallExpression(n)) return;
      const c = n.expression;
      let method: string | undefined, arg: ts.Expression | undefined;
      if (ts.isPropertyAccessExpression(c) && ts.isIdentifier(c.expression) && c.expression.text === "http") [method, arg] = [VERBS[c.name.text], n.arguments[0]];
      else if (ts.isIdentifier(c) && c.text === "request" && n.arguments.length > 1 && ts.isStringLiteralLike(n.arguments[0]!)) [method, arg] = [n.arguments[0].text, n.arguments[1]];
      else if (ts.isIdentifier(c) && VERBS[c.text] && !local.has(c.text)) [method, arg] = [VERBS[c.text], n.arguments[0]];
      if (!method || !arg) return;
      const line = tree.getLineAndCharacterOfPosition(n.getStart()).line + 1;
      for (const path of new Set(strings(arg, defs).map((x) => x.split("?")[0]!))) out.push({ file, line, method, path });
    };
    visit(tree);
  }
  return out;
}

/** The API route a call goes to: the pattern with the most literal parts wins, like the server. */
export function routeOf(paths: Record<string, Record<string, unknown>>, call: Pick<ClientCall, "method" | "path">): string | null {
  const want = `/v1${call.path}`.split("/");
  let best: { key: string; literal: number } | null = null;
  for (const [key, ops] of Object.entries(paths)) {
    if (!ops[call.method.toLowerCase()]) continue;
    const have = key.split("/");
    if (have.length !== want.length || !have.every((seg, i) => seg === want[i] || seg.startsWith("{") || want[i]!.includes(HOLE))) continue;
    const literal = have.filter((seg, i) => seg === want[i]).length;
    if (!best || literal > best.literal) best = { key, literal };
  }
  return best?.key ?? null;
}

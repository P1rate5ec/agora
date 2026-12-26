import { Fragment, type ReactNode } from "react";

// Reading view of a manuscript. Markdown is turned into React elements for the common parts (headings, lists, quotes,
// code, emphasis, web links); anything else stays as typed. No HTML is ever built from the text. LaTeX is shown as source.

const INLINE = /(`[^`\n]+`|\*\*[^*\n]+\*\*|\*[^*\s][^*\n]*\*|\[[^\]\n]+\]\(https?:\/\/[^\s)]+\))/g;

function inline(text: string): ReactNode[] {
  return text.split(INLINE).map((t, i) => {
    if (i % 2 === 0) return <Fragment key={i}>{t}</Fragment>;
    if (t.startsWith("`")) return <code key={i}>{t.slice(1, -1)}</code>;
    if (t.startsWith("**")) return <strong key={i}>{t.slice(2, -2)}</strong>;
    if (t.startsWith("*")) return <em key={i}>{t.slice(1, -1)}</em>;
    const m = /^\[([^\]]+)\]\((.+)\)$/.exec(t)!;
    return <a key={i} href={m[2]} target="_blank" rel="noreferrer nofollow">{m[1]}</a>;
  });
}

const BULLET = /^\s*[-*+]\s+/, NUMBER = /^\s*\d+[.)]\s+/;

/** Blocks of the text. `top`: the heading level a single # becomes (the page has its own h1). */
export function markdown(text: string, top = 3): ReactNode[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const out: ReactNode[] = [];
  let i = 0;
  const take = (test: (l: string) => boolean) => { const got: string[] = []; while (i < lines.length && test(lines[i]!)) got.push(lines[i++]!); return got; };
  while (i < lines.length) {
    const l = lines[i]!, key = i;
    if (!l.trim()) { i++; continue; }
    if (l.startsWith("```")) {
      i++;
      const code = take((x) => !x.startsWith("```"));
      i++;
      out.push(<pre key={key} tabIndex={0}><code>{code.join("\n")}</code></pre>);
      continue;
    }
    const h = /^(#{1,6})\s+(.*)$/.exec(l);
    if (h) { i++; const H = `h${Math.min(6, h[1]!.length + top - 1)}` as "h3"; out.push(<H key={key}>{inline(h[2]!)}</H>); continue; }
    if (l.startsWith(">")) { out.push(<blockquote key={key}><p>{inline(take((x) => x.startsWith(">")).map((x) => x.replace(/^>\s?/, "")).join(" "))}</p></blockquote>); continue; }
    for (const [re, L] of [[BULLET, "ul"], [NUMBER, "ol"]] as const) {
      if (re.test(l)) out.push(<L key={key}>{take((x) => re.test(x)).map((x, n) => <li key={n}>{inline(x.replace(re, ""))}</li>)}</L>);
    }
    if (i !== key) continue;
    out.push(<p key={key}>{inline([lines[i++]!, ...take((x) => !!x.trim() && !/^(#{1,6}\s|>|```)/.test(x) && !BULLET.test(x) && !NUMBER.test(x))].join(" "))}</p>);
  }
  return out;
}

export function Reader({ content, format, label = "Text", top }: { content: string; format: string; label?: string; top?: number }) {
  if (!content.trim()) return <p className="muted">There is no text yet.</p>;
  if (format === "latex") return <pre className="pub-source" tabIndex={0} aria-label={`${label}, LaTeX source`}>{content}</pre>;
  return <div className="pub-reader" role="region" aria-label={label}>{markdown(content, top)}</div>;
}

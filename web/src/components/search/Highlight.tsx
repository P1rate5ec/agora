import { Fragment } from "react";

const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Plain text with the query's words marked (<mark>). Text stays text: React escapes it, nothing is parsed as HTML. */
export function Highlight({ text, query }: { text: string; query: string }) {
  const words = [...new Set(query.trim().toLowerCase().split(/\s+/).filter((w) => w.length >= 2))].sort((a, b) => b.length - a.length);
  if (!words.length || !text) return <>{text}</>;
  const re = new RegExp(`(${words.map(escape).join("|")})`, "giu");
  const parts = text.split(re);
  return (
    <>
      {parts.map((p, i) => (i % 2 === 1 ? <mark key={i}>{p}</mark> : <Fragment key={i}>{p}</Fragment>))}
    </>
  );
}

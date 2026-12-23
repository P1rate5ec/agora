import Link from "next/link";
import "@/styles/entry.css";
import { Glyph } from "@/components/Glyph";

/** The message itself. Inside the app shell it sits in the shell's own <main> (see (app)/not-found.tsx); a page may
 * hold only one main landmark. */
export function NotFoundBody({ as: Tag = "main" }: { as?: "main" | "div" }) {
  return (
    <Tag className="nf">
      <div className="entry-glow" aria-hidden="true" />
      <Glyph k="empty" className="nf-glyph" />
      <h1>Page not found</h1>
      <p>This page does not exist, or you do not have access to it.</p>
      <div className="row">
        <Link className="btn btn-primary" href="/home">Back to Agora</Link>
        <Link className="btn" href="/help">Help centre</Link>
      </div>
    </Tag>
  );
}

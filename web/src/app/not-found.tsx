import Link from "next/link";
import "@/styles/entry.css";
import { Glyph } from "@/components/Glyph";

export default function NotFound() {
  return (
    <main className="nf">
      <div className="entry-glow" aria-hidden="true" />
      <Glyph k="empty" className="nf-glyph" />
      <h1>Page not found</h1>
      <p>This page does not exist, or you do not have access to it.</p>
      <div className="row">
        <Link className="btn btn-primary" href="/home">Back to Agora</Link>
        <Link className="btn" href="/help">Help centre</Link>
      </div>
    </main>
  );
}

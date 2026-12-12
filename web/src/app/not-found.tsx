import Link from "next/link";
import { AgoraMark } from "@/components/AgoraMark";
import "@/styles/entry.css";

export default function NotFound() {
  return (
    <main className="nf">
      <div className="entry-glow" aria-hidden="true" />
      <span className="nf-glyph" lang="ja" aria-hidden="true">空</span>
      <AgoraMark size={40} title="" />
      <h1>Page not found</h1>
      <p>This page does not exist, or you do not have access to it.</p>
      <div className="row">
        <Link className="btn btn-primary" href="/home">Back to Agora</Link>
        <Link className="btn" href="/help">Help centre</Link>
      </div>
    </main>
  );
}

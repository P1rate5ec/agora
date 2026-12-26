"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { business } from "@/lib/api/business";
import { errorText } from "@/components/settleit/parts";
import { ActionNote, useAction } from "./useAction";

/** Take a seat from an invite link. The code sits after "#", so it is never sent in a page address. */
export function JoinInvite() {
  const router = useRouter();
  const [code, setCode] = useState<string | null>(null);
  const [invite, setInvite] = useState<{ org: string; role: string } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const act = useAction();
  useEffect(() => {
    let live = true;
    const open = async () => {
      let c = "";
      try { c = decodeURIComponent(window.location.hash.slice(1)); } catch { /* a broken link reads as "no code" */ }
      if (!c) throw new Error("This link is missing its invite code. Ask for the full link.");
      const found = await business.peekInvite(c);
      if (live) { setCode(c); setInvite(found); }
    };
    open().catch((e: unknown) => { if (live) setProblem(errorText(e)); });
    return () => { live = false; };
  }, []);
  return (
    <section className="card stack" aria-label="Team invite">
      <h1>Join a team</h1>
      {problem && <p role="alert" className="alert alert-error">{problem}</p>}
      {problem && <div><Link className="btn btn-sm" href="/business">Go to Business</Link></div>}
      {!problem && !invite && <p className="muted">Checking the invite…</p>}
      {invite && (
        <>
          <p><strong>{invite.org}</strong> invited you to join as {invite.role === "admin" ? "an admin" : "a member"}.</p>
          <p className="small muted">The team will see your name. If you raised your hand on one of their briefs, that is withdrawn.</p>
          <div className="row">
            <button type="button" className="btn btn-primary" disabled={act.busy}
              onClick={() => act.run(async () => { const r = await business.redeemInvite(code!); router.push(`/business/${r.slug}`); })}>Join the team</button>
            <Link className="btn btn-ghost" href="/business">Not now</Link>
          </div>
        </>
      )}
      <ActionNote error={act.error} note={act.note} />
    </section>
  );
}

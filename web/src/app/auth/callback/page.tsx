"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { completeLogin, signInPending } from "@/lib/auth/oidc";
import { getSession } from "@/lib/auth/session";

export default function Callback() {
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    // Back, or a reload, on this address after the sign-in was finished: go on as the member who is signed in.
    if (!signInPending() && getSession()) {
      window.location.replace("/signin?step=age");
      return;
    }
    completeLogin(new URLSearchParams(window.location.search))
      .then(() => window.location.replace("/signin?step=age"))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "Sign-in failed"));
  }, []);
  return (
    <main className="centered">
      {error ? (
        <div className="card narrow stack">
          <p role="alert" className="alert alert-error">{error}</p>
          <Link className="btn" href="/signin">Try again</Link>
        </div>
      ) : (
        <p className="muted" aria-live="polite">Signing you in…</p>
      )}
    </main>
  );
}

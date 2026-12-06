"use client";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { config } from "@/lib/config";
import { useAuth } from "@/lib/auth/AuthProvider";
import { buildAuthorizeUrl } from "@/lib/auth/oidc";
import { account } from "@/lib/api";
import { AgoraMark } from "@/components/AgoraMark";
import { MOTTO, MOTTO_EN } from "@/components/ui";
import { Glyph } from "@/components/Glyph";
import { GLYPHS } from "@/lib/glyphs";
import { takeReturnTo } from "@/lib/auth/returnTo";

export default function SignInPage() {
  return (
    <Suspense fallback={<p className="centered muted">Loading…</p>}>
      <SignIn />
    </Suspense>
  );
}

function SignIn() {
  const { session, signInDev } = useAuth();
  const params = useSearchParams();
  const router = useRouter();
  const [devUser, setDevUser] = useState("u_ada:moderator");
  const [birthDate, setBirthDate] = useState("");
  const [error, setError] = useState<string | null>(null);
  const ageStep = params.get("step") === "age" || !!session;

  // Already signed in and confirmed: skip the age step.
  useEffect(() => {
    if (!session) return;
    account.me()
      .then((me) => { if (me.age_confirmed) router.replace(me.onboarded ? takeReturnTo("/home") : "/onboarding"); })
      .catch(() => undefined);
  }, [session, router]);

  async function oidc(idpHint?: string) {
    window.location.assign(await buildAuthorizeUrl({ idpHint }));
  }

  async function confirmAge(e: React.FormEvent) {
    e.preventDefault();
    if (!birthDate) return setError("Enter your date of birth.");
    try {
      const me = await account.confirmAge(birthDate);
      router.replace(me.onboarded ? takeReturnTo("/home") : "/onboarding");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not confirm.");
    }
  }

  return (
    <div className="landing">
      <header className="landing-top">
        <span className="brand"><AgoraMark size={26} title="" className="mark" /><span className="word">Agora</span></span>
        <span className="lbl hide-sm">Private</span>
      </header>
      <main className="landing-hero">
        <div className="wm" lang="ja" aria-hidden="true">{GLYPHS.star.kanji}</div>
        <div className="rule" aria-hidden="true">
          <span className="rule-label" data-n="01" data-label="Agora" />
          <span className="line" />
          <span className="rule-glyph"><Glyph k="star" size="lg" /></span>
        </div>
        <div className="landing-title">
          <AgoraMark size={104} title="" className="mark" />
          <h1 className="display"><span className="sr-only">Welcome to </span>Agora</h1>
        </div>
        <div className="motto">
          <p className="motto-jp" lang="ja">{MOTTO}</p>
          <p className="en">{MOTTO_EN}.</p>
        </div>
        <p className="lead">Find collaborators across fields, connect, and keep talking in groups.</p>
        <div className="landing-panel stack">
          {!ageStep ? (
            <>
              {config.devAuth ? (
                <form className="stack" onSubmit={(e) => { e.preventDefault(); signInDev(devUser); }}>
                  <div className="field">
                    <label htmlFor="dev-user">Dev user id</label>
                    <input id="dev-user" type="text" value={devUser} onChange={(e) => setDevUser(e.target.value)} required />
                    <span className="hint">Dev mode: sends <code>Bearer dev:&lt;user_id&gt;[:roles]</code>, e.g. <code>u_ada:moderator</code>. Never enable in production.</span>
                  </div>
                  <div className="row"><button className="btn btn-primary btn-lg" type="submit">Sign in (dev)</button></div>
                </form>
              ) : (
                <div className="row">
                  <button className="btn btn-primary btn-lg" type="button" onClick={() => oidc()}>Sign in<span className="arrow" aria-hidden="true">→</span></button>
                  {config.orcidSignin && (
                    <button className="btn btn-lg" type="button" onClick={() => oidc("orcid")}>Sign in with ORCID</button>
                  )}
                </div>
              )}
            </>
          ) : (
            <form className="card stack" onSubmit={confirmAge}>
              <h2>One quick check</h2>
              <div className="field">
                <label htmlFor="birth-date">Date of birth</label>
                <input id="birth-date" type="date" value={birthDate} max={new Date().toISOString().slice(0, 10)}
                  onChange={(e) => setBirthDate(e.target.value)} required />
                <span className="hint">Asked once. We keep only the result, never the date.</span>
              </div>
              <div className="row"><button className="btn btn-primary" type="submit">Continue</button></div>
            </form>
          )}
          {error && <p role="alert" className="alert alert-error">{error}</p>}
          <p className="small muted">No ads, no selling data, no training AI on your content.</p>
        </div>
      </main>
      <section aria-label="At a glance" className="cells">
        <div><div className="v">Free</div><div className="lbl">To join</div></div>
        <div><div className="v">Opt-in</div><div className="lbl">AI use of your content</div></div>
        <div><div className="v">Per field</div><div className="lbl">Profile visibility</div></div>
        <div><div className="v">Private</div><div className="lbl">By invitation</div></div>
      </section>
      <footer className="landing-foot">
        <span className="row"><AgoraMark size={18} title="" className="mark" /><span className="motto-sm" lang="ja">{MOTTO}</span><span className="small en">{MOTTO_EN}</span></span>
        <span className="lbl">Agora · Private knowledge sharing</span>
      </footer>
    </div>
  );
}

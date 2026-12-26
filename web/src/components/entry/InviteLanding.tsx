"use client";
/** `/invite#code=...`, opened from the invite e-mail (or typed). The code is read from the fragment, which browsers never
 * send to a server, removed from the address bar, checked without using it up, and kept for the sign-up. */
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { account } from "@/lib/api";
import { admission } from "@/lib/api/admission";
import { ApiError } from "@/lib/api/http";
import { useAuth } from "@/lib/auth/AuthProvider";
import { codeFromLocation, normaliseCode, saveInvite } from "@/lib/auth/invite";
import { useT } from "@/lib/i18n";
import { ErrorState, Skeleton } from "@/components/kit";
import { InviteCodeForm } from "./InviteCodeForm";

type State = { kind: "checking" } | { kind: "enter"; error?: string; typed?: string } | { kind: "ready" } | { kind: "paused" | "full" } | { kind: "failed"; message: string };

export function InviteLanding() {
  const t = useT();
  const { session } = useAuth();
  const [state, setState] = useState<State>({ kind: "checking" });
  const [member, setMember] = useState(false);
  const code = useRef("");
  const heading = useRef<HTMLHeadingElement>(null);

  const check = useCallback(async () => {
    const clean = normaliseCode(code.current);
    if (!code.current) return setState({ kind: "enter" });
    if (!clean) return setState({ kind: "enter", error: t("door.codeShape"), typed: code.current });
    setState({ kind: "checking" });
    try {
      const r = await admission.checkInvite(clean);
      if (r === "ready") saveInvite(clean);
      setState(r === "invalid" ? { kind: "enter", error: t("door.invalid"), typed: clean } : { kind: r });
    } catch (e) {
      setState({ kind: "failed", message: e instanceof ApiError ? e.message : t("door.checkFailed") });
    }
  }, [t]);

  const started = useRef(false);
  useEffect(() => {
    const read = () => {
      code.current = codeFromLocation(window.location);
      if (window.location.hash || window.location.search.includes("code=")) window.history.replaceState(null, "", window.location.pathname);
      void check();
    };
    // Another invite link opened in this same tab changes only the fragment: the browser does not load the page again.
    const again = () => { if (codeFromLocation(window.location)) read(); };
    window.addEventListener("hashchange", again);
    if (!started.current) {
      started.current = true;
      read();
    }
    return () => window.removeEventListener("hashchange", again);
  }, [check]);

  useEffect(() => { // someone who is already a member needs no invite: say so instead of sending them round
    if (!session) return;
    let on = true;
    account.me().then((m) => { if (on) setMember(m.age_confirmed); }).catch(() => undefined);
    return () => { on = false; };
  }, [session]);

  useEffect(() => { if (state.kind === "ready" || state.kind === "paused" || state.kind === "full") heading.current?.focus(); }, [state.kind]);

  if (member) {
    return (
      <div className="stack">
        <h1>{t("invite.memberTitle")}</h1>
        <p className="lead">{t("invite.memberText")}</p>
        <div className="row"><Link className="btn btn-primary btn-lg" href="/home">{t("invite.open")}</Link></div>
      </div>
    );
  }
  return (
    <div className="stack">
      {state.kind === "checking" && <><h1>{t("invite.title")}</h1><Skeleton variant="field" label={t("door.checking")} /></>}
      {state.kind === "failed" && <><h1>{t("invite.title")}</h1><ErrorState message={state.message} onRetry={() => void check()} retryLabel={t("common.retry")} /></>}
      {state.kind === "enter" && (
        <>
          <h1>{state.error ? t("invite.notWorking") : t("invite.title")}</h1>
          <p className="lead">{t(state.error ? "invite.notWorkingText" : "invite.enterText")}</p>
          <InviteCodeForm initialError={state.error} initial={state.typed}
            onReady={() => setState({ kind: "ready" })} onClosed={(kind) => setState({ kind })} />
          <p className="flush">{t("door.noInvite")} <Link href="/#waitlist">{t("door.joinWaitlist")}</Link></p>
        </>
      )}
      {state.kind === "ready" && (
        <>
          <h1 ref={heading} tabIndex={-1}>{t("invite.readyTitle")}</h1>
          <p className="lead">{t("invite.readyText")}</p>
          <ol className="door-steps">
            <li>{t("invite.step1")}</li><li>{t("invite.step2")}</li><li>{t("invite.step3")}</li>
          </ol>
          <div className="row"><Link className="btn btn-primary btn-lg" href={session ? "/signin?step=age" : "/signin"}>{t("invite.go")}</Link></div>
        </>
      )}
      {(state.kind === "paused" || state.kind === "full") && (
        <>
          <h1 ref={heading} tabIndex={-1}>{t(`door.${state.kind}.title`)}</h1>
          <p className="lead">{t(`door.${state.kind}.text`)}</p>
          <p>{t("invite.keep")}</p>
          <div className="row"><button type="button" className="btn btn-primary" onClick={() => void check()}>{t("door.retry")}</button></div>
        </>
      )}
    </div>
  );
}

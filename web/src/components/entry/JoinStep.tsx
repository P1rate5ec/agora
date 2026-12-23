"use client";
/** The one-time step between signing in and being a member: is there a place (an invite, while Agora is invite-only), the
 * date of birth, and accepting the Terms and the Privacy policy. The server decides all three in one call; this screen
 * shows whatever it answers. */
import Link from "next/link";
import { useState } from "react";
import { account } from "@/lib/api";
import type { Me } from "@/lib/api/account";
import { doorRefusal, type DoorState } from "@/lib/api/admission";
import { clearInvite, savedInvite } from "@/lib/auth/invite";
import { useT } from "@/lib/i18n";
import { DoorCard } from "./DoorCard";

export function JoinStep({ me, groupLink = false, onJoined, onReload }: {
  me: Me | null;
  groupLink?: boolean;
  onJoined: (me: Me) => void;
  /** Ask the server again who this person is (after a pause, or when the terms changed). */
  onReload: () => void;
}) {
  const t = useT();
  const door: DoorState = me?.admission && !me.admission.admitted ? me.admission.state : "open";
  const [closed, setClosed] = useState<"paused" | "full" | null>(null);
  const [code, setCode] = useState(() => savedInvite());
  const [codeError, setCodeError] = useState<string | null>(null);
  const [birthDate, setBirthDate] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const terms = me?.terms?.needs_acceptance ? me.terms : null;

  const shut = closed ?? (door === "paused" || door === "full" ? door : null);
  if (shut || (door === "invite_only" && !code)) {
    return (
      <DoorCard state={shut ?? "invite_only"} groupLink={groupLink} codeError={codeError} onClosed={setClosed}
        onReady={(c) => { setCodeError(null); setCode(c); }} onRetry={() => { setClosed(null); onReload(); }} />
    );
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!birthDate) return setError(t("signin.dobMissing"));
    if (terms?.required && !agreed) return setError(t("door.termsMissing"));
    setBusy(true);
    setError(null);
    try {
      const now = await account.confirmAge(birthDate, {
        inviteCode: door === "invite_only" ? code : undefined, termsVersion: terms && agreed ? terms.version : undefined,
      });
      clearInvite();
      onJoined(now);
    } catch (err) {
      const why = doorRefusal(err);
      if (why === "invite_invalid" || why === "invite_required") {
        clearInvite();
        setCodeError(t(why === "invite_invalid" ? "door.invalid" : "door.codeMissing"));
        setCode("");
        if (door !== "invite_only") onReload(); // the mode changed since this page was opened
      } else if (why === "paused" || why === "full") setClosed(why);
      else {
        if (why === "terms_changed" || why === "terms_required") { setAgreed(false); onReload(); }
        setError(err instanceof Error ? err.message : t("signin.confirmFailed"));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card stack entry-age" onSubmit={(e) => void submit(e)} aria-busy={busy} noValidate>
      <h2>{t("signin.checkTitle")}</h2>
      {door === "invite_only" && (
        <div className="spread alert">
          <span role="status">{t("door.ready")}</span>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => { clearInvite(); setCode(""); }}>{t("door.otherCode")}</button>
        </div>
      )}
      <div className="field">
        <label htmlFor="birth-date">{t("signin.dob")}</label>
        <input id="birth-date" type="date" value={birthDate} max={new Date().toISOString().slice(0, 10)}
          onChange={(e) => setBirthDate(e.target.value)} required />
        <span className="hint">{t("signin.dobHint")}</span>
      </div>
      {terms && (
        <label className="check door-terms">
          <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} required={terms.required} />
          <span>{t("door.accept")} <Link href="/terms" target="_blank" rel="noopener">{t("door.terms")}</Link>{" "}
            {t("door.and")} <Link href="/privacy" target="_blank" rel="noopener">{t("door.privacy")}</Link>.</span>
        </label>
      )}
      {error && <p role="alert" className="alert alert-error flush">{error}</p>}
      <button className="btn btn-primary btn-lg" type="submit" disabled={busy}>{busy ? t("door.joining") : t("signin.continue")}</button>
    </form>
  );
}

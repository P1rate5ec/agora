"use client";
/** What someone without a place in Agora sees after signing in: invite-only, paused or full, always with a way on (the
 * waitlist, trying again) and a way out (sign out, or remove the account just made). */
import Link from "next/link";
import { useState } from "react";
import { account } from "@/lib/api";
import type { DoorState } from "@/lib/api/admission";
import { useAuth } from "@/lib/auth/AuthProvider";
import { clearInvite } from "@/lib/auth/invite";
import { useT } from "@/lib/i18n";
import { ConfirmButton } from "@/components/Confirm";
import { InviteCodeForm } from "./InviteCodeForm";

export function DoorCard({ state, groupLink, codeError, onReady, onClosed, onRetry }: {
  state: Exclude<DoorState, "open">;
  /** They came from a link to a group: say what happens with it. */
  groupLink: boolean;
  codeError?: string | null;
  onReady: (code: string) => void;
  onClosed: (state: "paused" | "full") => void;
  onRetry: () => void;
}) {
  const t = useT();
  const invite = state === "invite_only";
  return (
    <section className="card stack entry-age" aria-labelledby="door-h">
      <h2 id="door-h">{t(`door.${state}.title`)}</h2>
      <p className="flush">{t(`door.${state}.text`)}</p>
      {groupLink && <p className="flush">{t("door.groupLink")}</p>}
      {invite && <InviteCodeForm onReady={onReady} onClosed={onClosed} initialError={codeError} autoFocus={Boolean(codeError)} />}
      {invite ? <p className="flush">{t("door.noInvite")} <Link href="/#waitlist">{t("door.joinWaitlist")}</Link></p> : (
        <div className="row">
          <button type="button" className="btn btn-primary" onClick={onRetry}>{t("door.retry")}</button>
          <Link className="btn" href="/#waitlist">{t("door.joinWaitlist")}</Link>
        </div>
      )}
      <LeaveActions />
    </section>
  );
}

/** Signed in but not a member: Agora already holds their name and e-mail, so removing that must be possible here. */
export function LeaveActions() {
  const t = useT();
  const { signOut } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const [gone, setGone] = useState(false);
  async function remove() {
    setError(null);
    try {
      await account.deleteAccount();
      clearInvite();
      setGone(true);
    } catch {
      setError(t("door.removeFailed"));
    }
  }
  return (
    <div className="stack door-leave">
      <p className="small muted flush">{t("door.leaveNote")}</p>
      {gone && <p role="status" className="alert flush">{t("door.removed")}</p>}
      {error && <p role="alert" className="alert alert-error flush">{error}</p>}
      <div className="row">
        <button type="button" className="btn btn-sm btn-ghost" onClick={signOut}>{t("door.signOut")}</button>
        {!gone && <ConfirmButton label={t("door.remove")} question={t("door.removeAsk")} yesLabel={t("door.removeYes")} onConfirm={remove} />}
      </div>
    </div>
  );
}

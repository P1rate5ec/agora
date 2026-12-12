"use client";
import { startReauth } from "@/lib/vault/keyChange";

/** The "sign in again first" step for sensitive downloads (account export, reputation export: audit N16, P2-12).
 * Asks before leaving the page; sign-in brings the member back here, then they repeat the action. */
export function ReauthAsk({ onCancel }: { onCancel: () => void }) {
  return (
    <div className="row">
      <button type="button" className="btn btn-sm btn-primary" onClick={() => void startReauth()}>Sign in again</button>
      <button type="button" className="btn btn-sm" onClick={onCancel}>Not now</button>
    </div>
  );
}

export const REAUTH_ASK = "For your safety, please sign in again, then repeat this.";

"use client";
/** One field for an invite code (typed, or the whole link pasted). Checks the code with the server before anything
 * else is asked, so nobody fills in a form or makes an account for an invite that no longer works. */
import { useEffect, useRef, useState } from "react";
import { admission } from "@/lib/api/admission";
import { ApiError } from "@/lib/api/http";
import { normaliseCode, saveInvite } from "@/lib/auth/invite";
import { useT } from "@/lib/i18n";

export function InviteCodeForm({ initial = "", initialError = null, onReady, onClosed, autoFocus = false }: {
  initial?: string;
  initialError?: string | null;
  /** The code works right now; it is saved for the sign-up. */
  onReady: (code: string) => void;
  /** Agora takes nobody at the moment, whatever the code. */
  onClosed: (state: "paused" | "full") => void;
  autoFocus?: boolean;
}) {
  const t = useT();
  const [code, setCode] = useState(initial);
  const [error, setError] = useState<string | null>(initialError);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { if (autoFocus) input.current?.focus(); }, [autoFocus]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    const clean = normaliseCode(code);
    if (!clean) {
      setError(t(code.trim() ? "door.codeShape" : "door.codeMissing"));
      input.current?.focus();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const r = await admission.checkInvite(clean);
      if (r === "ready") {
        saveInvite(clean);
        onReady(clean);
        return;
      }
      if (r === "invalid") {
        setError(t("door.invalid"));
        input.current?.focus();
      } else onClosed(r);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t("door.checkFailed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack door-code" onSubmit={(e) => void submit(e)} noValidate>
      <div className="field">
        <label htmlFor="invite-code">{t("door.code")}</label>
        <input ref={input} id="invite-code" type="text" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off"
          autoCapitalize="characters" spellCheck={false} placeholder="AGORA-XXXXX-XXXXX-XXXXX-XXXXX" maxLength={300}
          aria-invalid={error ? true : undefined} aria-describedby={error ? "invite-code-err invite-code-hint" : "invite-code-hint"} />
        <span className="hint" id="invite-code-hint">{t("door.codeHint")}</span>
      </div>
      {error && <p role="alert" id="invite-code-err" className="alert alert-error flush">{error}</p>}
      <button type="submit" className="btn btn-primary btn-lg" disabled={busy}>{busy ? t("door.checking") : t("door.useCode")}</button>
    </form>
  );
}

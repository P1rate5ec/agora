"use client";
/** Asks a member once per version to accept the Terms and the Privacy policy (also members from before this was
 * recorded). It blocks nothing: every page, data download, account deletion and support stay usable, and "Not now"
 * hides it for this tab. */
import Link from "next/link";
import { useState } from "react";
import { admission, type TermsStatus } from "@/lib/api/admission";
import { ApiError } from "@/lib/api/http";
import { useT } from "@/lib/i18n";
import "@/styles/profile.css";

const KEY = "agora.termsNotice.later";

export function TermsNotice({ terms, onAccepted }: { terms: TermsStatus | undefined; onAccepted: () => void }) {
  const t = useT();
  const [hidden, setHidden] = useState(() => typeof window !== "undefined" && window.sessionStorage.getItem(KEY) === terms?.version);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!terms?.needs_acceptance || hidden) return null;
  const version = terms.version;
  async function accept() {
    setBusy(true);
    setError(null);
    try {
      await admission.acceptTerms(version);
      setHidden(true);
      onAccepted();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t("terms.failed"));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div>
    <aside className="ob-remind terms-notice" aria-label={t("terms.label")}>
      <div className="ob-remind-text">
        <p className="flush">{t(terms.accepted_before ? "terms.changed" : "terms.first")}{" "}
          <Link href="/terms">{t("door.terms")}</Link> {t("door.and")} <Link href="/privacy">{t("door.privacy")}</Link>.</p>
        {error && <p role="alert" className="alert alert-error flush">{error}</p>}
      </div>
      <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => void accept()}>{t("terms.accept")}</button>
      <button type="button" className="btn btn-sm btn-ghost" onClick={() => { window.sessionStorage.setItem(KEY, version); setHidden(true); }}>{t("terms.later")}</button>
    </aside>
    </div>
  );
}

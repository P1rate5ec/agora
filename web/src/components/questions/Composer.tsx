"use client";
// Writing answers and replies: a composer (with the anonymous toggle and what it means) that lives in a BottomSheet
// on phones and a centred dialog on desktop.
import { useState, type FormEvent } from "react";
import { BottomSheet, SwitchRow } from "@/components/kit";
import { errText } from "./parts";
import type { AnonStanding } from "@/lib/api/questions";

/** What "anonymous" means, said the same way everywhere a member can post anonymously. */
export const ANON_HINT = "Your name is hidden from everyone. Moderators can still see it if the post is reported.";

/** Shown while an anonymous draft carries something that points back to its writer. Checked in the browser only. */
export const IDENTIFYING_HINT = "This has a link or an e-mail address. Check that it does not show who you are.";
export const mayIdentify = (text: string) => /https?:\/\/|[^\s@]+@[^\s@]+\.[a-z]{2,}/i.test(text);

/** Said beside the post button when this member is already unnamed on the thread (server: `reply_anonymous`). */
export function choiceLine(standing: AnonStanding, anonymous: boolean): string | null {
  if (!standing) return null;
  if (anonymous) return "Posting anonymously.";
  return standing === "asker" ? "Posting with your name. This may show that you asked this."
    : "Posting with your name. This may show which anonymous posts here are yours.";
}

export function Composer({ placeholder, submitLabel, maxLength, allowAnonymous, initial = "", initialAnon = false, initialError = null,
  onSubmit, onCancel, autoFocus, formId, standing = null }: {
  standing?: AnonStanding;
  placeholder: string; submitLabel: string; maxLength: number; allowAnonymous?: boolean; initial?: string; initialAnon?: boolean;
  initialError?: string | null; onSubmit: (body: string, anonymous: boolean) => Promise<void> | void; onCancel?: () => void;
  autoFocus?: boolean; formId?: string;
}) {
  const [body, setBody] = useState(initial);
  const [anon, setAnon] = useState(initialAnon);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(initialError);
  const [tried, setTried] = useState(false);
  const left = maxLength - body.length;
  async function submit(e: FormEvent) {
    e.preventDefault();
    setTried(true);
    if (!body.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      await onSubmit(body.trim(), anon);
    } catch (ex) {
      setErr(errText(ex, "That did not post. Try again."));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form id={formId} className="q-composer" onSubmit={submit}>
      <textarea aria-label={placeholder} placeholder={placeholder} maxLength={maxLength} value={body} autoFocus={autoFocus}
        rows={Math.min(12, Math.max(4, body.split("\n").length + 1))} onChange={(e) => setBody(e.target.value)}
        aria-invalid={tried && !body.trim() ? true : undefined}
        onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) e.currentTarget.form?.requestSubmit(); }} />
      {tried && !body.trim() && <p className="q-field-err small">Write something first.</p>}
      <div className="q-composer-meta small">
        <span className="muted">Put code between ``` lines.</span>
        <span className={left < 100 ? "q-warn" : "muted"} aria-hidden="true">{left.toLocaleString()}</span>
      </div>
      {allowAnonymous && (
        <SwitchRow className="q-anon-row" label="Post anonymously" hint={ANON_HINT} checked={anon} onChange={(e) => setAnon(e.target.checked)} />
      )}
      {allowAnonymous && anon && mayIdentify(body) && <p className="q-warn small" role="status">{IDENTIFYING_HINT}</p>}
      {err && <p role="alert" className="alert alert-error small">{err}</p>}
      <div className="q-composer-acts">
        {allowAnonymous && choiceLine(standing, anon) && (
          <p className={`q-anon-choice small ${anon ? "muted" : "q-warn"}`} role="status">{choiceLine(standing, anon)}</p>
        )}
        {onCancel && <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>}
        <button type="submit" className="btn btn-primary" disabled={busy || !body.trim()}>{busy ? "Posting…" : submitLabel}</button>
      </div>
    </form>
  );
}

/** A composer in a sheet. The text typed so far is kept in memory (this tab only, never stored) while the sheet is
 * closed without posting, so a stray swipe does not lose an answer. */
const drafts = new Map<string, string>();

export function ComposerSheet({ open, onClose, title, description, draftKey, error, anonymous, ...rest }: {
  open: boolean; onClose: () => void; title: string; description?: string; draftKey: string; error?: string | null; anonymous?: boolean;
  placeholder: string; submitLabel: string; maxLength: number; allowAnonymous?: boolean; initial?: string;
  onSubmit: (body: string, anonymous: boolean) => Promise<void> | void; standing?: AnonStanding;
}) {
  const close = () => { onClose(); };
  // Every opening gets its own composer. The key used to be the draft key plus "open", which a sheet re-opened while
  // it was still sliding away shared with the copy that was leaving: the posted answer was still in the box.
  const [gen, setGen] = useState(0);
  const [wasOpen, setWasOpen] = useState(open);
  if (open !== wasOpen) {
    setWasOpen(open);
    if (open) setGen(gen + 1);
  }
  return (
    <BottomSheet open={open} onClose={close} title={title} description={description} width={640}>
      <div onInput={(e) => {
        const t = e.target as HTMLElement;
        if (t instanceof HTMLTextAreaElement) drafts.set(draftKey, t.value);
      }}>
        <Composer {...rest} key={`${draftKey}:${gen}`} initial={rest.initial ?? drafts.get(draftKey) ?? ""} initialAnon={anonymous}
          initialError={error ?? null} autoFocus onCancel={close}
          onSubmit={async (body, anon) => { drafts.delete(draftKey); await rest.onSubmit(body, anon); }} />
      </div>
    </BottomSheet>
  );
}

/** Forget a draft after it was posted. */
export const clearDraft = (key: string) => { drafts.delete(key); };
/** Put a draft back (the post failed), so the sheet reopens with the text. */
export const restoreDraft = (key: string, text: string) => { drafts.set(key, text); };

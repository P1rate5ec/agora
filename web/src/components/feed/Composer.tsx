"use client";
import { Select } from "@/components/kit/Select";
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { feed, type Audience, type FeedMedia, type FeedStatus } from "@/lib/api/feed";
import { useT } from "@/lib/i18n";
import { Glyph } from "@/components/Glyph";
import { Avatar, toast } from "@/components/kit";
import { useMyUserId } from "@/lib/feed/me";
import "@/styles/home.css";

const MAX_TEXT = 500;
/** The character count appears from this many characters left. */
const NEAR = 50;
const MAX_PHOTOS = 4;
const MAX_BYTES = 8 * 1024 * 1024;
const PHOTO_TYPES = ["image/jpeg", "image/png", "image/webp", "image/gif"];
export const AUDIENCES: Audience[] = ["public", "unlisted", "private", "direct"];

/** One photo in the composer: chosen, then described (ALT is required), then uploaded. */
interface Photo {
  key: string;
  file: File;
  preview: string;
  alt: string;
  progress: number | null;
  error: string | null;
  uploaded: FeedMedia | null;
}

interface Draft { text: string; visibility: Audience; cw: string; cwOn: boolean }

/** Drafts live in this tab's session storage: they survive a reload and closing the sheet, but not closing the tab,
 * and never leave the device (a shared computer does not keep an unsent post). Photos stay in memory only (this map),
 * so closing the sheet keeps them while the page is open. */
function draftKey(replyTo?: string) {
  return `agora.draft.${replyTo ? `reply.${replyTo}` : "post"}`;
}
function loadDraft(key: string): Draft | null {
  try {
    const raw = typeof window === "undefined" ? null : window.sessionStorage.getItem(key);
    return raw ? (JSON.parse(raw) as Draft) : null;
  } catch {
    return null;
  }
}
function saveDraft(key: string, d: Draft | null) {
  try {
    if (d && (d.text.trim() || d.cw.trim())) window.sessionStorage.setItem(key, JSON.stringify(d));
    else window.sessionStorage.removeItem(key);
  } catch {
    /* storage full or blocked: drafts are a convenience */
  }
}
const memPhotos = new Map<string, Photo[]>();
/** "Your draft is back" is said once per page load, not every time the sheet opens again. */
const announced = new Set<string>();

/** Write a post or a reply: text, audience (with its plain explanation), content warning and up to four photos with
 * ALT text. `inline` (desktop) starts as a one-line row and opens up on focus; `sheet` fills a BottomSheet and puts the
 * counter and Post button into `actionsTarget` (the sheet's footer). */
export function Composer({ replyTo, parentAudience, onPosted, onCancel, autoFocus = false, variant = "inline", actionsTarget }: {
  replyTo?: string;
  /** A reply starts with its parent's audience and cannot be wider (the API enforces it too). */
  parentAudience?: Audience;
  onPosted: (statusId: string, status: FeedStatus | null) => void;
  onCancel?: () => void;
  autoFocus?: boolean;
  variant?: "inline" | "sheet";
  actionsTarget?: HTMLElement | null;
}) {
  const t = useT();
  const uid = useId();
  const key = draftKey(replyTo);
  const minAudience = replyTo ? AUDIENCES.indexOf(parentAudience ?? "public") : 0;
  const [initial] = useState<Draft>(() => loadDraft(key) ?? { text: "", visibility: AUDIENCES[minAudience]!, cw: "", cwOn: false });
  const [restored, setRestored] = useState(() => loadDraft(key) !== null && !announced.has(key));
  const [text, setText] = useState(initial.text);
  // A stored audience narrower than allowed is kept; a wider one (should not happen) falls back to the minimum.
  const [visibility, setVisibility] = useState<Audience>(
    AUDIENCES.indexOf(initial.visibility) >= minAudience ? initial.visibility : AUDIENCES[minAudience]!);
  const [cwOn, setCwOn] = useState(initial.cwOn);
  const [cw, setCw] = useState(initial.cw);
  const [photos, setPhotos] = useState<Photo[]>(() => memPhotos.get(key) ?? []);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [focused, setFocused] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const me = useMyUserId();
  const area = useRef<HTMLTextAreaElement>(null);

  useEffect(() => { if (restored) announced.add(key); }, [restored, key]);
  useEffect(() => { saveDraft(key, { text, visibility, cw, cwOn }); }, [key, text, visibility, cw, cwOn]);
  useEffect(() => { if (photos.length) memPhotos.set(key, photos); else memPhotos.delete(key); }, [key, photos]);
  // Auto-growing text box (up to the CSS max-height, then it scrolls). Measured again whenever its width changes too: the
  // box opens, folds back to one line, and makes room for messages beside it.
  const fit = useCallback(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    if (el.scrollHeight && el.offsetWidth) el.style.height = `${el.scrollHeight + 2}px`;
  }, []);
  useLayoutEffect(fit, [fit, text, focused]);
  useEffect(() => {
    const el = area.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    let width = el.offsetWidth;
    const ro = new ResizeObserver(() => { if (el.offsetWidth !== width) { width = el.offsetWidth; fit(); } });
    ro.observe(el);
    return () => ro.disconnect();
  }, [fit]);

  function addFiles(list: FileList | null) {
    setMsg(null);
    const next = [...photos];
    for (const f of Array.from(list ?? [])) {
      if (next.length >= MAX_PHOTOS) { setMsg(t("post.photoLimit", { n: MAX_PHOTOS })); break; }
      if (!PHOTO_TYPES.includes(f.type)) { setMsg(t("post.photoType")); continue; }
      if (f.size > MAX_BYTES) { setMsg(t("post.photoSize")); continue; }
      next.push({ key: `${f.name}-${f.size}-${Math.random()}`, file: f, preview: URL.createObjectURL(f), alt: "", progress: null, error: null, uploaded: null });
    }
    setPhotos(next);
    if (fileRef.current) fileRef.current.value = "";
  }
  const patch = (k: string, p: Partial<Photo>) => setPhotos((xs) => xs.map((x) => (x.key === k ? { ...x, ...p } : x)));
  function removePhoto(k: string) {
    setPhotos((xs) => {
      const gone = xs.find((x) => x.key === k);
      if (gone) URL.revokeObjectURL(gone.preview);
      return xs.filter((x) => x.key !== k);
    });
  }
  function clearPhotos() {
    for (const p of photos) URL.revokeObjectURL(p.preview);
    setPhotos([]);
  }

  async function uploadAll(): Promise<string[] | null> {
    const ids: string[] = [];
    for (const p of photos) {
      if (p.uploaded) { ids.push(p.uploaded.id); continue; }
      patch(p.key, { progress: 0, error: null });
      try {
        const m = await feed.uploadPhoto(p.file, p.alt.trim(), (f) => patch(p.key, { progress: f }));
        patch(p.key, { uploaded: m, progress: 1 });
        ids.push(m.id);
      } catch (e) {
        patch(p.key, { progress: null, error: e instanceof Error ? e.message : t("post.uploadFailed") });
        return null;
      }
    }
    return ids;
  }

  const missingAlt = photos.some((p) => !p.alt.trim());
  const empty = !text.trim() && photos.length === 0;
  const tooLong = text.length > MAX_TEXT;
  const left = MAX_TEXT - text.length;

  async function submit() {
    if (empty || tooLong || missingAlt || busy) return;
    setBusy(true);
    setMsg(null);
    try {
      const media_ids = await uploadAll();
      if (media_ids === null) { setMsg(t("post.uploadFailedRetry")); return; }
      const body = { text: text.trim(), visibility, media_ids, spoiler_text: cwOn ? cw.trim() : "", sensitive: cwOn };
      const r = replyTo ? await feed.reply(replyTo, body) : await feed.compose(body);
      saveDraft(key, null);
      setText(""); setCw(""); setCwOn(false); clearPhotos(); setRestored(false);
      setVisibility(AUDIENCES[minAudience]!);
      toast({ message: replyTo ? t("post.replied") : t("home.posted"), tone: "success" });
      onPosted(r.status_id, r.status ?? null);
    } catch (err) {
      // The text, photos and choices stay as they were, so nothing is lost: fix or retry.
      setMsg(err instanceof Error ? err.message : t("home.postFailed"));
    } finally {
      setBusy(false);
    }
  }

  function discard() {
    saveDraft(key, null);
    setText(""); setCw(""); setCwOn(false); clearPhotos(); setMsg(null);
    setVisibility(AUDIENCES[minAudience]!);
    setRestored(false);
    onCancel?.();
  }
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void submit(); }
  };

  const sheet = variant === "sheet";
  const open = sheet || focused || !!text || !!cw || cwOn || photos.length > 0 || !!msg;
  const headId = `${uid}-h`;
  const actions = (
    <div className="cmp-actions">
      {/* The count shows only near the limit (review N24); screen readers always get it from the text box's description. */}
      <span id={`${uid}-count`} className={`cmp-count${tooLong ? " is-over" : left <= NEAR ? " is-near" : ""}`}>
        {left <= NEAR && <span aria-hidden="true">{tooLong ? t("post.charsOver", { n: -left }) : t("post.charsLeftShort", { n: left })}</span>}
        <span className="sr-only">{t("post.charsLeft", { n: left })}</span>
      </span>
      {(text || cw || photos.length > 0 || (onCancel && !sheet)) && (
        <button type="button" className="btn btn-sm btn-ghost" onClick={discard} disabled={busy}>
          {onCancel && !sheet ? t("post.cancel") : t("post.discard")}</button>
      )}
      <button className="btn btn-primary btn-sm cmp-post" type="button" onClick={() => void submit()} aria-busy={busy}
        disabled={busy || empty || tooLong || missingAlt}>
        {busy && <span className="cmp-spin" aria-hidden="true" />}
        {busy ? (photos.some((p) => !p.uploaded) ? t("post.uploadingAll") : t("home.posting")) : replyTo ? t("post.reply") : t("home.post")}
      </button>
    </div>
  );

  return (
    <form className={`cmp cmp-${variant}${open ? " is-open" : ""}`} onSubmit={(e) => { e.preventDefault(); void submit(); }}
      aria-labelledby={headId} aria-busy={busy}
      onFocus={() => setFocused(true)}
      onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setFocused(false); }}>
      <h2 id={headId} className="sr-only">{replyTo ? t("post.replyHeading") : t("home.compose")}</h2>
      {restored && (text || cw) && <p className="cmp-note" role="status">{t("post.draftRestored")}</p>}
      {cwOn && (
        <div className="cmp-cw">
          <label htmlFor={`${uid}-cw`} className="lbl">{t("post.cwLabel")}</label>
          <input id={`${uid}-cw`} maxLength={200} value={cw} onChange={(e) => setCw(e.target.value)} placeholder={t("post.cwPlaceholder")} />
        </div>
      )}
      <div className="cmp-write">
        {me && <Avatar userId={me} name="" size="sm" className="cmp-me" />}
        <label htmlFor={`${uid}-text`} className="sr-only">{replyTo ? t("post.yourReply") : t("home.yourPost")}</label>
        <textarea id={`${uid}-text`} ref={area} rows={open ? 3 : 1} value={text} onChange={(e) => setText(e.target.value)} autoFocus={autoFocus}
          onKeyDown={onKey} placeholder={replyTo ? t("post.replyPlaceholder") : t("home.placeholder")} aria-invalid={tooLong}
          aria-describedby={`${uid}-count ${uid}-help`} className="cmp-text" />
      </div>
      {photos.length > 0 && (
        <ul className="cmp-photos" aria-label={t("post.photos")}>
          {photos.map((p, i) => (
            <li key={p.key} className="cmp-photo">
              <span className="cmp-thumb">
                {/* eslint-disable-next-line @next/next/no-img-element -- a local preview (blob:), not a remote image */}
                <img src={p.preview} alt="" width={88} height={88} />
                <button type="button" className="kit-icon-btn cmp-thumb-x" onClick={() => removePhoto(p.key)}
                  aria-label={t("post.removePhoto", { n: i + 1 })} title={t("post.removePhoto", { n: i + 1 })} disabled={busy}>
                  <span aria-hidden="true">×</span></button>
              </span>
              <span className="cmp-alt">
                <label htmlFor={`${uid}-alt-${i}`} className="lbl">{t("post.altLabel", { n: i + 1 })}</label>
                <textarea id={`${uid}-alt-${i}`} className="alt-input" maxLength={1500} value={p.alt} required aria-required="true"
                  aria-invalid={!p.alt.trim()} onChange={(e) => patch(p.key, { alt: e.target.value, uploaded: p.uploaded && p.uploaded.description === e.target.value ? p.uploaded : null })}
                  placeholder={t("post.altPlaceholder")} />
                {p.progress !== null && p.progress < 1 && (
                  <progress max={1} value={p.progress} aria-label={t("post.uploading", { n: i + 1 })} />
                )}
                {p.error && <span role="alert" className="small alert-error-text">{p.error}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
      <div className="cmp-tools">
        <span className="cmp-aud">
          <label htmlFor={`${uid}-aud`} className="sr-only">{t("post.audience")}</label>
          <Select id={`${uid}-aud`} value={visibility} onChange={(v) => setVisibility(v as Audience)} look="chip" className="audience" options={AUDIENCES.map((a, i) => ({ value: String(a), label: t(`post.aud.${a}`), disabled: i < minAudience }))} />
        </span>
        <input ref={fileRef} id={`${uid}-file`} type="file" accept={PHOTO_TYPES.join(",")} multiple className="sr-only"
          aria-label={t("post.addPhoto")} onChange={(e) => addFiles(e.target.files)} disabled={busy || photos.length >= MAX_PHOTOS} />
        <label htmlFor={`${uid}-file`} className={`cmp-tool${photos.length >= MAX_PHOTOS ? " is-disabled" : ""}`} title={t("post.addPhoto")}
          aria-hidden="true"><Glyph k="view" />{t("feed.compose.photo")}</label>
        <button type="button" className="cmp-tool" aria-pressed={cwOn} aria-label={t("post.cw")} title={t("post.cw")}
          onClick={() => setCwOn((v) => !v)}><Glyph k="caution" />{t("feed.compose.cw")}</button>
      </div>
      <div className="cmp-foot-row">
        <p id={`${uid}-help`} className="cmp-help">
          {t(`post.audHelp.${visibility}`)}{missingAlt ? ` ${t("post.altNeeded")}` : ""}
        </p>
        {!sheet && open && actions}
      </div>
      {msg && <p role="alert" className="alert alert-error small">{msg}</p>}
      {!sheet && !open && <span className="cmp-collapsed-post">{actions}</span>}
      {sheet && actionsTarget && createPortal(actions, actionsTarget)}
    </form>
  );
}

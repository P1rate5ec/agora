"use client";
import { useEffect, useRef, type PointerEvent as RPointerEvent } from "react";
import { createPortal } from "react-dom";
import type { FeedMedia } from "@/lib/api/feed";
import { useT } from "@/lib/i18n";
import { IconButton, useDragDismiss, useFocusTrap, useReducedMotion, useScrollLock } from "@/components/kit";

/** A post's photos full screen: the whole photo on black, "2 of 4" and Close on top, the description (ALT text) under
 * it. Swipe sideways (or ←/→, or the side buttons) for the next photo; swipe down, Escape or Close to leave. Focus is
 * trapped while open and returns to the photo that opened it. Nothing is downloaded beyond the photo itself, and no
 * referrer is sent. */
export function Lightbox({ photos, index, onIndex, onClose }: {
  photos: FeedMedia[]; index: number; onIndex: (i: number) => void; onClose: () => void;
}) {
  const t = useT();
  const box = useRef<HTMLDivElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const still = useReducedMotion();
  useScrollLock(true);
  useFocusTrap(box, true, { onEscape: onClose, initial: closeRef });
  const n = photos.length;
  const go = (i: number) => onIndex(Math.min(n - 1, Math.max(0, i)));
  const side = useDragDismiss({ direction: "horizontal", disabled: n < 2, threshold: 60,
    onDismiss: (s) => go(s === "left" ? index + 1 : index - 1) });
  const down = useDragDismiss({ direction: "down", threshold: 100, onDismiss: onClose });
  const both = <K extends keyof typeof side.handlers>(k: K) => (e: RPointerEvent<HTMLElement>) => {
    side.handlers[k](e);
    down.handlers[k](e);
  };
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") { e.preventDefault(); onIndex(Math.min(n - 1, index + 1)); }
      if (e.key === "ArrowLeft") { e.preventDefault(); onIndex(Math.max(0, index - 1)); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [index, n, onIndex]);

  const current = photos[index];
  // Opened by a tap, so this only ever renders in the browser (document exists).
  if (!current || typeof document === "undefined") return null;
  const fade = still ? 1 : Math.max(0.35, 1 - down.offset / 400);
  const shift = side.offset ? `translateX(${side.offset}px)` : down.offset ? `translateY(${down.offset}px)` : "none";
  return createPortal(
    <div className="lb" ref={box} role="dialog" aria-modal="true" aria-label={t("feed.photoOf", { n: index + 1, total: n })}
      style={{ ["--lb-fade" as string]: fade }}>
      <div className="lb-bar">
        <IconButton ref={closeRef} icon="×" label={t("feed.compose.close")} className="lb-btn" onClick={onClose} />
        {n > 1 && <span className="lb-count" aria-hidden="true">{t("feed.photoCount", { n: index + 1, total: n })}</span>}
        <span className="lb-bar-end" aria-hidden="true" />
      </div>
      <figure className="lb-figure">
        <div className="lb-stage" onPointerDown={both("onPointerDown")} onPointerMove={both("onPointerMove")}
          onPointerUp={both("onPointerUp")} onPointerCancel={both("onPointerCancel")}>
          {/* eslint-disable-next-line @next/next/no-img-element -- remote media from the feed engine; next/image would proxy it */}
          <img key={current.id} src={current.url} alt={current.description || t("post.noAlt")} referrerPolicy="no-referrer" draggable={false}
            className={`lb-img${side.dragging || down.dragging ? " is-dragging" : ""}`} style={{ transform: shift }} />
          {n > 1 && (
            <>
              <IconButton icon="‹" label={t("feed.prevPhoto")} className="lb-btn lb-prev" disabled={index === 0} onClick={() => go(index - 1)} />
              <IconButton icon="›" label={t("feed.nextPhoto")} className="lb-btn lb-next" disabled={index === n - 1} onClick={() => go(index + 1)} />
            </>
          )}
        </div>
        <figcaption className="lb-caption">
          <span className="lbl">{t("feed.altHeading")}</span>
          <span>{current.description || t("post.noAlt")}</span>
        </figcaption>
        {n > 1 && (
          <div className="lb-dots" aria-hidden="true">
            {photos.map((p, i) => <span key={p.id} className={i === index ? "is-on" : undefined} />)}
          </div>
        )}
      </figure>
    </div>,
    document.body,
  );
}

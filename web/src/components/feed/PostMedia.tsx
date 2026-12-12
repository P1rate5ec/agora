"use client";
import { useState } from "react";
import type { FeedMedia } from "@/lib/api/feed";
import { useT } from "@/lib/i18n";
import { BottomSheet, IconButton } from "@/components/kit";

/** Photos in fixed aspect-ratio boxes (nothing jumps while they load), rounded, with an ALT badge. Tap opens the
 * photo whole in a lightbox with its description. Images load from the feed's media host (allowed in the CSP's
 * img-src) and never send a referrer. Videos play in place. */
export function PostMedia({ media }: { media: FeedMedia[] }) {
  const t = useT();
  const [open, setOpen] = useState<number | null>(null);
  const shown = media.slice(0, 4);
  const photos = shown.filter((m) => m.type !== "video" && m.type !== "gifv" && m.type !== "audio");
  const current = open === null ? null : photos[open] ?? null;
  return (
    <>
      <ul className={`pm pm-n${shown.length}`} aria-label={t("post.photos")}>
        {shown.map((m) => {
          const pi = photos.indexOf(m);
          return (
            <li key={m.id} className="pm-cell">
              {m.type === "video" || m.type === "gifv" ? (
                <video src={m.url} controls={m.type === "video"} autoPlay={false} loop={m.type === "gifv"} muted playsInline
                  aria-label={m.description || t("post.noAlt")} />
              ) : (
                <button type="button" className="pm-open" onClick={() => setOpen(pi)} title={t("feed.openPhoto", { n: pi + 1 })}>
                  {/* eslint-disable-next-line @next/next/no-img-element -- remote media from the feed engine; next/image would proxy it */}
                  <img src={m.preview_url || m.url} alt={m.description || t("post.noAlt")} loading="lazy" decoding="async" referrerPolicy="no-referrer" />
                  {m.description && <span className="pm-alt" aria-hidden="true">{t("feed.altBadge")}</span>}
                </button>
              )}
            </li>
          );
        })}
      </ul>
      <BottomSheet open={current !== null} onClose={() => setOpen(null)} size="full" width={960}
        title={t("feed.photoOf", { n: (open ?? 0) + 1, total: photos.length })}>
        {current && (
          <figure className="pm-lightbox">
            <div className="pm-stage">
              {/* eslint-disable-next-line @next/next/no-img-element -- remote media from the feed engine */}
              <img src={current.url} alt={current.description || t("post.noAlt")} referrerPolicy="no-referrer" />
            </div>
            {photos.length > 1 && (
              <div className="pm-nav">
                <IconButton label={t("feed.prevPhoto")} icon={<span>‹</span>} variant="outline" disabled={open === 0}
                  onClick={() => setOpen((i) => Math.max(0, (i ?? 0) - 1))} />
                <IconButton label={t("feed.nextPhoto")} icon={<span>›</span>} variant="outline" disabled={open === photos.length - 1}
                  onClick={() => setOpen((i) => Math.min(photos.length - 1, (i ?? 0) + 1))} />
              </div>
            )}
            <figcaption className="pm-caption">
              <span className="lbl">{t("feed.altHeading")}</span>
              <span>{current.description || t("post.noAlt")}</span>
            </figcaption>
          </figure>
        )}
      </BottomSheet>
    </>
  );
}

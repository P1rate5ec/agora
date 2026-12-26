"use client";
import { useEffect, useRef, useState } from "react";
import { asText, formatSize, markCode, previewKind, type OpenedContent } from "@/lib/vault/entries";
import { downloadBytes } from "./download";

/** File name for saving opened content: the file's own name, or the note's title. */
export const saveName = (c: OpenedContent) => c.file?.name ?? `${(c.title || "note").replace(/[^\p{L}\p{N} _-]/gu, "").trim().slice(0, 60) || "note"}.txt`;

/**
 * Decrypted content on screen. With `watermark` it is someone else's: the reader's name and the share's code are tiled over
 * it and copying is off. That is a reminder, not a lock (a screenshot always works), and the text says so. File types a
 * browser cannot show are offered as a download; whoever shared one was told that before sharing.
 */
export function ContentView({ content, heading, watermark, note, onClose }: {
  content: OpenedContent;
  /** Shown when the content has no title. */
  heading: string;
  watermark?: { name: string; code: string };
  note?: string;
  onClose: () => void;
}) {
  const h = useRef<HTMLHeadingElement>(null);
  useEffect(() => { h.current?.focus(); }, [content]);
  const kind = previewKind(content);
  const code = watermark ? markCode(watermark.code) : "";
  const shared = !!watermark;
  const stop = shared ? { onCopy: (e: React.SyntheticEvent) => e.preventDefault(), onContextMenu: (e: React.SyntheticEvent) => e.preventDefault(),
    onDragStart: (e: React.SyntheticEvent) => e.preventDefault() } : {};
  return (
    <section className="card stack vault-view" aria-label={shared ? "View-only content" : "Opened entry"} data-shared={shared || undefined} {...stop}>
      <h2 ref={h} tabIndex={-1} style={{ overflowWrap: "anywhere" }}>{content.title || content.file?.name || heading}</h2>
      {content.file && <p className="small muted" style={{ overflowWrap: "anywhere" }}>{content.file.name} · {formatSize(content.bytes.length)}</p>}
      {note && <p className="small muted">{note}</p>}
      {!content.matchesSeal && (
        <p role="alert" className="alert alert-error">This content does not match the value that was time-stamped. Do not rely on its time stamp.</p>
      )}
      <div className="vault-view-body">
        {kind === "text" && <pre>{asText(content.bytes)}</pre>}
        {kind === "picture" && <Picture content={content} />}
        {kind === "none" && <p>This type of file cannot be shown here.{shared ? " Save a copy to open it on your device." : ""}</p>}
        {watermark && (
          <div aria-hidden="true" className="vault-mark">{Array.from({ length: 60 }, () => `${watermark.name} · ${code}`).join("      ")}</div>
        )}
      </div>
      {watermark && <p className="small muted" data-testid="watermark">View-only for {watermark.name}, marked with the code {code}. The marking discourages passing it on; it cannot prevent it.</p>}
      <div className="row">
        <button type="button" className="btn btn-sm" onClick={onClose}>Close</button>
        {(!shared || kind === "none") && <button type="button" className="btn btn-sm" onClick={() => downloadBytes(saveName(content), content.bytes)}>Save a copy</button>}
      </div>
    </section>
  );
}

function Picture({ content }: { content: OpenedContent }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const u = URL.createObjectURL(new Blob([content.bytes], { type: content.file!.type }));
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the URL must be made and released in the same effect
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [content]);
  // eslint-disable-next-line @next/next/no-img-element -- a local blob; next/image cannot load it
  return url ? <img src={url} alt={content.title || content.file!.name} draggable={false} /> : null;
}

"use client";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useFocusTrap, useScrollLock } from "./useFocusTrap";
import { useDragDismiss } from "./useDragDismiss";
import { EXIT_MS, canAnimate } from "./motion";

export interface BottomSheetProps {
  open: boolean;
  onClose: () => void;
  /** Visible heading; also the dialog's accessible name. */
  title: ReactNode;
  /** Optional line under the title (also the dialog's description). */
  description?: ReactNode;
  children?: ReactNode;
  /** Sticky footer, e.g. the primary action. */
  footer?: ReactNode;
  /** Element to focus when the sheet opens (default: the first focusable, usually the close button). */
  initialFocus?: React.RefObject<HTMLElement | null>;
  /** "auto" fits content (max 90% of the screen); "full" takes the whole phone screen. */
  size?: "auto" | "full";
  closeLabel?: string;
  /** Desktop width of the centred dialog. */
  width?: number;
}

/** Phone: a sheet that slides up from the bottom (drag the handle or header down to close). Desktop (> 680px): the same
 * content as a centred dialog. Both: role="dialog" aria-modal, focus trapped, Escape and backdrop tap close, page
 * scroll locked, focus returns to the opener. Rendered in a portal on <body>; nothing is mounted while closed.
 * Closing plays a short exit (slides down on phones, fades on desktop; none under reduced motion): the last content
 * stays on screen, inert and hidden from assistive tech, while focus and scroll are already given back. */
export function BottomSheet(props: BottomSheetProps) {
  // createPortal needs document: render nothing during server rendering and the first client pass.
  const [mounted, setMounted] = useState(false);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- one-time client mount flag for the portal
  useEffect(() => setMounted(true), []);
  // `shown` lags `open` by the exit animation (derived state, set during render as React recommends).
  const [shown, setShown] = useState(props.open);
  // The last open props: what the sheet keeps showing while it leaves (the caller may already have cleared its data).
  const [last, setLast] = useState(props);
  if (props.open && last !== props) setLast(props);
  if (props.open && !shown) setShown(true);
  if (!props.open && shown && !(mounted && canAnimate())) setShown(false);
  if (!mounted || !shown) return null;
  const closing = !props.open;
  return createPortal(<SheetBody {...(closing ? last : props)} closing={closing} onExited={() => setShown(false)} />, document.body);
}

function SheetBody({ onClose, title, description, children, footer, initialFocus, size = "auto", closeLabel = "Close", width, closing = false, onExited }:
  BottomSheetProps & { closing?: boolean; onExited?: () => void }) {
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  const scrim = useRef<HTMLDivElement>(null);
  useFocusTrap(panel, !closing, { onEscape: onClose, initial: initialFocus });
  useScrollLock(!closing);
  const drag = useDragDismiss({ direction: "down", onDismiss: onClose, disabled: closing });
  useEffect(() => {
    const el = panel.current;
    if (!closing || !el) return;
    const phone = window.matchMedia?.("(max-width: 680px)").matches ?? false;
    const from = getComputedStyle(el).transform;
    const start = from && from !== "none" ? from : "none";
    const frames = phone
      ? [{ transform: start }, { transform: "translateY(100%)" }]
      : [{ opacity: 1, transform: start }, { opacity: 0, transform: "translateY(8px) scale(0.98)" }];
    const anim = el.animate(frames, { duration: EXIT_MS, easing: "cubic-bezier(0.4, 0, 1, 1)", fill: "forwards" });
    const fade = scrim.current?.animate([{ opacity: 1 }, { opacity: 0 }], { duration: EXIT_MS, fill: "forwards" });
    const done = () => onExited?.();
    anim.addEventListener("finish", done);
    anim.addEventListener("cancel", done);
    // Safety net: never leave an invisible layer over the page.
    const t = window.setTimeout(done, EXIT_MS + 120);
    return () => {
      window.clearTimeout(t);
      anim.removeEventListener("finish", done);
      anim.removeEventListener("cancel", done);
      // Re-opened mid-exit: drop the exit frames so the sheet shows where it is.
      anim.cancel();
      fade?.cancel();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once when closing starts
  }, [closing]);
  const style = {
    ...(drag.offset ? { transform: `translateY(${drag.offset}px)`, transition: "none" } : {}),
    ...(width ? { ["--sheet-width" as string]: `${width}px` } : {}),
  };
  return (
    <div className={`kit-sheet-layer${closing ? " is-closing" : ""}`} inert={closing || undefined} aria-hidden={closing || undefined}>
      <div ref={scrim} className="kit-scrim" aria-hidden="true" onClick={onClose} data-testid="sheet-backdrop" />
      <div ref={panel} role="dialog" aria-modal="true" aria-labelledby={`${id}-t`} aria-describedby={description ? `${id}-d` : undefined}
        tabIndex={-1} className={`kit-sheet${size === "full" ? " kit-sheet-full" : ""}`} style={style}>
        <div className="kit-sheet-head" {...drag.handlers}>
          <span className="kit-sheet-handle" aria-hidden="true" />
          <div className="kit-sheet-titles">
            <h2 id={`${id}-t`} className="kit-sheet-title">{title}</h2>
            {description && <p id={`${id}-d`} className="kit-sheet-desc">{description}</p>}
          </div>
          <button type="button" className="kit-icon-btn kit-sheet-close" aria-label={closeLabel} onClick={onClose}>
            <span aria-hidden="true">×</span>
          </button>
        </div>
        <div className="kit-sheet-body">{children}</div>
        {footer && <div className="kit-sheet-foot">{footer}</div>}
      </div>
    </div>
  );
}

/** Alias: the same component reads better as "Dialog" on desktop-first screens. */
export const Dialog = BottomSheet;

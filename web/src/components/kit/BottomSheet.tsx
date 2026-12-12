"use client";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useFocusTrap, useScrollLock } from "./useFocusTrap";
import { useDragDismiss } from "./useDragDismiss";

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
 * scroll locked, focus returns to the opener. Rendered in a portal on <body>; nothing is mounted while closed. */
export function BottomSheet(props: BottomSheetProps) {
  // createPortal needs document: render nothing during server rendering and the first client pass.
  const [mounted, setMounted] = useState(false);
  // eslint-disable-next-line react-hooks/set-state-in-effect -- one-time client mount flag for the portal
  useEffect(() => setMounted(true), []);
  if (!props.open || !mounted) return null;
  return createPortal(<SheetBody {...props} />, document.body);
}

function SheetBody({ onClose, title, description, children, footer, initialFocus, size = "auto", closeLabel = "Close", width }: BottomSheetProps) {
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  useFocusTrap(panel, true, { onEscape: onClose, initial: initialFocus });
  useScrollLock(true);
  const drag = useDragDismiss({ direction: "down", onDismiss: onClose });
  const style = {
    ...(drag.offset ? { transform: `translateY(${drag.offset}px)`, transition: "none" } : {}),
    ...(width ? { ["--sheet-width" as string]: `${width}px` } : {}),
  };
  return (
    <div className="kit-sheet-layer">
      <div className="kit-scrim" aria-hidden="true" onClick={onClose} data-testid="sheet-backdrop" />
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

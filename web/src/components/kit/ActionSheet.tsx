"use client";
import Link from "next/link";
import { createContext, useContext, type ReactNode } from "react";
import type { GlyphName } from "@/lib/glyphs";
import { Glyph } from "../Glyph";
import { BottomSheet, type BottomSheetProps } from "./BottomSheet";

const InRadio = createContext(false);

/** A list of full-width rows for a sheet or menu: actions (`<ActionItem onClick|href>`), or a single choice
 * (`radio`: role="radiogroup", rows are role="radio" with a check mark). Rows are >= 52px tall. */
export function ActionList({ children, radio = false, label, className }: {
  children: ReactNode; radio?: boolean; label?: string; className?: string;
}) {
  const cls = `kit-action-list${className ? ` ${className}` : ""}`;
  if (radio) {
    return <InRadio.Provider value><div role="radiogroup" aria-label={label} className={cls}>{children}</div></InRadio.Provider>;
  }
  return <ul role="list" aria-label={label} className={cls}>{children}</ul>;
}

/** One row. Action rows: a button (`onClick`) or a link (`href`), optional kanji, `danger` in red, `hint` read to screen
 * readers only. In a `radio` list: `checked` marks the chosen row. `trailing` adds something at the row's end. */
export function ActionItem({ children, glyph, href, onClick, danger = false, hint, label, checked, pressed, expanded, trailing, disabled, className }: {
  children: ReactNode; glyph?: GlyphName; href?: string; onClick?: () => void; danger?: boolean; hint?: string; label?: string;
  checked?: boolean; pressed?: boolean; expanded?: boolean; trailing?: ReactNode; disabled?: boolean; className?: string;
}) {
  const radio = useContext(InRadio);
  const cls = `kit-action-item press${danger ? " is-danger" : ""}${className ? ` ${className}` : ""}`;
  const inner = (
    <>
      {glyph && <Glyph k={glyph} />}
      <span className="kit-action-text">{children}{hint && <span className="sr-only"> {hint}</span>}</span>
      {trailing}
      {radio && checked && <span aria-hidden="true" className="kit-action-check">✓</span>}
    </>
  );
  if (radio) {
    return <button type="button" role="radio" aria-checked={!!checked} className={cls} onClick={onClick} disabled={disabled} aria-label={label}>{inner}</button>;
  }
  return (
    <li>
      {href ? <Link className={cls} href={href} aria-label={label}>{inner}</Link>
        : <button type="button" className={cls} onClick={onClick} aria-label={label} disabled={disabled}
            aria-pressed={pressed} aria-expanded={expanded}>{inner}</button>}
    </li>
  );
}

/** A row that is not a control (e.g. "You reported this"): same height and indent as the rows around it. */
export function ActionNote({ children, glyph }: { children: ReactNode; glyph?: GlyphName }) {
  const radio = useContext(InRadio);
  const body = <>{glyph && <Glyph k={glyph} />}<span>{children}</span></>;
  return radio ? <p className="kit-action-note">{body}</p> : <li className="kit-action-note">{body}</li>;
}

/** A BottomSheet (dialog on desktop) whose body is an ActionList: the overflow "More" menu of a post, profile or chat. */
export function ActionSheet({ children, radio, listLabel, ...sheet }: BottomSheetProps & { radio?: boolean; listLabel?: string }) {
  return (
    <BottomSheet width={440} {...sheet}>
      <ActionList radio={radio} label={listLabel}>{children}</ActionList>
    </BottomSheet>
  );
}

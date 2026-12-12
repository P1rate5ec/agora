"use client";
import { useState } from "react";
import { WhenEnabled } from "./WhenEnabled";
import { Glyph } from "./Glyph";
import { BottomSheet, IconButton } from "./kit";
import "@/styles/chats.css";

/**
 * OPSEC P0-2: shown wherever group chat is offered. Group chat is readable by the server operators; Secure messages
 * are end-to-end encrypted. Never name the chat engine here. Secure messages are pointed to only while that module
 * is on for the member (a switched-off feature is never mentioned).
 *
 * Quiet by design: a member can fold it for this visit (kept in memory only, nothing stored), but it is never gone:
 * it folds into a one-line "Not end-to-end encrypted" chip that opens it again. `compact` (the inbox meta line and the
 * group page) starts as that chip and opens the full note in a sheet, so it costs no extra row.
 */
export const CHAT_PRIVACY_TEXT = "Private to the group — not end-to-end encrypted.";
export const CHAT_PRIVACY_SECURE_HINT = "Use Secure messages for sensitive work.";

let foldedThisVisit = false;
/** Tests: unfold the note again. */
export function resetChatPrivacyNote(): void {
  foldedThisVisit = false;
}

function Chip({ onClick, expanded }: { onClick: () => void; expanded: boolean }) {
  return (
    <button type="button" className="chat-note-chip" data-testid="chat-privacy" onClick={onClick} aria-expanded={expanded}>
      <Glyph k="protect" size="sm" />Not end-to-end encrypted
      <span className="sr-only">{CHAT_PRIVACY_TEXT}<WhenEnabled module="securemsg"> {CHAT_PRIVACY_SECURE_HINT}</WhenEnabled></span>
    </button>
  );
}

export function ChatPrivacyNote({ compact = false }: { compact?: boolean }) {
  const [folded, setFolded] = useState(foldedThisVisit);
  const [open, setOpen] = useState(false);
  const fold = (v: boolean) => { foldedThisVisit = v; setFolded(v); };
  if (compact) {
    return (
      <>
        <Chip onClick={() => setOpen(true)} expanded={open} />
        <BottomSheet open={open} onClose={() => setOpen(false)} title="Chat privacy" size="auto" width={440}
          footer={<div className="sheet-foot"><button type="button" className="btn btn-primary" onClick={() => setOpen(false)}>Got it</button></div>}>
          <div className="chat-note-sheet" role="note">
            <p>{CHAT_PRIVACY_TEXT}</p>
            <p className="small muted">Group and direct chats are only visible to the people in them, but they are not end-to-end
              encrypted, so the people who run this Agora server could read them.</p>
            <WhenEnabled module="securemsg"><p className="small">{CHAT_PRIVACY_SECURE_HINT}</p></WhenEnabled>
          </div>
        </BottomSheet>
      </>
    );
  }
  if (folded) return <Chip onClick={() => fold(false)} expanded={false} />;
  return (
    <div className="chat-note" role="note" data-testid="chat-privacy">
      <Glyph k="protect" size="sm" />
      <p>{CHAT_PRIVACY_TEXT}<WhenEnabled module="securemsg"> {CHAT_PRIVACY_SECURE_HINT}</WhenEnabled></p>
      <IconButton label="Fold the privacy note" icon={<span>×</span>} onClick={() => fold(true)} />
    </div>
  );
}

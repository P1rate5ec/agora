"use client";
import { useState } from "react";
import { WhenEnabled } from "./WhenEnabled";
import { Glyph } from "./Glyph";
import { IconButton } from "./kit";
import "@/styles/chats.css";

/**
 * OPSEC P0-2: shown wherever group chat is offered. Group chat is readable by the server operators; Secure messages
 * are end-to-end encrypted. Never name the chat engine here. Secure messages are pointed to only while that module
 * is on for the member (a switched-off feature is never mentioned).
 *
 * Quiet by design: a member can fold it for this visit (kept in memory only, nothing stored), but it is never gone:
 * it folds into a one-line "Not end-to-end encrypted" chip that opens it again.
 */
export const CHAT_PRIVACY_TEXT = "Private to the group — not end-to-end encrypted.";
export const CHAT_PRIVACY_SECURE_HINT = "Use Secure messages for sensitive work.";

let foldedThisVisit = false;
/** Tests: unfold the note again. */
export function resetChatPrivacyNote(): void {
  foldedThisVisit = false;
}

export function ChatPrivacyNote() {
  const [folded, setFolded] = useState(foldedThisVisit);
  const fold = (v: boolean) => { foldedThisVisit = v; setFolded(v); };
  if (folded) {
    return (
      <button type="button" className="chat-note-chip" data-testid="chat-privacy" onClick={() => fold(false)} aria-expanded={false}>
        <Glyph k="protect" size="sm" />Not end-to-end encrypted
        <span className="sr-only">{CHAT_PRIVACY_TEXT}</span>
      </button>
    );
  }
  return (
    <div className="chat-note" role="note" data-testid="chat-privacy">
      <Glyph k="protect" size="sm" />
      <p>{CHAT_PRIVACY_TEXT}<WhenEnabled module="securemsg"> {CHAT_PRIVACY_SECURE_HINT}</WhenEnabled></p>
      <IconButton label="Fold the privacy note" icon={<span>×</span>}onClick={() => fold(true)} />
    </div>
  );
}

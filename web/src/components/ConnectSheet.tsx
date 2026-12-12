"use client";
import { useRef, useState, type FormEvent } from "react";
import { Avatar, BottomSheet } from "@/components/kit";

/** Same limit as before the redesign (the API allows 600; the form keeps the stricter 500). */
export const NOTE_MAX = 500;

/** The connect form in a sheet: a short note, what happens after they accept, and the send button.
 * Sending a request is a human-only action on the API (an AI agent cannot send one for you). */
export function ConnectSheet({ open, name, userId, onClose, onSend }: {
  open: boolean; name: string; userId: string; onClose: () => void; onSend: (note: string) => void;
}) {
  const [note, setNote] = useState("");
  const area = useRef<HTMLTextAreaElement>(null);
  const noteId = `note-${userId}`;
  const formId = `connect-${userId}`;
  function submit(e: FormEvent) {
    e.preventDefault();
    onSend(note);
    setNote("");
  }
  return (
    <BottomSheet open={open} onClose={onClose} title={`Connect with ${name}`} initialFocus={area} width={520}
      footer={(
        <div className="dc-sheet-foot">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button type="submit" form={formId} className="btn btn-primary">Send request</button>
        </div>
      )}>
      <form id={formId} className="dc-connect" onSubmit={submit}>
        <div className="dc-connect-who">
          <Avatar name={name} userId={userId} size="md" />
          <span>{name}</span>
        </div>
        <div className="field">
          <label htmlFor={noteId}>Short note</label>
          <textarea id={noteId} ref={area} rows={4} maxLength={NOTE_MAX} value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="Say why you want to connect" aria-describedby={`${noteId}-n`} />
          <span id={`${noteId}-n`} className="dc-count small muted" aria-live="polite">
            {note.length > NOTE_MAX - 50 ? `${NOTE_MAX - note.length} characters left` : `Up to ${NOTE_MAX} characters, optional`}
          </span>
        </div>
        <ul className="dc-connect-info small muted">
          <li>If {name} accepts, Agora opens a private intro chat with starter questions and an optional short intro call.</li>
          <li>Only you can send this: AI agents cannot send connect requests on your behalf.</li>
        </ul>
      </form>
    </BottomSheet>
  );
}

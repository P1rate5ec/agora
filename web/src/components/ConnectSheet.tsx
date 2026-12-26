"use client";
import { useRef, useState, type FormEvent } from "react";
import { Avatar, BottomSheet } from "@/components/kit";

/** What the API allows (requests/router.py), the same as the phone app. */
export const NOTE_MAX = 600;

/** Three things that make a note worth answering: [button, the line it starts in the note]. */
const PROMPTS = [
  ["What caught your eye", "What caught my eye: "],
  ["What you hope for", "What I hope for: "],
  ["Time you have in mind", "Time I have in mind: "],
] as const;

/** `value` of a datetime-local input for `d`, in the member's own time zone. */
const localInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);

/** The connect form in a sheet: a short note, what happens after they accept, and the send button.
 * Sending a request is a human-only action on the API (an AI agent cannot send one for you). */
export function ConnectSheet({ open, name, userId, onClose, onSend }: {
  open: boolean; name: string; userId: string; onClose: () => void; onSend: (note: string, proposedTime?: string) => void;
}) {
  const [note, setNote] = useState("");
  const [when, setWhen] = useState("");
  const area = useRef<HTMLTextAreaElement>(null);
  const noteId = `note-${userId}`;
  const formId = `connect-${userId}`;
  function submit(e: FormEvent) {
    e.preventDefault();
    if (when) onSend(note, new Date(when).toISOString());
    else onSend(note);
    setNote("");
    setWhen("");
  }
  function start(line: string) {
    setNote((n) => `${n && !n.endsWith("\n") ? `${n}\n` : n}${line}`.slice(0, NOTE_MAX));
    area.current?.focus();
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
          <p className="dc-connect-info small muted">
            If {name} accepts, a private intro chat opens. AI agents cannot send connect requests for you.
          </p>
        </div>
        <div className="field">
          <label htmlFor={noteId}>Short note</label>
          <textarea id={noteId} ref={area} rows={4} maxLength={NOTE_MAX} value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="Say why you want to connect" aria-describedby={`${noteId}-n`} />
          <span id={`${noteId}-n`} className="dc-count small muted" aria-live="polite">
            {note.length > NOTE_MAX - 50 ? `${NOTE_MAX - note.length} characters left` : `Up to ${NOTE_MAX} characters, optional`}
          </span>
          <div className="dc-prompts" role="group" aria-label="Ideas for your note">
            {PROMPTS.map(([label, line]) => (
              <button key={label} type="button" className="btn btn-sm" onClick={() => start(line)}>{label}</button>
            ))}
          </div>
        </div>
        {/* Folded away: most requests go without a time, and an empty date field reads like something left undone. */}
        <details className="dc-when">
          <summary>Suggest a time to talk (optional)</summary>
          <input aria-label="Suggest a time to talk (optional)" type="datetime-local" min={open ? localInput(new Date()) : undefined} value={when}
            onChange={(e) => setWhen(e.target.value)} />
        </details>
      </form>
    </BottomSheet>
  );
}

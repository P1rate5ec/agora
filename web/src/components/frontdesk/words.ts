// The words the Front Desk uses for what the API sends as codes.
import type { Desk, DeskHead, NoteKind } from "@/lib/api/frontdesk";

export const KIND_LABELS: Record<NoteKind, string> = {
  protocol: "Protocol", reagent: "Reagent", instrument: "Instrument", parameter: "Setting or parameter", pitfall: "Pitfall",
  code_data: "Code or data", faq: "Question and answer", other: "Other",
};

/** Why a question waits for a person, in the author's words. An empty text: there is nothing to explain. */
export const WAITING_REASONS: Record<string, string> = {
  no_notes: "None of the notes readers may see cover this yet.",
  low_confidence: "The AI was not sure enough to answer.",
  needs_approval: "The AI wrote an answer. Nothing is sent until you approve it.",
  desk_budget: "The AI has reached this desk's limit for today.",
  ai_failed: "The AI could not answer.",
};

/** The public page is kept for up to a minute, so a change is not there at once. */
export const ON_PAGE_SOON = "It appears on the public page within about a minute.";

export const STATUS_LABELS: Record<Desk["status"], string> = {
  active: "Open", pending_verification: "Waiting for proof", taken_down: "Taken down", superseded: "Replaced",
};

export const authorsOf = (d: DeskHead): string => (Array.isArray(d.authors) ? d.authors.join(", ") : d.authors ?? "");
export const paperLine = (d: DeskHead): string => [authorsOf(d), d.year].filter(Boolean).join(" · ");
export const waitingText = (n: number): string => (n === 1 ? "1 question waits for you" : `${n} questions wait for you`);

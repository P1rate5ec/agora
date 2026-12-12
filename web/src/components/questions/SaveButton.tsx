"use client";
import { useRef, useState } from "react";
import { questions } from "@/lib/api/questions";
import { invalidate } from "@/lib/queryCache";
import { IconButton, pop, toast } from "@/components/kit";
import { errText } from "./parts";

/** Save for later, optimistic: flips at once and pops; rolls back with a toast if the server says no. Private: no
 * count is shown anywhere and the author is never told. */
export function SaveButton({ id, saved, title, className }: { id: string; saved: boolean; title: string; className?: string }) {
  const [on, setOn] = useState(saved);
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLSpanElement>(null);
  async function toggle() {
    const next = !on;
    setOn(next);
    if (next) pop(ref.current);
    setBusy(true);
    try {
      await questions.save(id, next);
      invalidate(["questions", "list"]);
      toast(next ? "Saved. Find it under Q&A, Saved." : "Removed from saved.");
    } catch (e) {
      setOn(!next);
      toast({ message: errText(e, "That did not save. Try again."), tone: "error" });
    } finally {
      setBusy(false);
    }
  }
  return (
    <span ref={ref} className={`q-save${on ? " is-on" : ""}${className ? ` ${className}` : ""}`}>
      <IconButton label={`Save for later: ${title}`} icon="shelf" pressed={on} disabled={busy} onClick={() => void toggle()} />
    </span>
  );
}

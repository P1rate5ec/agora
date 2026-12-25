"use client";
import { useState, type FormEvent } from "react";
import { toast } from "@/components/kit";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { assists, linkHref, problem } from "./api";
import { DraftFields, lengthNote, type Draft } from "./parts";
import { PersonPicker, type Person } from "./PersonPicker";

const EMPTY: Draft = { text: "", kind: "other", link: "" };

export function WriteForm({ start, onSent }: { start: Person | null; onSent: () => void }) {
  const limits = useApi(() => assists.limits(), []);
  const [picked, setPicked] = useState<Person | null | undefined>(undefined);
  const person = picked === undefined ? start : picked;
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function send(ev: FormEvent) {
    ev.preventDefault();
    const l = limits.data!;
    const text = draft.text.trim();
    const link = draft.link.trim();
    if (!person) return setErr("Choose who helped you.");
    if (!lengthNote(text.length, l).ok) return setErr(`Write between ${l.min_text} and ${l.max_text} characters.`);
    if (link && !linkHref(link)) return setErr("Fix the link, or leave it empty.");
    setBusy(true);
    setErr(null);
    try {
      await assists.give({ receiver_id: person.id, text, context_kind: draft.kind, ...(link ? { link } : {}) });
      toast(`Sent. ${person.name} decides whether it shows on their profile.`);
      setDraft(EMPTY);
      setPicked(null);
      limits.reload();
      onSent();
    } catch (x) {
      setErr(problem(x));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Async state={limits} skeleton="field">
      {(l) => (
        <form className="card stack" onSubmit={send} aria-label="Write a thank-you" noValidate>
          <PersonPicker value={person} onPick={setPicked} />
          <DraftFields draft={draft} onChange={setDraft} limits={l} />
          <p className="small muted" style={{ margin: 0 }}>
            It is signed with your name and sealed. They read it, then accept or decline it. You can correct or withdraw it until they do.
            {" "}You can send {l.left_today} more today, and one per person every {l.pair_cooldown_days} days.
          </p>
          {err && <p role="alert" className="alert alert-error">{err}</p>}
          <div><button className="btn btn-primary" disabled={busy || l.left_today === 0}>{busy ? "Sending…" : "Send thank-you"}</button></div>
          {l.left_today === 0 && <p className="small" style={{ margin: 0 }}>You have sent {l.per_day} today. Try again tomorrow.</p>}
        </form>
      )}
    </Async>
  );
}

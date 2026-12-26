"use client";
import { useState, type ReactNode } from "react";
import type { Room } from "./client";

export const LIST = { listStyle: "none", padding: 0, margin: 0 } as const;
export const errText = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong. Try again.");

export function Problem({ text }: { text: string | null }) {
  return text ? <p role="alert" className="alert alert-error">{text}</p> : null;
}

/** Runs one action at a time and keeps its error for the screen. `busy` is the name of the running one. */
export function useAction(after?: () => void) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function act(name: string, fn: () => Promise<unknown>): Promise<boolean> {
    setBusy(name);
    setError(null);
    try {
      await fn();
      return true;
    } catch (e) {
      setError(errText(e));
      return false;
    } finally {
      setBusy(null);
      after?.();  // also after a refusal: it often means that something changed meanwhile
    }
  }
  return { busy, error, setError, act };
}

/** What the room protects from, and what it does not. Shown before anything is stored. */
export function HonestNote({ className = "notice" }: { className?: string }) {
  return (
    <p className={className} role="note">
      The room keeps your files from the other group. It does not keep them from the people who run this Agora server: they
      could read files while the room exists. Do not bring patient data or other data that the law protects specially.
    </p>
  );
}

/** Why this member sees no buttons, when they have no say. */
export function NoSay({ room, what }: { room: Room; what: string }) {
  if (room.decides_for || room.managed) return null;
  return (
    <p className="small muted">
      {room.my_group_ids.length > 1 ? `You are in both groups, so you cannot ${what} for either of them.` : `Only an admin of your group can ${what}.`}
    </p>
  );
}

export function Part({ title, id, children }: { title: string; id: string; children: ReactNode }) {
  return <section className="card stack" aria-labelledby={id}><h2 id={id}>{title}</h2>{children}</section>;
}

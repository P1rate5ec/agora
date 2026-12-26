"use client";
// Small pieces shared by the three "between two sides" screens (Forgetful Referee, Score, Traveling Analysis).
import { useState, type ReactNode } from "react";
import { When } from "@/lib/format/When";
import { toast } from "@/components/kit";

/** Busy flag, error text and a runner for one action at a time. The error stays on the page until the next try. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function act(fn: () => Promise<void>, done?: string): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await fn();
      if (done) toast(done);
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "That did not work. Please try again.");
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, act, setError };
}

export function ActionError({ error }: { error: string | null }) {
  return error ? <p role="alert" className="alert alert-error">{error}</p> : null;
}

/** Where it runs and who could still look, in the server's words plus one sentence that is always true today. */
export function WhereItRuns({ info, standIn }: { info: { available: boolean; text: string }; standIn: boolean }) {
  if (!info.available) {
    return (
      <div className="card stack" role="note">
        <h2 className="kit-card-title">Not available on this server yet</h2>
        <p>{info.text}</p>
        <p className="muted small">You can still read anything you took part in before.</p>
      </div>
    );
  }
  return (
    <p className="notice" role="note">
      {info.text}{" "}
      {standIn ? "" : "The people who run Agora's servers could technically read what is on them while it is there, so keep out anything that must never leave your own machines."}
    </p>
  );
}

/** The one line that matters: whose turn it is. */
export function Turn({ yours, title, children }: { yours: boolean; title: string; children?: ReactNode }) {
  return (
    <section className={`card stack${yours ? " unread" : ""}`} aria-label="What happens now">
      <h2 className="kit-card-title">{title}</h2>
      {children}
    </section>
  );
}

export function TurnTag({ yours, waiting, over }: { yours: boolean; waiting: boolean; over: string }) {
  if (yours) return <span className="tag tag-new">Your turn</span>;
  return <span className="tag">{waiting ? "Waiting for them" : over}</span>;
}

export function Deadline({ at, text = "Ends by itself" }: { at: string | null; text?: string }) {
  return at ? <p className="small muted">{text} <When at={at} day />, and everything in it is erased.</p> : null;
}

/** A fingerprint (SHA-256): short on screen, copied in full. */
export function Fingerprint({ value, label }: { value: string; label: string }) {
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      toast("Copied");
    } catch {
      toast({ message: "Could not copy. Select the text instead.", tone: "error" });
    }
  }
  return (
    <span className="row">
      <span className="small muted">{label}</span>
      <code className="small" title={value} style={{ overflowWrap: "anywhere" }}>{value.slice(0, 12)}…{value.slice(-6)}</code>
      <button type="button" className="btn btn-sm btn-ghost" onClick={() => void copy()} aria-label={`Copy ${label.toLowerCase()}`}>Copy</button>
    </span>
  );
}

/** Numbered progress: done, now, later. */
export function Steps({ items, at }: { items: string[]; at: number }) {
  return (
    <ol className="row small" aria-label="Progress" style={{ listStyle: "none", padding: 0, margin: 0 }}>
      {items.map((label, i) => (
        <li key={label} className={`tag${i === at ? " tag-new" : ""}`} aria-current={i === at ? "step" : undefined}>
          <span aria-hidden>{i < at ? "✓" : i + 1}</span>{label}
          <span className="sr-only">{i < at ? " (done)" : i === at ? " (now)" : " (later)"}</span>
        </li>
      ))}
    </ol>
  );
}

export function sizeText(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** A table that scrolls sideways inside its own box on a phone. */
export function ScrollTable({ label, children }: { label: string; children: ReactNode }) {
  return <div role="region" aria-label={label} tabIndex={0} style={{ overflowX: "auto" }}>{children}</div>;
}

export function History({ items, words }: { items: { by: string; action: string; at: string }[]; words: Record<string, string> }) {
  const who: Record<string, string> = { you: "You", your_side: "Somebody on your side", other_side: "The other side", referee: "The referee",
    requester: "The sender", owner: "The data owner", agora: "Agora" };
  return (
    <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
      {items.filter((h) => words[h.action]).map((h, i) => (
        <li key={i} className="spread small"><span>{who[h.by] ?? "Somebody"} {words[h.action]}</span><span className="muted"><When at={h.at} /></span></li>
      ))}
    </ul>
  );
}

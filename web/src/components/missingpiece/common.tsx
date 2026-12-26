"use client";
// Small shared pieces for Missing Piece, Opportunities, Replicate This and Pilot Match.
import Link from "next/link";
import { useCallback, useState, type ReactNode } from "react";
import { useSearchParams } from "next/navigation";
import { BlockReport } from "@/components/BlockReport";
import { Avatar, EmptyState, ErrorState, Skeleton, toast } from "@/components/kit";
import { useApi } from "@/lib/useApi";
import "./missingpiece.css";

/** The server's own reason as a sentence, else `fallback`. */
export function errText(e: unknown, fallback = "That did not work. Try again."): string {
  const m = e instanceof Error ? e.message.trim() : "";
  if (!m) return fallback;
  const s = m.charAt(0).toUpperCase() + m.slice(1);
  return /[.!?]$/.test(s) ? s : `${s}.`;
}

/** Runs one action at a time; a refusal is shown in a toast. True when it worked. */
export function useAct(): [boolean, (fn: () => Promise<unknown>, done?: string) => Promise<boolean>] {
  const [busy, setBusy] = useState(false);
  const act = useCallback(async (fn: () => Promise<unknown>, done?: string) => {
    setBusy(true);
    try {
      await fn();
      if (done) toast({ message: done, tone: "success" });
      return true;
    } catch (e) {
      toast({ message: errText(e), tone: "error" });
      return false;
    } finally {
      setBusy(false);
    }
  }, []);
  return [busy, act];
}

/** The chosen tab, kept in the address (?tab=) so a link or the back button opens the same one. */
export function useTab<T extends string>(ids: readonly T[], fallback: T): [T, (t: string) => void] {
  const wanted = useSearchParams().get("tab");
  const [seen, setSeen] = useState(wanted);
  const [tab, setTab] = useState<T>(ids.find((i) => i === wanted) ?? fallback);
  if (wanted !== seen) {  // the address changed under us (a notification link): follow it
    setSeen(wanted);
    setTab(ids.find((i) => i === wanted) ?? fallback);
  }
  const choose = (t: string) => {
    setTab(t as T);
    window.history.replaceState(null, "", `${window.location.pathname}?tab=${t}`);
  };
  return [tab, choose];
}

/** A person: avatar and a name that opens their profile. Without an id or a name it is plain text. */
export function PersonLine({ id, name, children }: { id?: string | null; name?: string | null; children?: ReactNode }) {
  return (
    <div className="mp-person">
      <Avatar name={name ?? "?"} userId={id ?? undefined} size="sm" />
      <div className="mp-person-text">
        <PersonLink id={id} name={name} />
        {children && <span className="small muted">{children}</span>}
      </div>
    </div>
  );
}
export function PersonLink({ id, name }: { id?: string | null; name?: string | null }) {
  if (!name) return <strong>Someone on Agora</strong>;
  return <strong>{id ? <Link href={`/profile/${encodeURIComponent(id)}`}>{name}</Link> : name}</strong>;
}

/** Block, mute, restrict and report, folded away: always there, never the loudest thing on the page. */
export function Safety({ id, name }: { id: string; name?: string | null }) {
  const who = name ?? "this person";
  return (
    <details className="mp-details">
      <summary className="small muted">Block or report {who}</summary>
      <BlockReport targetType="user" targetId={id} userId={id} name={who} />
    </details>
  );
}

/** Someone else's words: line breaks kept, never HTML. */
export function PlainText({ text, clamp = false }: { text: string; clamp?: boolean }) {
  return text.trim() ? <p className={`mp-text${clamp ? " is-clamped" : ""}`}>{text}</p> : null;
}

/** Label and value rows; empty values are left out. */
export function Facts({ rows }: { rows: [string, ReactNode][] }) {
  const shown = rows.filter(([, v]) => v !== null && v !== undefined && v !== "" && v !== false);
  if (!shown.length) return null;
  return <dl className="mp-facts">{shown.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

/** A link a member typed: opens in a new tab, passes nothing on, and shows where it goes. */
export function OutLink({ url, label }: { url: string; label: string }) {
  let host = "";
  try { host = new URL(url).hostname; } catch { return null; }
  if (!/^https?:\/\//i.test(url)) return null;
  return <a href={url} target="_blank" rel="noopener noreferrer nofollow">{label} <span className="muted">({host})</span></a>;
}

const PAGE = 30;
/** A list from a paged API (30 at a time) with loading, error, empty and "Show more". `version` reloads it. */
export function PagedList<T>({ load, version = 0, label, empty, keyOf, children }: {
  load: (offset: number) => Promise<T[]>; version?: number; label: string; empty: ReactNode; keyOf: (row: T) => string;
  children: (row: T, reload: () => void) => ReactNode;
}) {
  const first = useApi(() => load(0), [version]);
  const [more, setMore] = useState<{ base: T[] | undefined; rows: T[]; end: boolean }>({ base: undefined, rows: [], end: false });
  const [busy, act] = useAct();
  if (first.error) return <ErrorState message={errText(new Error(first.error))} onRetry={first.reload} />;
  if (first.loading || !first.data) return <Skeleton variant="card" count={3} label={`Loading ${label.toLowerCase()}`} />;
  const extra = more.base === first.data ? more : { base: first.data, rows: [], end: first.data.length < PAGE };  // a reload starts over
  const seen = new Set<string>();
  const rows = [...first.data, ...extra.rows].filter((r) => !seen.has(keyOf(r)) && seen.add(keyOf(r)));
  if (!rows.length) return <>{empty}</>;
  return (
    <>
      <ul className="mp-list" aria-label={label}>{rows.map((r) => <li key={keyOf(r)}>{children(r, first.reload)}</li>)}</ul>
      {!extra.end && (
        <button type="button" className="btn mp-more" disabled={busy} onClick={() => act(async () => {
          const next = await load(first.data!.length + extra.rows.length);
          setMore({ base: first.data, rows: [...extra.rows, ...next], end: next.length < PAGE });
        })}>{busy ? "Loading…" : "Show more"}</button>
      )}
    </>
  );
}

export { EmptyState };

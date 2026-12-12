"use client";
// The public group directory (plan Phase 2 item 6). Only groups their admins made public are listed; private groups
// are reached through an invite. Asking to join sends a request that an admin approves; the card shows "Request
// pending" at once and goes back if the request fails.
import { useEffect, useState } from "react";
import { groups, type ExploreResult, type MembershipState } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";
import { EmptyState, ErrorState, Skeleton, toast } from "@/components/kit";
import { Glyph } from "@/components/Glyph";
import { GroupPreviewCard } from "./JoinPreview";
import "@/styles/chats.css";

export const DEBOUNCE_MS = 150;

export function GroupDirectory({ initialQuery = "" }: { initialQuery?: string }) {
  const [text, setText] = useState(initialQuery);
  const [q, setQ] = useState(initialQuery.trim());
  const [busy, setBusy] = useState<string | null>(null);
  const [mine, setMine] = useState<Record<string, MembershipState>>({});
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [text]);
  const res = useApi<ExploreResult>(() => groups.explore(q), [q]);

  async function ask(id: string) {
    const name = res.data?.groups.find((g) => g.id === id)?.name ?? "the group";
    setBusy(id);
    setErr(null);
    setMine((m) => ({ ...m, [id]: "pending" }));
    try {
      await groups.requestJoin(id, "");
      toast({ message: `Request sent to ${name}. A group admin will answer.`, tone: "success" });
    } catch (e) {
      setMine((m) => { const n = { ...m }; delete n[id]; return n; });
      setErr(e instanceof Error ? e.message : "Could not send the request");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="stack">
      <form role="search" aria-label="Search public groups" className="gdir-search" onSubmit={(e) => { e.preventDefault(); setQ(text.trim()); }}>
        <Glyph k="search" size="sm" />
        <label htmlFor="explore-q" className="sr-only">Search public groups</label>
        <input id="explore-q" type="search" value={text} onChange={(e) => setText(e.target.value)}
          placeholder="Topic, method or name" autoComplete="off" />
      </form>
      <p className="small muted flush">
        Only groups whose admins chose to list them appear here. Private groups never do: you join those with an invite.
      </p>
      {err && <p role="alert" className="alert alert-error">Could not send the request: {err}</p>}
      {res.error ? (
        <ErrorState message={`Could not load groups: ${res.error}`} onRetry={res.reload} />
      ) : res.loading || !res.data ? (
        <Skeleton variant="card" count={3} />
      ) : res.data.groups.length === 0 ? (
        q ? <EmptyState glyph="search" title="No match" text={`No public group matches “${q}”.`}
              actions={[{ label: "Clear search", onClick: () => { setText(""); setQ(""); } }, { label: "Start a group", href: "/chats" }]} />
          : <EmptyState glyph="group" title="No public groups yet" text="Start one from Chats & groups and make it public."
              actions={[{ label: "Start a group", href: "/chats" }]} />
      ) : (
        <>
          <h2 className="sr-only">Public groups</h2>
          <p className="small muted flush" aria-live="polite">{res.data.total} {res.data.total === 1 ? "group" : "groups"}</p>
          <ul className="gdir-grid" aria-label="Public groups">
            {res.data.groups.map((g) => (
              <li key={g.id}><GroupPreviewCard card={{ ...g, my_state: mine[g.id] ?? g.my_state }} onAsk={ask} busy={busy === g.id} /></li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

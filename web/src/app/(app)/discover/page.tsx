"use client";
import { useState } from "react";
import { matching, requests } from "@/lib/api";
import type { Suggestion } from "@/lib/api/matching";
import { useQuery } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { Async, PageHeader } from "@/components/ui";
import { EmptyState, PullToRefresh, prefersReducedMotion, toast } from "@/components/kit";
import { SuggestionCard, type LeaveDir } from "@/components/SuggestionCard";
import { UNDO_MS, useDeferredCommit, usePhoneWidth } from "@/components/useDeferredCommit";
import { Glyph } from "@/components/Glyph";
import { CollisionCard } from "./CollisionCard";
import { SavedList } from "./SavedList";
import "@/styles/discover.css";

const LEAVE_MS = 220;
const errText = (e: unknown, fallback: string) => (e instanceof Error && e.message ? e.message : fallback);

export default function DiscoverPage() {
  const list = useQuery(["matching", "suggestions"], () => matching.suggestions());
  const collision = useQuery(["matching", "collision"], () => matching.collision());
  const saved = useQuery(["matching", "saved"], () => matching.saved());
  const phone = usePhoneWidth();
  const [view, setView] = useState<"stack" | "list">("stack");
  // Cards taken off the screen while their action waits (undo window) or is sent; restored on undo or failure.
  const [gone, setGone] = useState<ReadonlySet<string>>(new Set());
  const [leaving, setLeaving] = useState<Record<string, LeaveDir>>({});
  const [savedExtra, setSavedExtra] = useState<Suggestion[]>([]);
  const [collisionBusy, setCollisionBusy] = useState(false);
  const deferred = useDeferredCommit();

  const hide = (id: string) => setGone((g) => new Set(g).add(id));
  const show = (id: string) => setGone((g) => { const n = new Set(g); n.delete(id); return n; });

  /** Plays the fly-out, then takes the card away and runs `then` (skipped under reduced motion). */
  function leave(s: Suggestion, dir: LeaveDir, then: () => void) {
    if (leaving[s.user_id]) return;
    const done = () => {
      setLeaving((l) => { const n = { ...l }; delete n[s.user_id]; return n; });
      hide(s.user_id);
      then();
    };
    if (prefersReducedMotion()) { done(); return; }
    setLeaving((l) => ({ ...l, [s.user_id]: dir }));
    setTimeout(done, LEAVE_MS);
  }

  // Skip and save cannot be undone on the server, so the call is sent when the undo toast closes (its onClose).
  function act(s: Suggestion, kind: "save" | "skip") {
    leave(s, kind === "save" ? "right" : "left", () => {
      if (kind === "save") setSavedExtra((x) => [s, ...x.filter((y) => y.user_id !== s.user_id)]);
      const dropExtra = () => setSavedExtra((x) => x.filter((y) => y.user_id !== s.user_id));
      const commit = deferred.schedule(s.user_id, () => {
        (kind === "save" ? matching.save(s.user_id) : matching.skip(s.user_id))
          .then(() => { if (kind === "save") { invalidate(["matching", "saved"]); dropExtra(); } })
          .catch((e) => {
            show(s.user_id);
            dropExtra();
            toast({ message: errText(e, `Could not ${kind} ${s.display_name}. Try again.`), tone: "error" });
          });
      });
      toast({
        message: kind === "save" ? `Saved ${s.display_name} for later.` : `Skipped ${s.display_name}.`,
        tone: "success", duration: UNDO_MS, onClose: commit,
        action: {
          label: "Undo",
          onAction: () => {
            if (!deferred.cancel(s.user_id)) { toast(`Too late to undo: ${s.display_name} was already ${kind === "save" ? "saved" : "skipped"}.`); return; }
            show(s.user_id);
            dropExtra();
          },
        },
      });
    });
  }

  function connect(s: Suggestion, note: string) {
    leave(s, "up", () => {
      requests.send(s.user_id, note)
        .then(() => {
          invalidate(["requests"]);
          toast({ message: `Request sent to ${s.display_name}.`, tone: "success" });
        })
        .catch((e) => {
          show(s.user_id);
          toast({ message: errText(e, `Could not send your request to ${s.display_name}.`), tone: "error" });
        });
    });
  }

  async function toggleCollision(on: boolean) {
    setCollisionBusy(true);
    try {
      await matching.collisionOptIn(on);
      collision.reload();
      if (on) toast({ message: "You are in. One intro a week, in a field far from yours.", tone: "success" });
      else toast.undo("Weekly intros stopped.", () => { void toggleCollision(true); });
    } catch (e) {
      toast({ message: errText(e, "Could not change your weekly intros. Try again."), tone: "error" });
    } finally {
      setCollisionBusy(false);
    }
  }

  const refresh = async () => { list.reload(); collision.reload(); saved.reload(); };
  const stack = phone && view === "stack";

  return (
    <div className="dc-page">
      <PageHeader title="Discover" subtitle="People whose work fits yours, including in other fields." />
      <PullToRefresh onRefresh={refresh}>
        <Async state={collision} skeleton="card" skeletonCount={1}>
          {(st) => <CollisionCard st={st} busy={collisionBusy} onToggle={(on) => { void toggleCollision(on); }} />}
        </Async>
        <div className="dc-bar">
          <h2 className="dc-section-h"><Glyph k="seek" />Suggestions</h2>
          {phone && (
            <button type="button" className="dc-quiet" aria-pressed={view === "list"}
              onClick={() => setView((v) => (v === "stack" ? "list" : "stack"))}>
              {view === "stack" ? "Show as list" : "Show as cards"}
            </button>
          )}
        </div>
        <Async state={list} skeleton="card" skeletonCount={2}>
          {(items) => (
            <Deck items={items.filter((s) => !gone.has(s.user_id))} stack={stack} leaving={leaving}
              onSave={(s) => act(s, "save")} onSkip={(s) => act(s, "skip")} onConnect={connect} onReload={list.reload} />
          )}
        </Async>
        <SavedList saved={saved} extra={savedExtra} />
      </PullToRefresh>
    </div>
  );
}

function Deck({ items, stack, leaving, onSave, onSkip, onConnect, onReload }: {
  items: Suggestion[]; stack: boolean; leaving: Record<string, LeaveDir>;
  onSave: (s: Suggestion) => void; onSkip: (s: Suggestion) => void; onConnect: (s: Suggestion, note: string) => void; onReload: () => void;
}) {
  if (items.length === 0) {
    return (
      <EmptyState glyph="seek" title="You are all caught up"
        text="New suggestions arrive as people join and profiles change. A fuller profile brings better matches."
        actions={[{ label: "Check again", onClick: onReload }, { label: "Improve your profile", href: "/profile" }]} />
    );
  }
  return (
    <div className="dc-deck-wrap">
      {stack && <p className="dc-count" aria-live="polite">{items.length} to go · swipe right to save, left to skip</p>}
      <div className={`dc-deck${stack ? " is-stack" : ""}`} data-more={stack && items.length > 2 ? "" : undefined}>
        {items.map((s, i) => (
          <SuggestionCard key={s.user_id} s={s} onSave={onSave} onSkip={onSkip} onConnect={onConnect}
            swipe={stack && i === 0} behind={stack && i > 0} leaving={leaving[s.user_id] ?? null} />
        ))}
      </div>
    </div>
  );
}

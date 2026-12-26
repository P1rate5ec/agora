"use client";
import Link from "next/link";
import { askAgainMessage } from "@/lib/askAgain";
import { useEffect, useState } from "react";
import { matching, requests } from "@/lib/api";
import type { Suggestion } from "@/lib/api/matching";
import { useQuery } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { Async, PageHeader } from "@/components/ui";
import { WhenEnabled } from "@/components/WhenEnabled";
import { PullToRefresh, SectionHeading, prefersReducedMotion, toast } from "@/components/kit";
import type { LeaveDir } from "@/components/SuggestionCard";
import { usePhoneWidth } from "@/components/useDeferredCommit";
import { CollisionCard } from "./CollisionCard";
import { ColleaguesRow } from "./ColleaguesRow";
import { MatchQuestions } from "./MatchQuestions";
import { SavedList } from "./SavedList";
import { Deck } from "./Deck";
import "@/styles/discover.css";

const LEAVE_MS = 220;
const UNDO_MS = 6000;
/** The swipe hint shows on the first visit only. A flag about this device, nothing about other members. */
const HINT_KEY = "agora.discover.swipeHint";
const errText = (e: unknown, fallback: string) => (e instanceof Error && e.message ? e.message : fallback);

function useFirstVisitHint(): boolean {
  const [show, setShow] = useState(false);
  useEffect(() => {
    try {
      if (window.localStorage.getItem(HINT_KEY)) return;
      window.localStorage.setItem(HINT_KEY, "seen");
    } catch { /* storage off: show it every time, harmless */ }
    // eslint-disable-next-line react-hooks/set-state-in-effect -- read once after mount (no storage on the server)
    setShow(true);
  }, []);
  return show;
}

export default function DiscoverPage() {
  const list = useQuery(["matching", "suggestions"], () => matching.suggestions());
  const collision = useQuery(["matching", "collision"], () => matching.collision());
  const saved = useQuery(["matching", "saved"], () => matching.saved());
  const colleagues = useQuery(["matching", "colleagues"], () => matching.colleagues());
  const answers = useQuery(["matching", "answers"], () => matching.answers());
  const phone = usePhoneWidth();
  const hint = useFirstVisitHint();
  const [view, setView] = useState<"stack" | "list">("stack");
  // Cards taken off the screen while their call runs; restored on undo or failure.
  const [gone, setGone] = useState<ReadonlySet<string>>(new Set());
  const [leaving, setLeaving] = useState<Record<string, LeaveDir>>({});
  // Saved people shown at once, before the saved list reloads.
  const [savedExtra, setSavedExtra] = useState<Suggestion[]>([]);
  const [unsaved, setUnsaved] = useState<ReadonlySet<string>>(new Set());
  const [collisionBusy, setCollisionBusy] = useState(false);
  // People skipped on this page: never shown again as the big weekly card, even before the server answers again.
  const [skipped, setSkipped] = useState<ReadonlySet<string>>(new Set());
  const setSkippedFlag = (id: string, on: boolean) =>
    setSkipped((k) => { const n = new Set(k); if (on) n.add(id); else n.delete(id); return n; });
  // Cards just brought back by Undo: they settle in with a short scale/fade instead of popping into place.
  const [back, setBack] = useState<ReadonlySet<string>>(new Set());

  // Skips, saves and requests on their way: an empty list says why only once the server knows about them.
  const [sending, setSending] = useState(0);
  const settle = () => setSending((n) => n - 1);

  const hide = (id: string) => setGone((g) => new Set(g).add(id));
  const show = (id: string) => {
    setGone((g) => { const n = new Set(g); n.delete(id); return n; });
    if (prefersReducedMotion()) return;
    setBack((b) => new Set(b).add(id));
    setTimeout(() => setBack((b) => { const n = new Set(b); n.delete(id); return n; }), LEAVE_MS + 40);
  };
  const dropExtra = (id: string) => setSavedExtra((x) => x.filter((y) => y.user_id !== id));
  const setUnsavedFlag = (id: string, on: boolean) =>
    setUnsaved((u) => { const n = new Set(u); if (on) n.add(id); else n.delete(id); return n; });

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

  /** Save or skip is sent at once; the toast's Undo calls the server's undo (DELETE) and brings the card back. */
  function act(s: Suggestion, kind: "save" | "skip") {
    const name = s.display_name;
    leave(s, kind === "save" ? "right" : "left", () => {
      if (kind === "save") { setUnsavedFlag(s.user_id, false); setSavedExtra((x) => [s, ...x.filter((y) => y.user_id !== s.user_id)]); }
      else setSkippedFlag(s.user_id, true);
      let failed = false;
      setSending((n) => n + 1);
      const call = kind === "save" ? matching.save(s.user_id) : matching.skip(s.user_id);
      call.catch((e) => {
        failed = true;
        show(s.user_id);
        dropExtra(s.user_id);
        if (kind === "skip") setSkippedFlag(s.user_id, false);
        toast({ message: errText(e, `Could not ${kind} ${name}. Try again.`), tone: "error" });
      }).finally(settle);
      toast({
        message: kind === "save" ? `Saved ${name} for later.` : `Skipped ${name}.`,
        tone: "success", duration: UNDO_MS,
        action: {
          label: "Undo",
          onAction: () => {
            if (failed) return;
            show(s.user_id);
            dropExtra(s.user_id);
            if (kind === "skip") setSkippedFlag(s.user_id, false);
            void call.then((): Promise<unknown> => (kind === "save" ? matching.unsave(s.user_id) : matching.unskip(s.user_id)))
              .then(() => { if (kind === "save") invalidate(["matching", "saved"]); })
              .catch((e) => {
                hide(s.user_id);
                if (kind === "skip") setSkippedFlag(s.user_id, true);
                toast({ message: errText(e, `Could not undo. ${name} stays ${kind === "save" ? "saved" : "skipped"}.`), tone: "error" });
              });
          },
        },
      });
    });
  }

  /** Remove someone from Saved for later (with undo). */
  function unsave(s: Suggestion) {
    setUnsavedFlag(s.user_id, true);
    dropExtra(s.user_id);
    const call = matching.unsave(s.user_id).then(() => { invalidate(["matching", "saved"], ["matching", "suggestions"]); });
    call.catch((e) => {
      setUnsavedFlag(s.user_id, false);
      toast({ message: errText(e, `Could not remove ${s.display_name}. Try again.`), tone: "error" });
    });
    toast({
      message: `Removed ${s.display_name} from saved.`, duration: UNDO_MS,
      action: {
        label: "Undo",
        onAction: () => {
          setUnsavedFlag(s.user_id, false);
          void call.then(() => matching.save(s.user_id)).then(() => invalidate(["matching", "saved"]))
            .catch((e) => { setUnsavedFlag(s.user_id, true); toast({ message: errText(e, "Could not undo."), tone: "error" }); });
        },
      },
    });
  }

  function connect(s: Suggestion, note: string, proposedTime?: string) {
    leave(s, "up", () => {
      setSending((n) => n + 1);
      (proposedTime ? requests.send(s.user_id, note, proposedTime) : requests.send(s.user_id, note))
        .then(() => {
          invalidate(["requests"]);
          toast({ message: `Request sent to ${s.display_name}.`, tone: "success" });
        })
        .catch((e) => {
          show(s.user_id);
          const later = askAgainMessage(e, s.display_name);
          toast(later ?? { message: errText(e, `Could not send your request to ${s.display_name}.`), tone: "error" });
        })
        .finally(settle);
    });
  }

  /** "Bring back the people you skipped", on the empty list: also those skipped a moment ago on this page. */
  function restoreSkipped() {
    setGone((g) => new Set([...g].filter((id) => !skipped.has(id))));
    setSkipped(new Set());
    list.reload();
    collision.reload();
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

  const refresh = async () => { list.reload(); collision.reload(); saved.reload(); colleagues.reload(); };
  const stack = phone && view === "stack";
  // The queue keeps the API's order (best match first) at every width. The Collision of the Week comes after the first
  // card, so it never pushes the closest match below the fold; when that person is also a suggestion, their card
  // carries the badge and the weekly card shrinks to a one-line strip (no second big card for the same person).
  const featured = collision.data?.collision?.user_id;
  const queue = (list.data ?? []).filter((s) => !gone.has(s.user_id));
  const savedCount = savedTotal(saved.data, savedExtra, unsaved);
  const weekly = collision.error ? null : (
    <Async state={collision} skeleton="row" skeletonCount={1}>
      {(st) => (
        <CollisionCard st={featured && skipped.has(featured) ? { ...st, collision: null } : st}
          busy={collisionBusy} compact={phone}
          inQueue={!!featured && queue.some((s) => s.user_id === featured)} onToggle={(on) => { void toggleCollision(on); }} />
      )}
    </Async>
  );
  const jumpToSaved = () => {
    const h = document.getElementById("saved-h");
    if (!h) return;
    h.setAttribute("tabindex", "-1");
    h.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start" });
    h.focus({ preventScroll: true });
  };

  return (
    <div className="dc-page">
      <PageHeader title="Discover" subtitle="People whose work fits yours, including in other fields." />
      <PullToRefresh onRefresh={refresh}>
        <SectionHeading glyph="seek" id="dc-suggestions-h" className="dc-bar"
          action={(
            <>
              <button type="button" className="dc-view-toggle press" onClick={jumpToSaved}
                aria-label={savedCount ? `Saved for later, ${savedCount}` : "Saved for later"}>
                Saved{savedCount > 0 && <span className="dc-saved-count" aria-hidden="true">{savedCount}</span>}
              </button>
              {phone && queue.length > 1 && (
                <button type="button" className="dc-view-toggle press" aria-pressed={view === "list"}
                  aria-label={view === "stack" ? "Show as list" : "Show as cards"}
                  onClick={() => setView((v) => (v === "stack" ? "list" : "stack"))}>
                  {view === "stack" ? "List" : "Cards"}
                </button>
              )}
            </>
          )}>
          Suggestions
        </SectionHeading>
        <Async state={list} skeleton="card" skeletonCount={phone ? 1 : 2}>
          {(items) => (
            <Deck items={items.filter((s) => !gone.has(s.user_id))} stack={stack} leaving={leaving} back={back}
              featured={featured} after={weekly} hint={hint} onSave={(s) => act(s, "save")} onSkip={(s) => act(s, "skip")}
              onConnect={connect} onReload={list.reload} onRestored={restoreSkipped} settled={sending === 0} />
          )}
        </Async>
        <WhenEnabled module="missingpiece"><p className="muted">Stuck on something? <Link href="/missing-piece/new">Ask the people who can help</Link></p></WhenEnabled>
        {/* Only under a list that has arrived: drawn earlier, they are pushed down by it (layout shift). */}
        {(list.data !== undefined || !!list.error) && (
          <>
            <ColleaguesRow state={colleagues} />
            <MatchQuestions state={answers} onSaved={() => { answers.reload(); list.reload(); }} />
            <SavedList saved={saved} extra={savedExtra} removed={unsaved} onRemove={unsave} />
          </>
        )}
      </PullToRefresh>
    </div>
  );
}

/** How many people Saved for later shows (fresh saves included, removed ones not). */
function savedTotal(data: Suggestion[] | undefined, extra: Suggestion[], removed: ReadonlySet<string>): number {
  const ids = new Set([...extra, ...(data ?? [])].map((s) => s.user_id));
  for (const id of removed) ids.delete(id);
  return ids.size;
}

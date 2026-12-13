"use client";
import { useEffect, useState } from "react";
import { matching, requests } from "@/lib/api";
import type { Suggestion } from "@/lib/api/matching";
import { useQuery } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { Async, PageHeader } from "@/components/ui";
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

  const hide = (id: string) => setGone((g) => new Set(g).add(id));
  const show = (id: string) => setGone((g) => { const n = new Set(g); n.delete(id); return n; });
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
      let failed = false;
      const call = kind === "save" ? matching.save(s.user_id) : matching.skip(s.user_id);
      call.catch((e) => {
        failed = true;
        show(s.user_id);
        dropExtra(s.user_id);
        toast({ message: errText(e, `Could not ${kind} ${name}. Try again.`), tone: "error" });
      });
      toast({
        message: kind === "save" ? `Saved ${name} for later.` : `Skipped ${name}.`,
        tone: "success", duration: UNDO_MS,
        action: {
          label: "Undo",
          onAction: () => {
            if (failed) return;
            show(s.user_id);
            dropExtra(s.user_id);
            void call.then((): Promise<unknown> => (kind === "save" ? matching.unsave(s.user_id) : matching.unskip(s.user_id)))
              .then(() => { if (kind === "save") invalidate(["matching", "saved"]); })
              .catch((e) => {
                hide(s.user_id);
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

  const refresh = async () => { list.reload(); collision.reload(); saved.reload(); colleagues.reload(); };
  const stack = phone && view === "stack";
  // Collision of the Week is shown above: the same person is not also the first card of the queue (M38).
  const featured = collision.data?.collision?.user_id;
  const queue = (list.data ?? []).filter((s) => !gone.has(s.user_id) && s.user_id !== featured);

  return (
    <div className="dc-page">
      <PageHeader title="Discover" subtitle="People whose work fits yours, including in other fields." />
      <PullToRefresh onRefresh={refresh}>
        {/* The weekly intro is optional: when it fails to load, the suggestions below carry the error (one box, not three). */}
        {!collision.error && (
          <Async state={collision} skeleton="card" skeletonCount={1}>
            {(st) => <CollisionCard st={st} busy={collisionBusy} onToggle={(on) => { void toggleCollision(on); }} />}
          </Async>
        )}
        <SectionHeading glyph="seek" id="dc-suggestions-h" className="dc-bar"
          action={phone && queue.length > 1 ? (
            <button type="button" className="dc-view-toggle press" aria-pressed={view === "list"}
              onClick={() => setView((v) => (v === "stack" ? "list" : "stack"))}>
              {view === "stack" ? "Show as list" : "Show as cards"}
            </button>
          ) : undefined}>
          Suggestions
        </SectionHeading>
        <Async state={list} skeleton="card" skeletonCount={phone ? 1 : 2}>
          {(items) => (
            <Deck items={items.filter((s) => !gone.has(s.user_id) && s.user_id !== featured)} stack={stack} leaving={leaving}
              hint={hint} onSave={(s) => act(s, "save")} onSkip={(s) => act(s, "skip")} onConnect={connect} onReload={list.reload} />
          )}
        </Async>
        <ColleaguesRow state={colleagues} />
        <MatchQuestions state={answers} onSaved={() => { answers.reload(); list.reload(); }} />
        <SavedList saved={saved} extra={savedExtra} removed={unsaved} onRemove={unsave} />
      </PullToRefresh>
    </div>
  );
}

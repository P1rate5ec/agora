"use client";
// Staff: appeals members filed against moderator actions (their side is Settings > Account status). A different
// moderator than the one who acted decides; the server refuses otherwise and every view and decision is written to
// the staff audit trail.
import { moderation, type StaffAppeal } from "@/lib/api/moderation";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { REASON_LABELS } from "@/lib/api/safety";
import { EmptyState, ErrorState, Skeleton } from "@/components/kit";
import { timeAgo } from "@/components/ui";
import { Id, StaffAction } from "./staffKit";

function plain(e: unknown): string {
  const m = e instanceof ApiError ? e.message : "";
  if (/another moderator must decide|your own appeal/i.test(m)) return "Another moderator must decide this one: you took or proposed the action it is about.";
  if (/already decided/i.test(m)) return "Someone already decided this appeal. Reload the list.";
  return "";
}

export function Appeals() {
  const q = useApi(() => moderation.appeals());
  if (q.error) return <ErrorState message="Could not load appeals." onRetry={q.reload} />;
  if (q.loading || !q.data) return <Skeleton variant="card" count={2} label="Loading appeals" />;
  if (q.data.length === 0) return <EmptyState glyph="protect" title="No open appeals" text="When a member appeals a moderator decision, it shows here." />;
  return (
    <ul className="plain stack" aria-label="Open appeals">
      {q.data.map((a) => <li key={a.id}><AppealCard appeal={a} onDone={() => q.setData((cur) => (cur ?? []).filter((x) => x.id !== a.id))} /></li>)}
    </ul>
  );
}

const DID: Record<string, string> = { warn: "A warning", remove_content: "Content was removed", suspend: "The account was suspended", ban: "The account was banned" };
const BACK: Record<string, string> = { warn: "the warning is taken back", remove_content: "what was removed is put back, if a copy still exists",
  suspend: "the suspension is lifted", ban: "the ban is lifted" };

function AppealCard({ appeal: a, onDone }: { appeal: StaffAppeal; onDone: () => void }) {
  const note = { name: "note", label: "Reason for your decision", hint: "The member reads this.", required: true, multiline: true, maxLength: 2000 };
  const did = DID[a.action ?? ""] ?? "A moderator decision";
  async function decide(overturn: boolean, why: string): Promise<string> {
    try {
      await moderation.decideAppeal(a.id, overturn, why);
    } catch (e) {
      const said = plain(e);
      throw said && e instanceof ApiError ? new ApiError(409, said, e.detail) : e;
    }
    onDone();
    return overturn ? "Decision reversed. The member was told." : "Decision kept. The member was told.";
  }
  return (
    <article className="card stack" aria-label={`Appeal: ${did.toLowerCase()}`}>
      <div className="spread">
        <div className="row"><strong>{did}</strong>{a.label && <span className="tag">{a.label}</span>}{a.reason && <span className="tag">{REASON_LABELS[a.reason] ?? "Other"}</span>}</div>
        {a.created_at && <span className="small muted">appealed {timeAgo(a.created_at)}</span>}
      </div>
      <p className="small muted flush">{a.author_hidden ? "Written without a name, so the name stays hidden here too." : <>Member <Id>{a.user_id}</Id></>}{a.acted_at && <> · decided {timeAgo(a.acted_at)}</>}</p>
      {a.action_note && <p className="small flush"><span className="muted">What the member was told: </span>{a.action_note}</p>}
      {a.text ? <blockquote className="small flush">{a.text}</blockquote> : <p className="small muted flush">The member wrote no explanation.</p>}
      {a.needs_other ? <p className="alert alert-warning flush">Somebody else has to decide this one: you took or proposed the decision, or it is about you. It waits here until then.</p> : (
        <div className="row">
          <StaffAction label="Keep the decision" title="Keep the decision?" confirm="Keep it" fields={[note]} run={(v) => decide(false, v.note ?? "")}
            effect={<p>Nothing changes for the member. They are told, with your reason. They cannot appeal again.</p>} />
          <StaffAction label="Reverse the decision" title="Reverse the decision?" confirm="Reverse it" primary fields={[note]} run={(v) => decide(true, v.note ?? "")}
            effect={<p>The decision no longer counts: {BACK[a.action ?? ""] ?? "it is undone"}. The member is told, with your reason.</p>} />
        </div>
      )}
    </article>
  );
}

"use client";
// Join previews (Kimi M10): what a signed invite link or a public group's page shows before joining.
import { ReportContent } from "@/components/ReportContent";
import Link from "next/link";
import { useState } from "react";
import { groups, type GroupCard, type LinkPreview } from "@/lib/api/groups";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { MembershipBadge, STATE_HELP } from "./MembershipState";
import { Avatar, Skeleton } from "@/components/kit";
import { AiPolicyBadge } from "./InboxRows";
import { useFeatures } from "@/lib/useFeatures";
import { isEnabled } from "@/lib/release";
import "@/styles/chats.css";

const LINK_PROBLEM: Record<string, string> = {
  expired: "This invite link has expired. Ask the person who sent it for a new one.",
  revoked: "This invite link was turned off by a group admin. Ask for a new one.",
  used_up: "This invite link has already been used. Ask the person who sent it for a new one.",
  not_allowed: "You cannot join this group.",
};

function errText(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback;
}

function Members({ n }: { n: number }) {
  return <span className="small muted">{n} {n === 1 ? "member" : "members"}</span>;
}

/** A signed invite link: preview, then join at once. */
export function JoinByLink({ token }: { token: string }) {
  const pv = useApi<LinkPreview | null>(() => groups.previewLink(token).catch((e: unknown) => {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }), [token]);
  const [busy, setBusy] = useState(false);
  const [joined, setJoined] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function join() {
    setBusy(true);
    setErr(null);
    try {
      const r = await groups.acceptLink(token);
      setJoined(r.group_id);
    } catch (e) {
      setErr(errText(e, "Could not join the group"));
    } finally {
      setBusy(false);
    }
  }

  if (pv.error) {
    return (
      <section className="card stack" aria-labelledby="join-h" style={{ marginTop: 24 }}>
        <h2 id="join-h">Could not open the invite</h2>
        <p role="alert" className="alert alert-error">{pv.error}</p>
        <div className="row"><button type="button" className="btn" onClick={pv.reload}>Try again</button></div>
      </section>
    );
  }
  if (pv.loading || pv.data === undefined) return <div style={{ marginTop: 24 }}><Skeleton variant="card" count={1} /></div>;
  if (pv.data === null) {
    return (
      <section className="card stack" aria-labelledby="join-h" style={{ marginTop: 24 }}>
        <h2 id="join-h">This invite link does not work</h2>
        <p>Check that you copied the whole link, or ask the person who sent it for a new one.</p>
        <div className="row"><Link className="btn" href="/groups/explore">Browse public groups</Link></div>
      </section>
    );
  }
  const { group, status, my_state } = pv.data;
  if (!group || status !== "active") {
    return (
      <section className="card stack" aria-labelledby="join-h" style={{ marginTop: 24 }}>
        <h2 id="join-h">This invite link does not work</h2>
        <p>{LINK_PROBLEM[status] ?? LINK_PROBLEM.revoked}</p>
        <div className="row"><Link className="btn" href="/groups/explore">Browse public groups</Link></div>
      </section>
    );
  }
  const memberId = joined ?? (my_state === "member" ? group.id : null);
  return (
    <section className="card stack" aria-labelledby="join-h" style={{ marginTop: 24 }}>
      <h2 id="join-h">{group.name}</h2>
      <div className="row"><Members n={group.member_count + (joined ? 1 : 0)} />
        <span className="tag">{group.visibility === "public" ? "Public group" : "Private group"}</span>
        <MembershipBadge state={joined ? "member" : my_state ?? "none"} /></div>
      {group.description && <p>{group.description}</p>}
      {memberId ? (
        <>
          <p role="status">{joined ? `You joined ${group.name}.` : STATE_HELP.member}</p>
          <div className="row"><Link className="btn btn-primary" href={`/chats/${encodeURIComponent(memberId)}`}>Open the group</Link></div>
        </>
      ) : (
        <>
          <p className="small muted">
            You were invited with a link. Joining adds you to the group and its chat, where members can see your name.
            Group chat is not end-to-end encrypted. You can leave at any time.
          </p>
          <div className="row">
            <button type="button" className="btn btn-primary" onClick={join} disabled={busy}>{busy ? "Joining…" : `Join ${group.name}`}</button>
            <Link className="btn" href="/chats">Not now</Link>
            <ReportContent surface="groups:group" id={group.id} what="this group" />
          </div>
        </>
      )}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </section>
  );
}

/** A group card for a public group (or one the viewer already has a state with), with the next step. */
export function GroupPreviewCard({ card, onAsk, busy }: { card: GroupCard; onAsk: (id: string) => void; busy?: boolean }) {
  // AI agents in groups are the agents module: while it is off, AI is not mentioned at all.
  const agentsOn = isEnabled(useFeatures().data, "agents");
  return (
    <article className="gcard" aria-labelledby={`gp-${card.id}`}>
      <div className="gcard-head">
        <Avatar name={card.name} size="lg" kind="group" />
        <div style={{ minWidth: 0, flex: 1 }}>
          <h3 id={`gp-${card.id}`}>{card.name}</h3>
          <div className="gcard-meta">
            <Members n={card.member_count} />
            <span className="chip">{card.visibility === "public" ? "Public" : "Private"}</span>
            {agentsOn && <AiPolicyBadge policy={card.ai_policy} />}
            <MembershipBadge state={card.my_state} />
          </div>
        </div>
      </div>
      {card.description && <p className="gcard-desc">{card.description}</p>}
      <div className="gcard-foot">
        {card.my_state === "member" ? (
          <Link className="btn btn-sm" href={`/chats/${encodeURIComponent(card.id)}`} aria-label={`Open ${card.name}`}>Open</Link>
        ) : card.my_state === "none" ? (
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onAsk(card.id)} aria-label={`Ask to join ${card.name}`}>Ask to join</button>
        ) : card.my_state === "invited" ? (
          <Link className="btn btn-sm" href="/chats" aria-label={`See your invitation to ${card.name}`}>See your invitation</Link>
        ) : (
          <p className="gcard-note">{STATE_HELP[card.my_state]}</p>
        )}
        {card.my_state !== "member" && <ReportContent surface="groups:group" id={card.id} what={card.name} />}
      </div>
    </article>
  );
}

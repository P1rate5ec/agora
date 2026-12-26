"use client";
// Communities (a/<slug>, Agora's subreddits): the header shown when a list is filtered to one, an optimistic Join
// button, and the desktop rail of the member's own and popular communities. Agora staff approve every community.
import Link from "next/link";
import { useRef, useState } from "react";
import { communityLabel, questions, type CommunityCard } from "@/lib/api/questions";
import { useQuery } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { BottomSheet, ErrorState, pop, Skeleton, SkeletonGroup, SkeletonShape, toast } from "@/components/kit";
import { Body, errText } from "./parts";
import { ReportContent } from "@/components/ReportContent";

export const members = (n?: number) => `${(n ?? 0).toLocaleString()} member${n === 1 ? "" : "s"}`;

/** Join / Leave, optimistic: flips at once, rolls back with a toast if the server says no. */
export function JoinButton({ slug, joined, count, onCount, small, name }: {
  slug: string; joined: boolean; count?: number; onCount?: (n: number) => void; small?: boolean; name?: string;
}) {
  const [on, setOn] = useState(joined);
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLButtonElement>(null);
  async function toggle() {
    const next = !on;
    setOn(next);
    onCount?.((count ?? 0) + (next ? 1 : -1));
    if (next) pop(ref.current);
    setBusy(true);
    try {
      const r = await questions.join(slug, next);
      onCount?.(r.members);
      invalidate(["questions"]);
    } catch (e) {
      setOn(!next);
      onCount?.(count ?? 0);
      toast({ message: errText(e, next ? "Could not join. Try again." : "Could not leave. Try again."), tone: "error" });
    } finally {
      setBusy(false);
    }
  }
  return (
    <button ref={ref} type="button" className={`btn${small ? " btn-sm" : ""}${on ? " q-joined" : small ? "" : " btn-primary"}`} disabled={busy}
      aria-pressed={on} aria-label={name ? `${on ? "Joined" : "Join"} ${name}` : undefined} onClick={toggle}>
      {on ? "Joined" : "Join"}
    </button>
  );
}

export function CommunityHeader({ slug }: { slug: string }) {
  const c = useQuery(["questions", "community", slug], () => questions.community(slug));
  const [rules, setRules] = useState(false);
  const [count, setCount] = useState<number | null>(null);
  if (c.error) return <ErrorState message="This community is not available." onRetry={c.reload} compact />;
  if (!c.data) {
    return (
      <SkeletonGroup label="Loading community">
        <SkeletonShape variant="block" height={112} />
      </SkeletonGroup>
    );
  }
  const x = c.data;
  return (
    <section className="q-community-head" aria-labelledby="q-community-name">
      <div className="q-community-top">
        <div className="q-community-id">
          <span className="q-community-slug">{communityLabel(x.slug)}</span>
          <h2 id="q-community-name" className="q-community-name">{x.name}</h2>
          <p className="small muted">{communityLabel(x.slug)} · {members(count ?? x.members)}
            {x.status !== "approved" && <> · <strong>{x.status === "pending" ? "waiting for Agora staff" : x.status}</strong></>}</p>
        </div>
        {x.status === "approved" && <JoinButton key={String(x.joined)} slug={x.slug} joined={x.joined} count={count ?? x.members} onCount={setCount} small />}
      </div>
      {x.description && <p className="q-community-desc">{x.description}</p>}
      <div className="q-community-links small">
        {x.rules && <button type="button" className="q-linkbtn" aria-haspopup="dialog" onClick={() => setRules(true)}>Community rules</button>}
        {x.role && <Link href={`/questions/communities/${encodeURIComponent(x.slug)}`} className="q-linkbtn">Manage · you are {x.role === "owner" ? "the owner" : "an admin"}</Link>}
      </div>
      <div><ReportContent surface="questions:community" id={x.id} what="this community" /></div>
      {x.banned && <p className="small alert alert-warning">The community&apos;s admins banned you from posting here. You can still read it.</p>}
      {x.review_note && x.status !== "approved" && <p className="small muted">Note from Agora staff: {x.review_note}</p>}
      <BottomSheet open={rules} onClose={() => setRules(false)} title={`Rules of ${communityLabel(x.slug)}`}
        description="These add to Agora's own rules; they can't loosen them.">
        <Body text={x.rules} className="q-body q-rules-body" />
      </BottomSheet>
    </section>
  );
}

const live = (x: CommunityCard) => (x.status ?? "approved") === "approved";

/** Desktop side rail: your communities, popular ones, and how communities work. */
export function CommunityRail({ active, onPick }: { active: string; onPick: (slug: string) => void }) {
  const c = useQuery(["questions", "communities"], () => questions.communities());
  if (c.error) return <ErrorState message={c.error} onRetry={c.reload} compact />;
  if (!c.data) return <Skeleton variant="line" lines={6} label="Loading communities" />;
  const row = (x: CommunityCard) => (
    <li key={x.slug} className="q-rail-row">
      {live(x) ? (
        <button type="button" className={`q-rail-link${active === x.slug ? " q-active" : ""}`} aria-pressed={active === x.slug}
          onClick={() => onPick(active === x.slug ? "" : x.slug)} title={x.description || x.name}>
          <span className="q-rail-name">{communityLabel(x.slug)}</span> <span className="muted small">{members(x.members)}</span>
        </button>
      ) : (
        <span className="q-rail-link small muted">{communityLabel(x.slug)} · {x.status === "pending" ? "in review" : x.status}</span>
      )}
      {live(x) && !x.role && <JoinButton key={String(x.joined)} slug={x.slug} joined={x.joined} small name={communityLabel(x.slug)} />}
      {x.role && <span className="q-role" title="You run this community">{x.role}</span>}
    </li>
  );
  return (
    <div className="stack q-rail-inner">
      <section>
        <h2 className="section-h">Your communities</h2>
        {c.data.home.length ? <ul className="plain">{c.data.home.map(row)}</ul>
          : <p className="small muted">Join communities to fill Home. Questions in your profile fields show there too.</p>}
      </section>
      {c.data.popular.length > 0 && (
        <section>
          <h2 className="section-h">Popular communities</h2>
          <ul className="plain">{c.data.popular.map(row)}</ul>
        </section>
      )}
      <div className="row">
        <Link className="btn btn-sm" href="/questions/communities">Browse all</Link>
        <Link className="btn btn-sm btn-ghost" href="/questions/communities/new">Request one</Link>
      </div>
      <p className="small muted">Agora staff review every community before it goes live. Each one has its own admins.</p>
      <p className="small muted">Only members see questions. Ask anonymously if you prefer: your name is hidden, and safety rules still apply.</p>
    </div>
  );
}

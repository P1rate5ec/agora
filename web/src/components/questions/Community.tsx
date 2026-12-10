"use client";
// Communities (a/<slug>, Agora's subreddits): the header shown when a list is filtered to one, and the rail of the
// member's own and popular communities. Every community is approved by Agora staff before it goes live.
import Link from "next/link";
import { useState } from "react";
import { communityLabel, questions, type CommunityCard } from "@/lib/api/questions";
import { useQuery } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { Body, errText } from "./parts";

const members = (n?: number) => `${n ?? 0} member${n === 1 ? "" : "s"}`;

export function CommunityHeader({ slug }: { slug: string }) {
  const c = useQuery(["questions", "community", slug], () => questions.community(slug));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [showRules, setShowRules] = useState(false);
  if (c.error) return <p role="alert" className="alert alert-error small">This community is not available.</p>;
  if (!c.data) return null;
  const x = c.data;
  async function toggle() {
    setBusy(true);
    setErr(null);
    try {
      await questions.join(x.slug, !x.joined);
      invalidate(["questions"]);
    } catch (e) {
      setErr(errText(e, "That did not work. Try again."));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="card q-community-head stack" aria-labelledby="q-community-name">
      <div className="spread">
        <div>
          <h2 id="q-community-name" className="q-community-name">{x.name}</h2>
          <p className="small muted">{communityLabel(x.slug)} · {members(x.members)}{x.status !== "approved" && <> · <strong>{x.status === "pending" ? "waiting for Agora staff" : x.status}</strong></>}</p>
        </div>
        {x.status === "approved" && (
          <button type="button" className={`btn btn-sm${x.joined ? "" : " btn-primary"}`} disabled={busy} onClick={toggle}
            aria-pressed={x.joined}>{x.joined ? "Joined" : "Join"}</button>
        )}
      </div>
      {x.description && <p className="small">{x.description}</p>}
      {x.role && (
        <p className="small q-admin-note">You are {x.role === "owner" ? "the owner" : "an admin"} of this community.{" "}
          <Link href={`/questions/communities/${encodeURIComponent(x.slug)}`}>Manage</Link></p>
      )}
      {x.banned && <p className="small alert">The community&apos;s admins banned you from posting here. You can still read it.</p>}
      {x.rules && (
        <div>
          <button type="button" className="btn btn-ghost btn-sm" aria-expanded={showRules} onClick={() => setShowRules(!showRules)}>
            {showRules ? "Hide rules" : "Community rules"}
          </button>
          {showRules && <Body text={x.rules} className="q-body small" />}
        </div>
      )}
      {x.review_note && x.status !== "approved" && <p className="small muted">Note from Agora staff: {x.review_note}</p>}
      {err && <p role="alert" className="alert alert-error small">{err}</p>}
    </section>
  );
}

export function CommunityRail({ active, onPick, compact }: { active: string; onPick: (slug: string) => void; compact?: boolean }) {
  const c = useQuery(["questions", "communities"], () => questions.communities());
  const [err, setErr] = useState<string | null>(null);
  async function join(card: CommunityCard) {
    setErr(null);
    try {
      await questions.join(card.slug, !card.joined);
      invalidate(["questions"]);
    } catch (e) {
      setErr(errText(e, "That did not work. Try again."));
    }
  }
  if (!c.data) return null;
  const live = (x: CommunityCard) => (x.status ?? "approved") === "approved";
  const all = [...c.data.home.filter(live), ...c.data.popular];
  if (compact) {
    return (
      <nav className="q-chips" aria-label="Communities" data-scroll-x="">
        {all.map((x) => (
          <button key={x.slug} type="button" className={`tag${active === x.slug ? " tag-accent" : ""}`} aria-pressed={active === x.slug}
            onClick={() => onPick(active === x.slug ? "" : x.slug)}>{communityLabel(x.slug)}</button>
        ))}
        <Link className="tag" href="/questions/communities/new">+ Request a community</Link>
      </nav>
    );
  }
  const row = (x: CommunityCard) => (
    <li key={x.slug} className="spread q-rail-row">
      {live(x) ? (
        <button type="button" className={`q-rail-link${active === x.slug ? " q-active" : ""}`} aria-pressed={active === x.slug}
          onClick={() => onPick(active === x.slug ? "" : x.slug)} title={x.description || x.name}>
          {communityLabel(x.slug)} <span className="muted small">{members(x.members)}</span>
        </button>
      ) : (
        <span className="q-rail-link small muted">{communityLabel(x.slug)} · {x.status === "pending" ? "in review" : x.status}</span>
      )}
      {live(x) && !x.role && (
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => join(x)} aria-label={`${x.joined ? "Leave" : "Join"} ${communityLabel(x.slug)}`}>
          {x.joined ? "Leave" : "Join"}
        </button>
      )}
      {x.role && <span className="tag small" title="You run this community">{x.role}</span>}
    </li>
  );
  return (
    <div className="stack">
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
      <Link className="btn btn-sm" href="/questions/communities/new">Request a community</Link>
      <p className="small muted">Agora staff review every community before it goes live. Each one has its own admins.</p>
      <p className="small muted">Only members see questions. Ask anonymously if you prefer: your name is hidden, and safety rules still apply.</p>
      {err && <p role="alert" className="alert alert-error small">{err}</p>}
    </div>
  );
}

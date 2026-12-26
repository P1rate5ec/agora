"use client";
import Link from "next/link";
import { useState } from "react";
import { communityLabel, questions, type CommunityCard } from "@/lib/api/questions";
import { useQuery } from "@/lib/useApi";
import { Glyph } from "@/components/Glyph";
import { PageHeader } from "@/components/ui";
import { EmptyState, ErrorState, Skeleton } from "@/components/kit";
import { JoinButton, members } from "@/components/questions/Community";

/** /questions/communities: every community the member can see, with search and optimistic Join / Leave. */
export default function CommunitiesPage() {
  const c = useQuery(["questions", "communities"], () => questions.communities());
  const [find, setFind] = useState("");
  const text = find.trim().toLowerCase();
  const match = (x: CommunityCard) => !text || x.slug.includes(text) || x.name.toLowerCase().includes(text)
    || (x.description ?? "").toLowerCase().includes(text) || (x.fields ?? []).some((f) => f.toLowerCase().includes(text));
  const live = (x: CommunityCard) => (x.status ?? "approved") === "approved";
  const mine = (c.data?.home ?? []).filter((x) => live(x) && match(x));
  const waiting = (c.data?.home ?? []).filter((x) => !live(x));
  const popular = (c.data?.popular ?? []).filter((x) => match(x) && !mine.some((m) => m.slug === x.slug));
  return (
    <div className="q-dir">
      <PageHeader title="Communities" back={{ href: "/questions", label: "Q&A" }} subtitle="Each community gathers questions on one subject and has its own admins. Agora staff approve every one."
        actions={<Link className="btn kit-narrow-hide" href="/questions/communities/new">Request a community</Link>} />
      <form role="search" className="q-search q-search-wide" onSubmit={(e) => e.preventDefault()}>
        <Glyph k="search" size="sm" />
        <input type="search" aria-label="Find a community" placeholder="Find a community or field" value={find} maxLength={80}
          onChange={(e) => setFind(e.target.value)} />
      </form>
      {c.error ? <ErrorState message={c.error} onRetry={c.reload} />
        : !c.data ? <Skeleton variant="row" count={5} label="Loading communities" />
        : mine.length + popular.length === 0 ? (
          text ? <EmptyState glyph="seek" title="No community matches" text={`Nothing for “${find}”. You can ask Agora staff for a new one.`}
            actions={[{ label: "Request a community", href: "/questions/communities/new" }, { label: "Clear search", onClick: () => setFind("") }]} />
            : <EmptyState glyph="group" title="No communities yet" text="Be the first to start one. Agora staff review every request."
              actions={[{ label: "Request a community", href: "/questions/communities/new" }]} />
        ) : (
          <>
            {mine.length > 0 && <Section title="Your communities" items={mine} />}
            {popular.length > 0 && <Section title={mine.length ? "More communities" : "Popular communities"} items={popular} />}
            <p className="q-dir-new small muted">Nothing on your subject? <Link href="/questions/communities/new">Request a community</Link></p>
          </>
        )}
      {waiting.length > 0 && (
        <section className="q-dir-sec" aria-label="Your requests">
          <h2 className="section-h">Your requests</h2>
          <ul className="plain q-dir-list">
            {waiting.map((x) => (
              <li key={x.slug} className="q-dir-card is-waiting">
                <div className="q-dir-main">
                  <strong>{communityLabel(x.slug)}</strong> <span className="small muted">{x.name}</span>
                  <p className="small muted">{x.status === "pending" ? "Waiting for Agora staff" : x.status}{x.review_note ? ` · ${x.review_note}` : ""}</p>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function Section({ title, items }: { title: string; items: CommunityCard[] }) {
  return (
    <section className="q-dir-sec" aria-label={title}>
      <h2 className="section-h">{title}</h2>
      <ul className="plain q-dir-list">{items.map((x) => <Row key={x.slug} x={x} />)}</ul>
    </section>
  );
}

function Row({ x }: { x: CommunityCard }) {
  const [count, setCount] = useState(x.members ?? 0);
  return (
    <li className="q-dir-card">
      <Link href={`/questions?c=${encodeURIComponent(x.slug)}`} className="q-dir-main q-dir-link">
        <span className="q-community">{communityLabel(x.slug)}</span>
        <strong className="q-dir-name">{x.name}</strong>
        {x.description && <span className="q-dir-desc small">{x.description}</span>}
        <span className="small muted">{members(count)} · {x.questions} question{x.questions === 1 ? "" : "s"}{x.role ? ` · you are ${x.role === "owner" ? "the owner" : "an admin"}` : ""}</span>
      </Link>
      {!x.role && <JoinButton key={String(x.joined)} slug={x.slug} joined={x.joined} count={count} onCount={setCount} small name={communityLabel(x.slug)} />}
    </li>
  );
}

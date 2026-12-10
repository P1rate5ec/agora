"use client";
import Link from "next/link";
import { Suspense, useState, type FormEvent } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  communityLabel, questions, QUESTION_SCOPES, QUESTION_SORTS, TOP_WINDOWS,
  type CommunityCard, type QuestionBrief, type QuestionScope, type QuestionSort, type TopWindow,
} from "@/lib/api/questions";
import { useQuery } from "@/lib/useApi";
import { invalidate } from "@/lib/queryCache";
import { EmptyState, PageHeader } from "@/components/ui";
import { QuestionCard } from "@/components/questions/QuestionCard";
import { errText } from "@/components/questions/parts";

/** /questions?scope=&sort=&t=&c=&tag=&q= : Agora's open-questions forum, Reddit style. */
export default function QuestionsPage() {
  return (
    <Suspense fallback={<p className="muted">Loading…</p>}>
      <Forum />
    </Suspense>
  );
}

const pick = <T extends string>(v: string | null, all: readonly { id: T }[], d: T): T =>
  (all.find((x) => x.id === v)?.id ?? d);

function Forum() {
  const params = useSearchParams();
  const router = useRouter();
  const path = usePathname() ?? "/questions";
  const scope = pick<Exclude<QuestionScope, "group">>(params.get("scope"), QUESTION_SCOPES, "all");
  const sort = pick<QuestionSort>(params.get("sort"), QUESTION_SORTS, "hot");
  const t = pick<TopWindow>(params.get("t"), TOP_WINDOWS, sort === "top" ? "week" : "all");
  const community = params.get("c") ?? "";
  const tag = params.get("tag") ?? "";
  const q = params.get("q") ?? "";
  const go = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    router.replace(`${path}?${next.toString()}`);
  };

  const [extra, setExtra] = useState<{ key: string; items: QuestionBrief[]; next: number | null }>({ key: "", items: [], next: null });
  const key = [scope, sort, t, community, tag, q].join("|");
  // Cached per filter (instant back-navigation), refreshed when older than a few seconds and after any change.
  const page = useQuery(["questions", "list", key], () => questions.list({ scope, sort,
    t: sort === "top" || sort === "controversial" ? t : undefined,
    field: community || undefined, tag: tag || undefined, q: q || undefined, limit: 20 }), { staleMs: 5000 });
  const more = extra.key === key ? extra : { key, items: [], next: page.data?.next_cursor ?? null };
  const [moreErr, setMoreErr] = useState<string | null>(null);
  async function loadMore() {
    if (more.next == null) return;
    setMoreErr(null);
    try {
      const r = await questions.list({ scope, sort, t, field: community || undefined, tag: tag || undefined, q: q || undefined, cursor: more.next, limit: 20 });
      setExtra({ key, items: [...more.items, ...r.items], next: r.next_cursor });
    } catch (e) {
      setMoreErr(errText(e, "Could not load more. Try again."));
    }
  }
  const items = [...(page.data?.items ?? []), ...more.items];

  return (
    <div className="q-layout">
      <div className="q-main stack">
        <PageHeader title="Questions" subtitle="Ask the network anything open-ended. Vote up what helps, discuss in threads."
          actions={<Link className="btn btn-primary" href={community ? `/questions/ask?c=${encodeURIComponent(community)}` : "/questions/ask"}>Ask a question</Link>} />
        <SearchField initial={q} onSearch={(v) => go({ q: v || null })} />
        <div className="tabs" role="tablist" aria-label="Which questions">
          {QUESTION_SCOPES.map((s) => (
            <button key={s.id} role="tab" aria-selected={scope === s.id} onClick={() => go({ scope: s.id === "all" ? null : s.id })}>{s.label}</button>
          ))}
        </div>
        <div className="row q-sorts" role="group" aria-label="Sort">
          {QUESTION_SORTS.map((s) => (
            <button key={s.id} type="button" className={`btn btn-sm${sort === s.id ? " btn-primary" : " btn-ghost"}`} aria-pressed={sort === s.id}
              onClick={() => go({ sort: s.id === "hot" ? null : s.id, t: null })}>{s.label}</button>
          ))}
          {(sort === "top" || sort === "controversial") && (
            <label className="small row">From
              <select value={t} onChange={(e) => go({ t: e.target.value })} aria-label="Time window">
                {TOP_WINDOWS.map((w) => <option key={w.id} value={w.id}>{w.label}</option>)}
              </select>
            </label>
          )}
        </div>
        {(community || tag || q) && (
          <p className="row small" aria-live="polite">
            Showing {community && <strong>{communityLabel(community)}</strong>} {tag && <strong>#{tag}</strong>} {q && <>matching “{q}”</>}
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => go({ c: null, tag: null, q: null })}>Clear</button>
          </p>
        )}
        <div className="q-rail-mobile"><Communities active={community} onPick={(c) => go({ c: c || null })} compact /></div>
        {page.error ? (
          <div role="alert" className="alert alert-error spread"><span>{page.error}</span>
            <button type="button" className="btn btn-sm" onClick={page.reload}>Try again</button></div>
        ) : page.loading || !page.data ? (
          <p className="muted" aria-live="polite">Loading…</p>
        ) : page.data.needs_fields ? (
          <EmptyState k="question" text="Join a community, or add your fields to your profile, to fill this list.">
            <Link href="/profile" className="btn btn-sm">Add fields to your profile</Link>
          </EmptyState>
        ) : items.length === 0 ? (
          <EmptyState k="question" text={q || community || tag ? "No questions match yet. Ask the first one." : "No questions yet. Ask the first one."}>
            <Link href="/questions/ask" className="btn btn-sm btn-primary">Ask a question</Link>
          </EmptyState>
        ) : (
          <section className="q-list" aria-label="Questions">
            {items.map((x) => <QuestionCard key={x.id} q={x} />)}
            {more.next != null && <button type="button" className="btn" onClick={loadMore}>Load more</button>}
            {moreErr && <p role="alert" className="alert alert-error small">{moreErr}</p>}
          </section>
        )}
      </div>
      <aside className="q-rail" aria-label="Communities">
        <Communities active={community} onPick={(c) => go({ c: c || null })} />
      </aside>
    </div>
  );
}

function SearchField({ initial, onSearch }: { initial: string; onSearch: (q: string) => void }) {
  const [v, setV] = useState(initial);
  const submit = (e: FormEvent) => { e.preventDefault(); onSearch(v.trim()); };
  return (
    <form role="search" onSubmit={submit} className="row q-search">
      <input type="search" aria-label="Search questions" placeholder="Search questions" value={v} maxLength={200}
        onChange={(e) => setV(e.target.value)} />
      <button type="submit" className="btn btn-sm">Search</button>
    </form>
  );
}

function Communities({ active, onPick, compact }: { active: string; onPick: (slug: string) => void; compact?: boolean }) {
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
  const all = [...c.data.home, ...c.data.popular];
  if (compact) {
    return all.length ? (
      <nav className="q-chips" aria-label="Communities">
        {all.map((x) => (
          <button key={x.slug} type="button" className={`tag${active === x.slug ? " tag-accent" : ""}`} aria-pressed={active === x.slug}
            onClick={() => onPick(active === x.slug ? "" : x.slug)}>{communityLabel(x.slug)}</button>
        ))}
      </nav>
    ) : null;
  }
  const row = (x: CommunityCard) => (
    <li key={x.slug} className="spread q-rail-row">
      <button type="button" className={`q-rail-link${active === x.slug ? " q-active" : ""}`} aria-pressed={active === x.slug}
        onClick={() => onPick(active === x.slug ? "" : x.slug)}>
        {communityLabel(x.slug)} <span className="muted small">{x.questions}</span>
      </button>
      {!x.from_profile && (
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => join(x)} aria-label={`${x.joined ? "Leave" : "Join"} ${communityLabel(x.slug)}`}>
          {x.joined ? "Leave" : "Join"}
        </button>
      )}
    </li>
  );
  return (
    <div className="stack">
      <section>
        <h2 className="section-h">Your communities</h2>
        {c.data.home.length ? <ul className="plain">{c.data.home.map(row)}</ul>
          : <p className="small muted">Fields on your profile become your communities. You can also join any below.</p>}
      </section>
      {c.data.popular.length > 0 && (
        <section>
          <h2 className="section-h">Active communities</h2>
          <ul className="plain">{c.data.popular.map(row)}</ul>
        </section>
      )}
      <p className="small muted">Only members see questions. Ask anonymously if you prefer: your name is hidden, and safety rules still apply.</p>
      {err && <p role="alert" className="alert alert-error small">{err}</p>}
    </div>
  );
}

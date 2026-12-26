"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Chips, EmptyState, Select, TabPanel, Tabs } from "@/components/kit";
import { Async } from "@/components/ui";
import { ideaMarket, type Idea } from "@/lib/api/ideamarket";
import { useApi } from "@/lib/useApi";
import { Problem, useAction } from "@/components/deals/parts";
import { IdeaCard, MatchCard } from "./Cards";
import { myTurn } from "./words";

const TABS = ["ideas", "mine", "matches", "scores"] as const;

function Browse() {
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [who, setWho] = useState("");
  const [sort, setSort] = useState("new");
  useEffect(() => { const t = setTimeout(() => setQ(typed.trim()), 300); return () => clearTimeout(t); }, [typed]);
  const load = (cursor?: number) => ideaMarket.list({ q, for_me: who === "me", sort, cursor });
  const state = useApi(() => load(), [q, who, sort]);
  const a = useAction();
  const next = state.data?.next_cursor;
  return (
    <div className="stack">
      <div className="field"><label htmlFor="im-q">Search titles and teasers</label>
        <input id="im-q" type="search" maxLength={200} value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="Desalination, field notebooks…" /></div>
      <div className="deal-filters">
        <Chips label="Which ideas" value={who} onChange={setWho} items={[{ id: "", label: "All" }, { id: "me", label: "In my fields" }]} />
        <Select aria-label="Sort" look="chip" value={sort} onChange={setSort} options={[{ value: "new", label: "Newest" }, { value: "score", label: "Best scored" }]} />
      </div>
      {state.data?.matching_enabled === false && <p className="notice" role="status">You can post, read and score ideas. Matching with builders is not open yet.</p>}
      <Async state={state} empty={(d) => d.items.length === 0} emptyState={q || who
        ? <EmptyState glyph="search" title="Nothing matches" text={who ? "Ideas show here when they share a field with your profile." : "Try other words."} actions={[{ label: "Show all ideas", onClick: () => { setTyped(""); setQ(""); setWho(""); } }]} />
        : <EmptyState glyph="market" title="No ideas yet" text="Seal the first one. It stays private until you post it, and then others see a title and a teaser." actions={[{ label: "New idea", href: "/idea-market/new" }]} />}>
        {(d) => <ul className="deal-list" aria-label="Ideas">{d.items.map((i: Idea) => <li key={i.id}><IdeaCard i={i} /></li>)}</ul>}
      </Async>
      <Problem error={a.error} />
      {next ? <div><button type="button" className="btn" disabled={a.busy} onClick={() => void a.run(async () => {
        const page = await load(next);
        state.setData((cur) => ({ ...page, items: [...(cur?.items ?? []), ...page.items] }));
      })}>{a.busy ? "Loading…" : "Show more"}</button></div> : null}
    </div>
  );
}

function Mine() {
  const state = useApi(() => ideaMarket.list({ mine: true }), []);
  return (
    <Async state={state} empty={(d) => d.items.length === 0}
      emptyState={<EmptyState glyph="imagine" title="You have no ideas here yet" text="Seal it first: nobody else sees it. Post it when you want people in the field to score the teaser, or someone to build it." actions={[{ label: "New idea", href: "/idea-market/new" }]} />}>
      {(d) => <ul className="deal-list" aria-label="My ideas">{d.items.map((i) => <li key={i.id}><IdeaCard i={i} own /></li>)}</ul>}
    </Async>
  );
}

function Matches() {
  const state = useApi(() => ideaMarket.matches(), []);
  if (state.error && /not enabled/i.test(state.error)) return <EmptyState glyph="wait" title="Matching is not open yet" text="You can post, read and score ideas." />;
  return (
    <Async state={state} empty={(d) => d.items.length === 0} emptyState={<EmptyState glyph="bond" title="No matches yet" text="A match starts when a builder offers to build an idea, or an originator invites one." actions={[{ label: "Look at ideas", href: "/idea-market" }]} />}>
      {(d) => <ul className="deal-list" aria-label="My matches">{[...d.items].sort((x, y) => Number(myTurn(y)) - Number(myTurn(x))).map((m) => <li key={m.id}><MatchCard m={m} /></li>)}</ul>}
    </Async>
  );
}

function Scores() {
  const state = useApi(() => ideaMarket.scoresGiven(), []);
  return (
    <Async state={state} empty={(d) => d.items.length === 0} emptyState={<EmptyState glyph="star" title="You have not scored an idea" text="You can score ideas in the fields on your profile." actions={[{ label: "Look at ideas", href: "/idea-market" }]} />}>
      {(d) => (
        <ul className="deal-list" aria-label="Ideas I scored">{d.items.map(({ idea, score }) => (
          <li key={idea.id}><article className="card deal-card">
            <h2><Link href={`/idea-market/${encodeURIComponent(idea.id)}`}>{idea.title}</Link></h2>
            <p className="small">Novelty {score.novelty}, specificity {score.specificity}, feasibility {score.feasibility}</p>
            {!score.current && <p className="small"><span className="tag tag-accent">Changed since</span> The teaser was rewritten, so your score no longer counts. Open it to score again.</p>}
          </article></li>))}</ul>)}
    </Async>
  );
}

export function IdeaMarketTabs() {
  const router = useRouter();
  const asked = useSearchParams().get("tab") ?? "";
  const tab = (TABS as readonly string[]).includes(asked) ? asked : "ideas";
  return (
    <>
      <Tabs base="im" label="Idea Market" sticky value={tab} onChange={(t) => router.replace(t === "ideas" ? "/idea-market" : `/idea-market?tab=${t}`)}
        items={[{ id: "ideas", label: "Ideas" }, { id: "mine", label: "Mine" }, { id: "matches", label: "Matches" }, { id: "scores", label: "My scores" }]} />
      <TabPanel base="im" id={tab}>{tab === "mine" ? <Mine /> : tab === "matches" ? <Matches /> : tab === "scores" ? <Scores /> : <Browse />}</TabPanel>
    </>
  );
}

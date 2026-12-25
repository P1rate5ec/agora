"use client";
import { paperrooms, type MapNode, type ReadingMap } from "@/lib/api/paperrooms";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState, PageHeader } from "@/components/ui";
import { CardTitle } from "@/components/kit";
import { PaperTitle, PersonName, PlainList } from "./parts";

const W = 640;
/** Papers on a circle, oldest first, clockwise: enough to see what hangs together without a graph library. */
function place(nodes: MapNode[]): Map<string, { x: number; y: number }> {
  const r = 230;
  return new Map(nodes.map((n, i) => {
    const a = (i / nodes.length) * 2 * Math.PI - Math.PI / 2;
    return [n.id, { x: Math.round(W / 2 + r * Math.cos(a)), y: Math.round(270 + r * Math.sin(a)) }];
  }));
}

export function ReadingMapPage({ groupId }: { groupId: string }) {
  const state = useApi(() => paperrooms.map(groupId), [groupId]);
  return (
    <>
      <PageHeader title="Reading map" subtitle="What this group has read, and which paper cites which." showSubtitleOnPhone back={{ href: `/chats/${encodeURIComponent(groupId)}`, label: "The group" }} />
      <Async state={state} empty={(m) => m.nodes.length === 0} emptyState={<EmptyState k="discourse" title="Nothing on the map yet" text="Papers appear here once the group opens a paper room or adds them to a journal club." actions={[{ label: "Paper Rooms", href: "/paper-rooms" }]} />}>
        {(m) => <TheMap m={m} />}
      </Async>
    </>
  );
}

function TheMap({ m }: { m: ReadingMap }) {
  const nodes = [...m.nodes].sort((a, b) => (a.year ?? 9999) - (b.year ?? 9999) || a.title.localeCompare(b.title));
  const at = place(nodes);
  const no = new Map(nodes.map((n, i) => [n.id, i + 1]));
  const cites = (id: string) => m.edges.filter((x) => x.from === id).map((x) => no.get(x.to)).filter((x): x is number => x !== undefined).sort((a, b) => a - b);
  const who = (ids: string[]) => ids.filter((u) => u in m.members || u === m.me).map((u, i) => <span key={u}>{i > 0 && ", "}{u === m.me ? "you" : <PersonName id={u} name={m.members[u] ?? ""} />}</span>);
  return (
    <div className="stack pr-gap">
      {nodes.length > 1 && nodes.length <= 40 && (
        <figure className="pr-map">
          <svg viewBox={`0 0 ${W} 540`} role="img" aria-label={`${nodes.length} papers, ${m.edges.length} citations between them. The list below says the same in words.`}>
            <defs><marker id="pr-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z" /></marker></defs>
            {m.edges.map((x) => {
              const a = at.get(x.from), b = at.get(x.to);
              if (!a || !b) return null;
              const len = Math.hypot(b.x - a.x, b.y - a.y) || 1, k = 20 / len;
              return <line key={`${x.from}>${x.to}`} x1={a.x + (b.x - a.x) * k} y1={a.y + (b.y - a.y) * k} x2={b.x - (b.x - a.x) * k} y2={b.y - (b.y - a.y) * k} markerEnd="url(#pr-arrow)" />;
            })}
            {nodes.map((n) => { const p = at.get(n.id)!; return <g key={n.id}><circle cx={p.x} cy={p.y} r="17" className={n.wrote.length ? "is-ours" : undefined} /><text x={p.x} y={p.y} dy="0.35em" textAnchor="middle">{no.get(n.id)}</text></g>; })}
          </svg>
          <figcaption className="small muted">An arrow goes from a paper to one it cites. Filled circles were written by someone in the group.</figcaption>
        </figure>
      )}
      <PlainList label="Papers on the map">
        {nodes.map((n) => {
          const to = cites(n.id);
          return (
            <li key={n.id} className="card">
              <CardTitle as="h2"><span className="muted">{no.get(n.id)}.</span> <PaperTitle title={n.title} url={n.url} /></CardTitle>
              <p className="small muted">{[n.year, to.length ? `Cites ${to.join(", ")}` : ""].filter(Boolean).join(" · ")}</p>
              {n.wrote.length > 0 && <p className="small">Written by {who(n.wrote)}</p>}
              {n.read.length > 0 && <p className="small">Read by {who(n.read)}</p>}
            </li>
          );
        })}
      </PlainList>
    </div>
  );
}

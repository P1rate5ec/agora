"use client";
import Link from "next/link";
import { useState } from "react";
import { byoagent } from "@/lib/api";
import type { Handshake } from "@/lib/api/byoagent";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader, timeAgo } from "@/components/ui";
import { KeyHolder, NewKeyForm, ShownOnce, type FreshKey } from "@/components/connectai/AccessKeys";
import "@/styles/connectai.css";

/** For advanced use: tools that cannot sign in get a fixed access key. Sign-in apps live on Connect your AI. */
export default function AccessKeysPage() {
  const setup = useApi(() => byoagent.setup());
  const mine = useApi(async () => {
    const [agents, conns] = await Promise.all([byoagent.agents(), byoagent.connections()]);
    const signedIn = new Set(conns.map((c) => c.agent_id));
    return agents.filter((a) => a.status === "active" && !signedIn.has(a.id));
  });
  const shakes = useApi(() => byoagent.handshakes());
  const [fresh, setFresh] = useState<FreshKey | null>(null);
  const scopes = setup.data?.scopes ?? [];
  return (
    <>
      <PageHeader title="Access keys" showSubtitleOnPhone back={{ href: "/connect-ai", label: "Connect your AI" }}
        subtitle="For tools that cannot sign in. Most AI apps only need your Agora link instead." />
      <div className="stack">
        <p className="small">
          Using Claude, ChatGPT, Cursor or VS Code? <Link href="/connect-ai">Connect it with one link</Link>; no key needed.
        </p>
        {fresh && <ShownOnce fresh={fresh} onDone={() => setFresh(null)} />}
        <section className="card stack" aria-labelledby="keys-h">
          <h2 id="keys-h">Your keys</h2>
          <Async state={mine} empty={(d) => d.length === 0} emptyState={<p className="small muted">You have no access keys.</p>}>
            {(list) => (
              <ul className="connectai-list">
                {list.map((a) => <KeyHolder key={a.id} agent={a} scopes={scopes} onChange={mine.reload} />)}
              </ul>
            )}
          </Async>
        </section>
        <section className="card stack" aria-labelledby="new-h">
          <h2 id="new-h">New key</h2>
          <Async state={setup}>
            {(s) => <NewKeyForm scopes={s.scopes} onCreated={(k) => { setFresh(k); mine.reload(); window.scrollTo?.(0, 0); }} />}
          </Async>
        </section>
        {shakes.data && shakes.data.length > 0 && <Matches items={shakes.data} />}
      </div>
    </>
  );
}

const STATE: Record<string, string> = { working: "In progress", completed: "Finished", canceled: "Stopped" };

/** Match checks between a member's AI and another member's AI. The other person is never named. */
function Matches({ items }: { items: Handshake[] }) {
  return (
    <section className="card stack" aria-labelledby="match-h">
      <h2 id="match-h">Match checks by your AI</h2>
      <ul className="connectai-list">
        {items.map((h) => {
          const shared = Object.values(h.overlap ?? {}).flat();
          return (
            <li key={h.id} className="small">
              <strong>{h.my_agent_name ?? "Your AI"}</strong>: {STATE[h.state] ?? "In progress"}
              {h.at ? <span className="muted"> {timeAgo(h.at)}</span> : null}
              {shared.length > 0 ? <p className="muted flush">In common: {shared.join(", ")}</p> : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

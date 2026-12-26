"use client";
import Link from "next/link";
import { useState } from "react";
import { bots } from "@/lib/api";
import { useQuery } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { Card, Outcome, useRun } from "@/components/agents/shared";
import { BotForm, SecretOnce } from "./BotForm";
import { BotAbout, BotTags } from "./BotInfo";

export function BotsHome() {
  const mine = useQuery(["bots", "mine"], () => bots.mine());
  const dir = useQuery(["bots", "directory"], () => bots.directory());
  const [creating, setCreating] = useState(false);
  const [made, setMade] = useState<{ id: string; name: string; secret: string } | null>(null);
  const { busy, error, done, run } = useRun();
  return (
    <div className="stack">
      <Card title="Bots you built" note="A bot is a program you run. Agora passes it the messages addressed to it and posts its replies, labelled as a bot.">
        {made && (
          <>
            <SecretOnce secret={made.secret} note={`Your server needs it to check that a message to ${made.name} really came from Agora.`} />
            <p className="flush"><Link href={`/bots/${encodeURIComponent(made.id)}`}>Open {made.name} to send a test</Link></p>
          </>
        )}
        <Async state={mine} empty={(d) => d.length === 0} emptyState={<p className="small muted flush">You have not built a bot yet.</p>}>
          {(list) => (
            <ul className="plain stack">
              {list.map((b) => (
                <li key={b.id} className="spread">
                  <span className="row"><Link href={`/bots/${encodeURIComponent(b.id)}`}><strong>{b.name}</strong></Link><BotTags bot={b} /></span>
                  <span className="small muted">{b.delivery_health.text}</span>
                </li>
              ))}
            </ul>
          )}
        </Async>
        {creating ? (
          <BotForm submitLabel="Create bot" busy={busy} onSubmit={(v) => void run(async () => {
            const b = await bots.register(v);
            setMade({ id: b.id, name: b.name, secret: b.webhook_secret });
            setCreating(false);
            mine.reload();
            dir.reload();
          })} />
        ) : <div className="row"><button type="button" className="btn btn-primary" onClick={() => { setCreating(true); setMade(null); }}>Create a bot</button></div>}
        <Outcome error={error} done={done} />
      </Card>
      <Card title="Directory" note="To add a bot to a group, open the group and choose Add a bot (group admins).">
        <Async state={dir} empty={(d) => d.length === 0}>
          {(list) => (
            <ul className="plain stack">
              {list.map((b) => (
                <li key={b.id} className="stack" aria-label={b.name}>
                  <span className="row"><strong>{b.name}</strong><BotTags bot={b} /></span>
                  <p className="small muted flush">{b.description}</p>
                  <BotAbout bot={b} />
                </li>
              ))}
            </ul>
          )}
        </Async>
        <div className="row"><Link href="/chats" className="btn btn-sm">Go to your groups</Link></div>
      </Card>
    </div>
  );
}

"use client";
import Link from "next/link";
import { byoagent } from "@/lib/api";
import type { Usage } from "@/lib/api/byoagent";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { ConnectedApps } from "@/components/connectai/ConnectedApps";
import { SetupCard } from "@/components/connectai/SetupCard";
import "@/styles/connectai.css";

/** "Connect your AI": add Agora to the assistant you already use by pasting one link. Free for individuals. */
export default function ConnectAiPage() {
  const setup = useApi(() => byoagent.setup());
  const conns = useApi(() => byoagent.connections());
  const usage = useApi(() => byoagent.usage());
  const pending = useApi(() => byoagent.pendingApprovals());
  const waiting = pending.data?.length ?? 0;
  return (
    <>
      <PageHeader title="Connect your AI" showSubtitleOnPhone
        subtitle="Use Agora from the AI assistant you already have. Paste one link, allow it here, done. Free for individuals." />
      <div className="stack">
        {waiting > 0 && (
          <p className="alert spread">
            <span>{waiting} {waiting === 1 ? "draft is" : "drafts are"} waiting for your OK. Nothing is sent until you approve it.</span>
            <Link className="btn btn-sm btn-primary" href="/approvals">Review</Link>
          </p>
        )}
        <Async state={setup}>{(s) => <SetupCard setup={s} />}</Async>
        <section className="card stack" aria-labelledby="conn-h">
          <h2 id="conn-h">Connected AI apps</h2>
          <Async state={conns} empty={(d) => d.length === 0}
            emptyState={<p className="small muted">No app is connected yet. Follow the steps above; it appears here when you allow it.</p>}>
            {(list) => <ConnectedApps items={list} scopes={setup.data?.scopes ?? []} onChange={conns.reload} />}
          </Async>
        </section>
        <Async state={usage}>{(u) => <UsageCard usage={u} />}</Async>
        <section className="card stack" aria-labelledby="rules-h">
          <h2 id="rules-h">What a connected AI can and cannot do</h2>
          <ul className="small">
            <li>It acts for you and is always labelled as AI. What it does is logged, and you can read it under each app.</li>
            <li>It can never send or accept connect requests, pay, release deal money, vote or sign. It drafts; you approve.</li>
            <li>It sees only the profile fields you chose to share with AI, and other people only by their public profile or pen name.</li>
            <li>It reaches a group only when you choose that group for it, and never a group set to people only.</li>
            <li>For an hour after it reads what other people wrote, anything it wants to post in a group waits for your OK. You can change that for each app.</li>
            <li>You can disconnect an app at any time, and it loses access at once.</li>
          </ul>
          <p className="small muted">
            Using a tool that cannot sign in? <Link href="/own-agent">Make an access key</Link>. Prefer an assistant inside Agora?
            See <Link href="/settings">Settings</Link>.
          </p>
        </section>
      </div>
    </>
  );
}

function UsageCard({ usage }: { usage: Usage }) {
  return (
    <section className="card stack" aria-labelledby="usage-h">
      <h2 id="usage-h">Usage</h2>
      <p className="small">
        Plan: <strong>{usage.limits.label}</strong>. Your AI apps used Agora {usage.calls.toLocaleString()} times in the last 30 days.
        {usage.metered ? " Business plans are billed by use." : ` Free plan: up to ${usage.limits.owner_per_day.toLocaleString()} calls a day.`}
      </p>
    </section>
  );
}

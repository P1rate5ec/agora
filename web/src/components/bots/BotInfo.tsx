"use client";
// What a bot is, what it can see and do, and its commands, in the server's own words.
import type { Bot } from "@/lib/api/bots";
import { ReportContent } from "@/components/ReportContent";

/** Commands are stored without their slash. */
export const slash = (c: string) => `/${c.replace(/^\//, "")}`;

export function BotTags({ bot }: { bot: Bot }) {
  return (
    <span className="row">
      <span className="tag">{bot.label}</span>
      {bot.review && bot.review.state !== "agora" && <span className="tag">{bot.review.label}</span>}
      {bot.status !== "active" && <span className="tag">{bot.status_label ?? "Off"}</span>}
    </span>
  );
}

export function BotAbout({ bot }: { bot: Bot }) {
  const p = bot.permissions;
  return (
    <details className="small">
      <summary>What {bot.name} can see and do</summary>
      <div className="stack">
        {p?.warning && <p className="alert alert-warning flush">{p.warning}</p>}
        {p && p.sees.length > 0 && <div><strong>What this bot can see</strong><ul>{p.sees.map((x) => <li key={x}>{x}</li>)}</ul></div>}
        {p && p.does.length > 0 && <div><strong>What it can do</strong><ul>{p.does.map((x) => <li key={x}>{x}</li>)}</ul></div>}
        {bot.help && bot.help.length > 0 ? (
          <div><strong>Commands</strong><ul>{bot.help.map((h) => <li key={h.command}><code>{h.command}</code> {h.text}</li>)}</ul></div>
        ) : bot.commands.length > 0 && <p className="flush">Commands: {bot.commands.map(slash).join(", ")}</p>}
        <p className="flush muted">Write <code>@{bot.handle}</code> in the group chat to talk to it.</p>
        <div><ReportContent surface="bots:bot" id={bot.id} what="this bot" /></div>
      </div>
    </details>
  );
}

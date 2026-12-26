"use client";
// Steps per app, checked against each app's own help pages on 2026-12-25.
import Link from "next/link";
import { useState } from "react";
import { TabPanel, Tabs } from "@/components/kit";
import type { Setup } from "@/lib/api/byoagent";
import { CopyField } from "./CopyField";
import { isSensitive } from "./words";

type AppKey = "claude" | "claude-code" | "chatgpt" | "cursor" | "vscode" | "other";
const APPS: { id: AppKey; label: string }[] = [
  { id: "claude", label: "Claude" },
  { id: "claude-code", label: "Claude Code" },
  { id: "chatgpt", label: "ChatGPT" },
  { id: "cursor", label: "Cursor" },
  { id: "vscode", label: "VS Code" },
  { id: "other", label: "Other" },
];

/** One-tap install links the editors understand. They only carry the public Agora link, never a key. */
export const cursorLink = (url: string) =>
  `cursor://anysphere.cursor-deeplink/mcp/install?name=agora&config=${encodeURIComponent(btoa(JSON.stringify({ url })))}`;
export const vscodeLink = (url: string) =>
  `vscode:mcp/install?${encodeURIComponent(JSON.stringify({ name: "agora", type: "http", url }))}`;

function Steps({ app, url }: { app: AppKey; url: string }) {
  if (app === "claude") {
    return (
      <>
        <ol>
          <li>On claude.ai or in the Claude desktop app, open <strong>Customize</strong>, then <strong>Connectors</strong>.</li>
          <li>Choose <strong>Add custom connector</strong> and paste your Agora link. Name it Agora if asked, and keep the suggested sign-in settings.</li>
          <li>Choose <strong>Add</strong>, then <strong>Connect</strong>. Agora opens and asks what Claude may do. Allow it, and you are done.</li>
        </ol>
        <p className="muted">
          The free Claude plan allows one custom connector. On Team and Enterprise plans an owner adds the link first, then you choose Connect.
        </p>
      </>
    );
  }
  if (app === "claude-code") {
    return (
      <>
        <p>Run this in your terminal. Then start Claude Code, type <code>/mcp</code>, choose agora and sign in.</p>
        <CopyField label="Command" value={`claude mcp add --transport http --scope user agora ${url}`} />
      </>
    );
  }
  if (app === "chatgpt") {
    return (
      <>
        <ol>
          <li>On chatgpt.com, open <strong>Plugins</strong>, choose the plus button, then <strong>Add custom MCP server</strong>.</li>
          <li>Name it Agora, paste your Agora link as the server URL and choose <strong>OAuth</strong> sign-in.</li>
          <li>Accept ChatGPT&apos;s warning about custom servers and choose <strong>Create as a plugin</strong>.</li>
          <li>Install the plugin and sign in. Agora asks what ChatGPT may do. Allow it, and you are done.</li>
        </ol>
        <p className="muted">A work or school ChatGPT account may need its admin to allow custom servers.</p>
      </>
    );
  }
  if (app === "cursor") {
    return (
      <>
        <p><a className="btn" href={cursorLink(url)}>Add to Cursor</a></p>
        <p>Cursor opens and asks you to confirm. Sign in when it asks.</p>
        <p>If the button does nothing, add this to the file <code>~/.cursor/mcp.json</code>:</p>
        <CopyField label="Cursor configuration" value={JSON.stringify({ mcpServers: { agora: { url } } })} />
      </>
    );
  }
  if (app === "vscode") {
    return (
      <>
        <p><a className="btn" href={vscodeLink(url)}>Add to VS Code</a></p>
        <p>VS Code opens the server&apos;s details. Choose Install, then sign in when it asks.</p>
        <p>If the button does nothing, add this to <code>.vscode/mcp.json</code> in your project:</p>
        <CopyField label="VS Code configuration" value={JSON.stringify({ servers: { agora: { type: "http", url } } })} />
      </>
    );
  }
  return (
    <>
      <p>Any AI tool that supports remote MCP servers with sign-in works with your Agora link.</p>
      <p>A tool that only takes a fixed key needs an <Link href="/own-agent">access key</Link>.</p>
    </>
  );
}

export function SetupCard({ setup }: { setup: Setup }) {
  const [app, setApp] = useState<AppKey>("claude");
  return (
    <section className="card stack" aria-labelledby="setup-h">
      <h2 id="setup-h">Add Agora to your AI</h2>
      <CopyField label="Your Agora link" value={setup.mcp_url} />
      <Tabs base="connect-app" label="Choose your AI app" items={APPS} value={app} onChange={(id) => setApp(id as AppKey)} />
      <TabPanel base="connect-app" id={app} className="stack small">
        <Steps app={app} url={setup.mcp_url} />
      </TabPanel>
      <details className="small">
        <summary>Permissions an AI app can ask for</summary>
        <ul>
          {setup.scopes.map((s) => <li key={s.scope}>{s.text}{isSensitive(s) ? " (off unless you turn it on)" : ""}</li>)}
        </ul>
      </details>
    </section>
  );
}

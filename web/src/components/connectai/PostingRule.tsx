"use client";
// What happens to an AI's posts in the hour after it read other people's messages. The server enforces it; letting the
// AI post without asking takes reading the server's warning first.
import { useState } from "react";
import { byoagent } from "@/lib/api";
import type { AfterReading } from "@/lib/api/byoagent";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";

export function PostingRule({ agentId, agentName, value, onSaved }: {
  agentId: string; agentName: string; value: AfterReading; onSaved: () => void;
}) {
  const [mode, setMode] = useState(value);
  const [error, setError] = useState<string | null>(null);
  const warning = useApi(() => byoagent.postingWarning());
  async function save(next: AfterReading) {
    setError(null);
    try {
      setMode((await byoagent.setPosting(agentId, next, next === "direct")).after_reading ?? next);
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save. Try again.");
    }
  }
  return (
    <div className="stack">
      <p className="small flush" role="status">
        {mode === "ask"
          ? `For an hour after ${agentName} reads what other people wrote, its group posts wait for your OK.`
          : `${agentName} posts without asking, even right after reading what other people wrote.`}
      </p>
      {mode === "ask" ? (
        <>
          {warning.data && <p className="small muted flush">{warning.data.text}</p>}
          <div><ConfirmButton label="Let it post without asking" question={`I read the warning. Let ${agentName} post without asking?`} yesLabel="Yes, let it post"
            disabled={!warning.data} onConfirm={() => save("direct")} /></div>
        </>
      ) : <div><button type="button" className="btn btn-sm" onClick={() => void save("ask")}>Ask me first</button></div>}
      {error && <p role="alert" className="alert alert-error small">{error}</p>}
    </div>
  );
}

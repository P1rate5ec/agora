"use client";
// Group page > More > Share an update: a member posts a short update about the group's work on their own Home feed
// (POST /feed/groups/{id}/share-summary). It is the member's own post, under their name; the sheet says so, and
// reminds them that the group's chat is private.
import { useState } from "react";
import { feed } from "@/lib/api/feed";
import { ApiError } from "@/lib/api/http";
import { isFeedReconnect } from "@/lib/feed/reconnect";
import type { Group } from "@/lib/api/groups";
import { BottomSheet, SegmentedControl, toast } from "@/components/kit";

const MAX = 2000;

export function ShareUpdateSheet({ group, open, onClose }: { group: Pick<Group, "id" | "name">; open: boolean; onClose: () => void }) {
  const [text, setText] = useState("");
  const [vis, setVis] = useState<"public" | "unlisted">("public");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const body = text.trim();
  const left = MAX - text.length;
  async function post() {
    if (!body) {
      setErr("Write the update first.");
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await feed.shareGroupSummary(group.id, body, vis);
      setText("");
      onClose();
      toast({ message: "Posted to your feed", tone: "success" });
    } catch (e) {
      if (isFeedReconnect(e)) onClose();  // the shell shows the "Connect your feed" step
      else if (e instanceof ApiError && /not allowed/i.test(e.message)) setErr("This text can't be posted. Remove anything that breaks the community rules and try again.");
      else if (e instanceof ApiError && e.status === 403) setErr("Only members of this group can share an update from it.");
      else setErr(e instanceof ApiError && e.status === 0 ? e.message : "Could not post the update. Try again.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <BottomSheet open={open} onClose={() => !busy && onClose()} title="Share an update" width={560}
      description={`A post on your own feed, under your name, about what ${group.name} is working on.`}
      footer={<div className="sheet-foot">
        <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancel</button>
        <button type="button" className="btn btn-primary" onClick={() => void post()} disabled={busy}>{busy ? "Posting…" : "Post update"}</button>
      </div>}>
      <div className="stack">
        <div className="field">
          <label htmlFor="gshare-text">Update</label>
          <textarea id="gshare-text" rows={5} maxLength={MAX} value={text} onChange={(e) => setText(e.target.value)}
            aria-describedby="gshare-hint" />
          <p id="gshare-hint" className="small muted flush">
            The group&apos;s chat is private: share only what the group is happy to make public.
            {left <= 200 && ` ${left} characters left.`}
          </p>
        </div>
        <SegmentedControl label="Who can see it" value={vis} onChange={(v) => setVis(v as "public" | "unlisted")}
          options={[{ value: "public", label: "Everyone" }, { value: "unlisted", label: "Only with the link" }]} />
        {err && <p role="alert" className="alert alert-error">{err}</p>}
      </div>
    </BottomSheet>
  );
}

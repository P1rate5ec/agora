"use client";
// Admin: signed, expiring, revocable invite links (Kimi M10, plan Phase 2 item 5) and the group's visibility.
import { Select } from "@/components/kit/Select";
import { formatDay } from "@/lib/format";
import { useState, type FormEvent } from "react";
import { groups, type GroupVisibility, type InviteLink } from "@/lib/api/groups";
import { groupJoinLink, inviteLinkUrl } from "@/lib/groupLink";
import { useApi } from "@/lib/useApi";
import { ActionItem, ActionList, ErrorState, Skeleton } from "@/components/kit";
import { copyText } from "./GroupActions";

const EXPIRY: { hours: number; label: string }[] = [
  { hours: 24, label: "1 day" },
  { hours: 24 * 7, label: "7 days" },
  { hours: 24 * 30, label: "30 days" },
];
const USES = [1, 5, 10, 25, 50];
const STATUS_TEXT: Record<InviteLink["status"], string> = {
  active: "Active", revoked: "Revoked", expired: "Expired", used_up: "Used up",
};

function errText(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback;
}

function CopyButton({ text, label }: { text: string; label: string }) {
  return <button type="button" className="btn btn-sm" onClick={() => void copyText(text, "Link")} aria-label={`Copy ${label}`}>Copy</button>;
}

export function InviteLinks({ groupId }: { groupId: string }) {
  const list = useApi(() => groups.links(groupId), [groupId]);
  const [uses, setUses] = useState(1);
  const [hours, setHours] = useState(24 * 7);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      await groups.createLink(groupId, { max_uses: uses, expires_in_hours: hours });
      setMsg({ ok: true, text: "Invite link created. Copy it below and send it to the people you want in the group." });
      list.reload();
    } catch (err) {
      setMsg({ ok: false, text: errText(err, "Could not create the link") });
    } finally {
      setBusy(false);
    }
  }
  async function revoke(link: InviteLink) {
    try {
      await groups.revokeLink(groupId, link.id);
      setMsg({ ok: true, text: "Link revoked. It no longer works." });
      list.reload();
    } catch (err) {
      setMsg({ ok: false, text: errText(err, "Could not revoke the link") });
    }
  }

  return (
    <section className="stack" aria-label="Invite links">
      <p className="small muted flush">
        Anyone who opens an active link joins the group straight away, so send it only to people you want in.
        Links expire, can be single use, and you can revoke them at any time.
      </p>
      <form className="glink-form" onSubmit={create} aria-label="Create an invite link">
        <div className="field">
          <label htmlFor={`link-uses-${groupId}`}>Uses</label>
          <Select id={`link-uses-${groupId}`} value={String(uses)} onChange={(v) => setUses(Number(v))} options={USES.map((u) => ({ value: String(u), label: u === 1 ? "Single use" : `Up to ${u} people` }))} />
        </div>
        <div className="field">
          <label htmlFor={`link-exp-${groupId}`}>Expires after</label>
          <Select id={`link-exp-${groupId}`} value={String(hours)} onChange={(v) => setHours(Number(v))} options={EXPIRY.map((x) => ({ value: String(x.hours), label: x.label }))} />
        </div>
        <button className="btn btn-primary" type="submit" disabled={busy}>{busy ? "Creating…" : "Create link"}</button>
      </form>
      {msg && <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "small" : "small alert-error"}>{msg.text}</p>}
      {list.error ? (
        <ErrorState compact message={`Could not load invite links: ${list.error}`} onRetry={list.reload} />
      ) : list.loading ? (
        <Skeleton variant="line" count={2} />
      ) : (list.data ?? []).length === 0 ? (
        <p className="small muted">No invite links yet.</p>
      ) : (
        <ul className="mlist" aria-label="Invite links">
          {list.data!.map((l, i) => {
            const url = inviteLinkUrl(l.path);
            const label = `invite link ${i + 1}`;
            return (
              <li key={l.id} className="glink">
                <div className="row">
                  <span className="tag" data-status={l.status}>{STATUS_TEXT[l.status]}</span>
                  <span className="small muted">
                    {l.uses} of {l.max_uses} {l.max_uses === 1 ? "use" : "uses"} · expires {formatDay(l.expires_at)}
                  </span>
                </div>
                {l.status === "active" && (
                  <div className="glink-url">
                    <code className="small">{url}</code>
                    <CopyButton text={url} label={label} />
                    <button type="button" className="btn btn-sm" onClick={() => revoke(l)} aria-label={`Revoke ${label}`}>Revoke</button>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

/** Private (invite only) or public (listed in the directory; people ask to join and an admin approves). */
export function GroupVisibilityForm({ groupId, initial, onSaved }: { groupId: string; initial: GroupVisibility; onSaved?: (v: GroupVisibility) => void }) {
  const [v, setV] = useState<GroupVisibility>(initial);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  async function save(next: GroupVisibility) {
    if (next === v) return;
    const before = v;
    setV(next);
    try {
      await groups.update(groupId, { visibility: next });
      onSaved?.(next);
      setMsg({ ok: true, text: next === "public" ? "The group is now listed in the public directory." : "The group is now private: only people you invite can join." });
    } catch (err) {
      setV(before);
      setMsg({ ok: false, text: errText(err, "Could not change who can find the group") });
    }
  }
  return (
    <div className="stack">
      <ActionList radio label="Who can find this group">
        <ActionItem glyph="private" checked={v === "private"} onClick={() => void save("private")}>
          <strong>Private</strong><span className="gopt-help">Not listed. People join with an invite or an invite link.</span>
        </ActionItem>
        <ActionItem glyph="open" checked={v === "public"} onClick={() => void save("public")}>
          <strong>Public</strong><span className="gopt-help">Listed in the group directory and search. People ask to join and an admin approves.</span>
        </ActionItem>
      </ActionList>
      {v === "public" && (
        <div className="glink-url">
          <span className="small muted">Directory link:</span>
          <code className="small">{groupJoinLink(groupId)}</code>
          <CopyButton text={groupJoinLink(groupId)} label="directory link" />
        </div>
      )}
      {msg && <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "small" : "small alert-error"}>{msg.text}</p>}
    </div>
  );
}

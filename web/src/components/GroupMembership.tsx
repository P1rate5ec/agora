"use client";
// Group invitations, join requests and inviting connections (services/agora/modules/groups/router.py).
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { groups, requests } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import { search, type SearchResult } from "@/lib/api/search";
import { groupJoinLink, parseGroupRef } from "@/lib/groupLink";
import type { GroupMember } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";

function errText(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback;
}

/** Pending invitations to me, with accept / decline. Renders nothing when there are none. */
export function GroupInvitations({ onJoined }: { onJoined: () => void }) {
  const inv = useApi(() => groups.invites(), []);
  const [err, setErr] = useState<string | null>(null);
  if (!inv.data?.length) return null;
  async function answer(id: string, accept: boolean) {
    try {
      await (accept ? groups.acceptInvite(id) : groups.declineInvite(id));
      setErr(null);
      inv.reload();
      if (accept) onJoined();
    } catch (e) {
      setErr(errText(e, "Could not answer the invitation"));
    }
  }
  return (
    <section className="card stack" aria-labelledby="invites-h" style={{ marginBottom: 16 }}>
      <h2 id="invites-h">Invitations</h2>
      {inv.data.map((i) => (
        <div key={i.id} className="spread">
          <span>You are invited to <strong>{i.group_name}</strong></span>
          <div className="row">
            <button type="button" className="btn btn-sm btn-primary" onClick={() => answer(i.id, true)}>Accept<span className="sr-only"> {i.group_name}</span></button>
            <button type="button" className="btn btn-sm" onClick={() => answer(i.id, false)}>Decline<span className="sr-only"> {i.group_name}</span></button>
          </div>
        </div>
      ))}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </section>
  );
}

/** Ask to join a group (audit Kimi M10): paste an invite link, type a group's name, or (old path) its id. A name is
 * looked up with the groups search; an admin approves every request. `initialRef` pre-fills it (the /join/<id> page). */
export function JoinGroupForm({ initialRef = "", fromLink = false }: { initialRef?: string; fromLink?: boolean }) {
  const [ref, setRef] = useState(initialRef);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [found, setFound] = useState<SearchResult[] | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string; href?: string } | null>(null);
  const linkId = fromLink ? parseGroupRef(initialRef) : null;
  // Opening a link to a group I am already in: say so and link to it (members can read the group, others get 403/404).
  const already = useApi(
    () => (linkId?.kind === "id" ? groups.get(linkId.id).then((g) => g, () => null) : Promise.resolve(null)),
    [linkId?.kind === "id" ? linkId.id : ""],
  );

  async function ask(groupId: string) {
    setBusy(true);
    try {
      await groups.requestJoin(groupId, note.trim());
      setMsg({ ok: true, text: "Request sent. A group admin will answer." });
      setRef("");
      setNote("");
      setFound(null);
    } catch (err) {
      const notFound = err instanceof ApiError && err.status === 404;
      setMsg({ ok: false, text: notFound ? "No group found for that link or name." : errText(err, "Could not send the request") });
    } finally {
      setBusy(false);
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setMsg(null);
    const parsed = parseGroupRef(ref);
    if (parsed.kind === "empty") return;
    if (parsed.kind === "id") return ask(parsed.id);
    setBusy(true);
    try {
      const res = await search.query(parsed.q, "groups", 10);
      const hits = res.results.filter((r) => r.type === "groups");
      setFound(hits);
      // Old path: a typed id that the search does not know is still tried as an id.
      if (!hits.length && !/\s/.test(parsed.q)) { setBusy(false); return ask(parsed.q); }
      if (!hits.length) setMsg({ ok: false, text: "No group found. Ask a member for the group's invite link." });
    } catch (err) {
      setMsg({ ok: false, text: errText(err, "Could not search groups") });
    } finally {
      setBusy(false);
    }
  }

  if (already.data) {
    return (
      <section className="card stack" aria-labelledby="join-h" style={{ marginTop: 24 }}>
        <h2 id="join-h">You are already a member of {already.data.name}</h2>
        <div className="row"><Link className="btn btn-primary" href={`/chats/${encodeURIComponent(already.data.id)}`}>Open the group</Link></div>
      </section>
    );
  }
  return (
    <form className="card stack" onSubmit={submit} aria-labelledby="join-h" style={{ marginTop: 24 }}>
      <h2 id="join-h">Ask to join a group</h2>
      <p className="small muted">Paste the invite link a member shared with you, or search by the group&apos;s name.</p>
      <div className="field">
        <label htmlFor="join-id">Invite link or group name</label>
        <input id="join-id" required value={ref} placeholder="https://…/join/… or a group name" autoComplete="off"
          onChange={(e) => { setRef(e.target.value); setFound(null); }} />
      </div>
      <div className="field">
        <label htmlFor="join-note">Note to the admins (optional)</label>
        <textarea id="join-note" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      </div>
      <div className="row">
        <button className="btn btn-sm btn-primary" type="submit" disabled={!ref.trim() || busy}>
          {parseGroupRef(ref).kind === "name" ? "Find group" : "Ask to join"}
        </button>
        {msg && <span role={msg.ok ? "status" : "alert"} className={msg.ok ? "small" : "small alert-error"}>{msg.text}</span>}
      </div>
      {found && found.length > 0 && (
        <ul className="stack plain" aria-label="Groups found">
          {found.map((g) => (
            <li key={g.id} className="spread">
              <span><strong>{g.title}</strong>{g.snippet ? <span className="small muted"> {g.snippet}</span> : null}</span>
              {g.member
                ? <Link className="btn btn-sm" href={`/chats/${encodeURIComponent(g.id)}`} aria-label={`Open ${g.title}`}>Open</Link>
                : <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => ask(g.id)} aria-label={`Ask to join ${g.title}`}>Ask to join</button>}
            </li>
          ))}
        </ul>
      )}
    </form>
  );
}

/** Admin tools on a group page: invite a connection, answer join requests. */
export function GroupAdminPanel({ groupId, members, onChange }: { groupId: string; members: GroupMember[]; onChange: () => void }) {
  const conns = useApi(() => requests.connections(), []);
  const reqs = useApi(() => groups.joinRequests(groupId), [groupId]);
  const [pick, setPick] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const inGroup = new Set(members.map((m) => m.user_id));
  const candidates = (conns.data ?? []).filter((c) => !inGroup.has(c.user_id));
  async function invite(e: FormEvent) {
    e.preventDefault();
    try {
      await groups.invite(groupId, pick);
      setMsg({ ok: true, text: "Invitation sent." });
      setPick("");
    } catch (err) {
      setMsg({ ok: false, text: errText(err, "Could not invite") });
    }
  }
  async function decide(id: string, approve: boolean) {
    try {
      await groups.decideJoin(groupId, id, approve);
      reqs.reload();
      if (approve) onChange();
    } catch (err) {
      setMsg({ ok: false, text: errText(err, "Could not answer the request") });
    }
  }
  return (
    <section className="card stack" style={{ marginTop: 16 }} aria-labelledby="admin-h">
      <h2 id="admin-h">Members: invite and approve</h2>
      <InviteLink groupId={groupId} />
      <form className="row" onSubmit={invite} aria-label="Invite a connection">
        <label htmlFor="invite-pick" className="sr-only">Connection to invite</label>
        <select id="invite-pick" value={pick} onChange={(e) => setPick(e.target.value)} required>
          <option value="">{candidates.length ? "Choose a connection" : "No connections to invite"}</option>
          {candidates.map((c) => <option key={c.user_id} value={c.user_id}>{c.display_name}</option>)}
        </select>
        <button className="btn btn-sm btn-primary" type="submit" disabled={!pick}>Invite</button>
      </form>
      {(reqs.data ?? []).length > 0 && (
        <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }} aria-label="Join requests">
          {reqs.data!.map((r) => (
            <li key={r.id} className="spread">
              <span><strong>{r.display_name}</strong> asks to join{r.note ? `: ${r.note}` : ""}</span>
              <div className="row">
                <button type="button" className="btn btn-sm btn-primary" onClick={() => decide(r.id, true)}>Approve</button>
                <button type="button" className="btn btn-sm" onClick={() => decide(r.id, false)}>Decline</button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {msg && <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "small" : "small alert-error"}>{msg.text}</p>}
    </section>
  );
}

/** The group's invite link with a copy button (audit Kimi M10: no raw id to pass around). */
function InviteLink({ groupId }: { groupId: string }) {
  const link = groupJoinLink(groupId);
  const [copied, setCopied] = useState<boolean | null>(null);
  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }
  return (
    <div className="stack">
      <p className="small muted flush">Invite link to share (people who open it can ask to join; you approve them below):</p>
      <div className="row">
        <code className="small" style={{ overflowWrap: "anywhere" }}>{link}</code>
        <button type="button" className="btn btn-sm" onClick={copy}>Copy link</button>
        {copied !== null && <span role="status" className="small">{copied ? "Copied." : "Copy failed: select the link and copy it."}</span>}
      </div>
    </div>
  );
}

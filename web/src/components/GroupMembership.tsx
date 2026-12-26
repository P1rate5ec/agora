"use client";
// Group invitations, join requests and inviting connections (services/agora/modules/groups/router.py).
import { Select } from "@/components/kit/Select";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { groups, requests } from "@/lib/api";
import { ApiError } from "@/lib/api/http";
import { search, type SearchResult } from "@/lib/api/search";
import { parseGroupRef } from "@/lib/groupLink";
import type { GroupCard, GroupMember } from "@/lib/api/groups";
import { useApi } from "@/lib/useApi";
import { GroupPreviewCard, JoinByLink } from "@/components/groups/JoinPreview";
import { MembershipBadge } from "@/components/groups/MembershipState";
import { GroupInterviews, interviewError, useGroupInterviews } from "@/components/groups/GroupInterviews";
import { Avatar, EmptyState, SectionHeading, Skeleton, toast } from "@/components/kit";
import "@/styles/chats.css";
import { ReportContent } from "@/components/ReportContent";

function errText(e: unknown, fallback: string): string {
  return e instanceof Error ? e.message : fallback;
}

/** Pending invitations to me, with accept / decline. Renders nothing when there are none. */
export function GroupInvitations({ onJoined }: { onJoined: () => void }) {
  const inv = useApi(() => groups.invites(), []);
  const [err, setErr] = useState<string | null>(null);
  if (!inv.data?.length) return null;
  async function answer(id: string, accept: boolean) {
    const before = inv.data ?? [];
    const it = before.find((x) => x.id === id);
    inv.setData(before.filter((x) => x.id !== id)); // optimistic: the card goes at once, comes back on failure
    try {
      await (accept ? groups.acceptInvite(id) : groups.declineInvite(id));
      setErr(null);
      toast({ message: accept ? `You joined ${it?.group_name ?? "the group"}` : "Invitation declined", tone: accept ? "success" : "info" });
      inv.reload();
      if (accept) onJoined();
    } catch (e) {
      inv.setData(before);
      setErr(errText(e, "Could not answer the invitation"));
    }
  }
  return (
    <section className="inbox-section ginvites" aria-labelledby="invites-h">
      <SectionHeading id="invites-h" glyph="send">Invitations</SectionHeading>
      {inv.data.map((i) => (
        <div key={i.id} className="invite-card">
          <Avatar name={i.group_name} size="md" kind="group" />
          <div className="inbox-main">
            <strong className="inbox-name">{i.group_name}</strong>
            <span className="small muted">invited you to join</span>
          </div>
          <div className="invite-acts">
            <button type="button" className="btn btn-sm btn-primary" onClick={() => answer(i.id, true)}>Accept<span className="sr-only"> {i.group_name}</span></button>
            <button type="button" className="btn btn-sm" onClick={() => answer(i.id, false)}>Decline<span className="sr-only"> {i.group_name}</span></button>
          </div>
        </div>
      ))}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
    </section>
  );
}

/** Join a group (audit Kimi M10). A signed invite link (`/join/<token>`) opens a preview and joins at once. Otherwise
 * paste a group link, type a group's name, or (old path) its id: a name is looked up with the groups search and an
 * admin approves every request. `initialRef` pre-fills it (the /join/<ref> page). */
export function JoinGroupForm({ initialRef = "", fromLink = false, bare = false }: { initialRef?: string; fromLink?: boolean; bare?: boolean }) {
  const initial = parseGroupRef(initialRef);
  const [token, setToken] = useState<string | null>(fromLink && initial.kind === "token" ? initial.token : null);
  if (token) return <JoinByLink token={token} />;
  return <AskToJoinForm initialRef={initialRef} fromLink={fromLink} onToken={setToken} bare={bare} />;
}

function AskToJoinForm({ initialRef, fromLink, onToken, bare }: { initialRef: string; fromLink: boolean; onToken: (t: string) => void; bare: boolean }) {
  const [ref, setRef] = useState(initialRef);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [found, setFound] = useState<SearchResult[] | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string; href?: string } | null>(null);
  const linkId = fromLink ? parseGroupRef(initialRef) : null;
  // Opening `/join/<group id>`: show the group's card and my state when I may see it (public groups, or groups I am
  // in, invited to, asked to join, removed or banned from); otherwise the plain form (same as an unknown group).
  const preview = useApi<GroupCard | null>(
    () => (linkId?.kind === "id" ? groups.preview(linkId.id).catch(() => null) : Promise.resolve(null)),
    [linkId?.kind === "id" ? linkId.id : ""],
  );

  async function ask(groupId: string) {
    setBusy(true);
    try {
      await groups.requestJoin(groupId, note.trim());
      setMsg({ ok: true, text: "Request sent. A group admin will answer." });
      if (preview.data) preview.reload();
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
    if (parsed.kind === "token") return onToken(parsed.token);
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

  if (preview.data) {
    return (
      <section className="stack" aria-labelledby="join-h" style={{ marginTop: 24 }}>
        <h2 id="join-h" className="sr-only">Join {preview.data.name}</h2>
        <GroupPreviewCard card={preview.data} onAsk={ask} busy={busy} />
        {msg && <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "small" : "small alert-error"}>{msg.text}</p>}
      </section>
    );
  }
  return (
    <form className={bare ? "stack" : "card stack"} onSubmit={submit} aria-labelledby="join-h" style={bare ? undefined : { marginTop: 24 }}>
      <h2 id="join-h" className={bare ? "sr-only" : undefined}>Ask to join a group</h2>
      <p className="small muted">Paste the invite link someone sent you, or search public groups by name.{" "}
        <Link href="/groups/explore">Browse public groups</Link></p>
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
          {parseGroupRef(ref).kind === "name" ? "Find group" : parseGroupRef(ref).kind === "token" ? "Open invite" : "Ask to join"}
        </button>
        {msg && <span role={msg.ok ? "status" : "alert"} className={msg.ok ? "small" : "small alert-error"}>{msg.text}</span>}
      </div>
      {found && found.length > 0 && (
        <ul className="stack plain" aria-label="Groups found">
          {found.map((g) => (
            <li key={g.id} className="spread">
              <span><strong>{g.title}</strong>{g.state ? <> <MembershipBadge state={g.state} /></> : null}{g.snippet ? <span className="small muted"> {g.snippet}</span> : null}</span>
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

/** Admin: invite someone I am connected with (only connections can be invited). */
export function InviteConnection({ groupId, members }: { groupId: string; members: GroupMember[] }) {
  const conns = useApi(() => requests.connections(), []);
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
  return (
    <div className="stack">
      <p className="small muted flush">Only people you are connected with can be invited. They choose whether to join.</p>
      <form className="gform-row" onSubmit={invite} aria-label="Invite a connection">
        <label htmlFor="invite-pick" className="sr-only">Connection to invite</label>
        <Select id="invite-pick" value={pick} onChange={(v) => setPick(v)} required options={[{ value: "", label: candidates.length ? "Choose a connection" : "No connections to invite" }, ...candidates.map((c) => ({ value: String(c.user_id), label: c.display_name }))]} />
        <button className="btn btn-primary" type="submit" disabled={!pick}>Invite</button>
      </form>
      {msg && <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "small" : "small alert-error"}>{msg.text}</p>}
    </div>
  );
}

/** Admin: answer requests to join. `onChange` runs after an approval (the member list grows). */
export function JoinRequests({ groupId, onChange, state }: {
  groupId: string; onChange: () => void; state?: ReturnType<typeof useJoinRequests>;
}) {
  const own = useJoinRequests(state ? null : groupId);
  const reqs = state ?? own;
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const interviews = useGroupInterviews(groupId);
  const interviewing = new Set((interviews.data ?? []).map((iv) => iv.newcomer_id));
  const names = Object.fromEntries((reqs.data ?? []).map((r) => [r.user_id, r.display_name]));
  async function interview(r: { user_id: string; display_name: string }) {
    try {
      const iv = await requests.startGroupInterview(groupId, r.user_id);
      setMsg({ ok: true, text: `Interview opened with ${r.display_name}. ${iv.conversation_id ? "The interview chat is in your Chats" : "The interview chat is being opened"}; decide here when you are ready.` });
      interviews.setData((cur) => [iv, ...(cur ?? []).filter((x) => x.id !== iv.id)]); // its links show at once
    } catch (err) {
      setMsg({ ok: false, text: interviewError(err, "Could not open the interview. Try again.") });
    }
  }
  async function decide(id: string, approve: boolean) {
    try {
      await groups.decideJoin(groupId, id, approve);
      setMsg({ ok: true, text: approve ? "Request approved." : "Request declined." });
      reqs.reload();
      if (approve) onChange();
    } catch (err) {
      setMsg({ ok: false, text: errText(err, "Could not answer the request") });
    }
  }
  const list = reqs.data ?? [];
  return (
    <div className="stack">
      {reqs.error ? (
        <div className="row">
          <p role="alert" className="small alert-error flush">Could not load join requests: {reqs.error}</p>
          <button type="button" className="btn btn-sm" onClick={reqs.reload}>Try again</button>
        </div>
      ) : reqs.loading && !reqs.data ? <Skeleton variant="row" count={2} />
        : list.length === 0 ? <EmptyState compact glyph="wait" title="No requests right now" text="People who ask to join appear here." />
          : (
            <ul className="mlist" aria-label="Join requests">
              {list.map((r) => (
                <li key={r.id} className="greq">
                  <Avatar name={r.display_name} userId={r.user_id} size="md" />
                  <div className="greq-main">
                    <strong>{r.display_name}</strong>{r.was_removed && <> <span className="tag">Removed before</span></>}
                    {r.note && <p className="small muted flush">{r.note}</p>}
                    {r.note && <div><ReportContent surface="groups:join_note" id={r.id} what="this note" /></div>}
                  </div>
                  <div className="greq-acts">
                    <button type="button" className="btn btn-sm btn-primary" onClick={() => decide(r.id, true)}>Approve</button>
                    {!interviewing.has(r.user_id) && (
                      <button type="button" className="btn btn-sm" aria-label={`Interview ${r.display_name} first`} onClick={() => void interview(r)}>Interview first</button>
                    )}
                    <button type="button" className="btn btn-sm" onClick={() => decide(r.id, false)}>Decline</button>
                  </div>
                </li>
              ))}
            </ul>
          )}
      {msg && <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "small" : "small alert-error"}>{msg.text}</p>}
      <GroupInterviews state={interviews} names={names} onDecided={(admitted) => { reqs.reload(); if (admitted) onChange(); }} />
    </div>
  );
}

/** Join requests for a group (null = do not load). */
export function useJoinRequests(groupId: string | null) {
  return useApi(() => (groupId ? groups.joinRequests(groupId) : Promise.resolve([])), [groupId]);
}

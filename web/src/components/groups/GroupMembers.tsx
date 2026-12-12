"use client";
// Members of a group: the first five as rows, everyone in a sheet. Pictures go through Avatar with the member's id,
// which shows only what the viewer may see; AI agents get the agent avatar and an AI label (M65). Admins manage a
// member from the sheet: a menu per row (view profile, remove, ban), each removal or ban behind a confirmation. The
// sheet switches views instead of stacking a second sheet on top.
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { groups, type GroupMember } from "@/lib/api/groups";
import type { ApiState } from "@/lib/useApi";
import { AiLabel } from "@/components/ui";
import { ActionItem, ActionList, Avatar, BottomSheet, EmptyState, ErrorState, IconButton, SectionHeading, Skeleton, toast } from "@/components/kit";
import { MoreIcon } from "@/components/ChatList";
import "@/styles/chats.css";

const PREVIEW = 5;

export function MemberRow({ m, end }: { m: GroupMember; end?: ReactNode }) {
  return (
    <li className="mrow">
      <Avatar name={m.is_agent ? "" : m.display_name} userId={m.is_agent ? null : m.user_id} kind={m.is_agent ? "agent" : "person"} size="md" />
      <span className="mrow-name">
        {m.is_agent ? <strong>{m.display_name}</strong> : <strong><Link href={`/profile/${encodeURIComponent(m.user_id)}`}>{m.display_name}</Link></strong>}
      </span>
      {m.is_agent && <AiLabel />}
      {m.role === "admin" && <span className="tag">Admin</span>}
      {end}
    </li>
  );
}

type Step = "menu" | "remove" | "ban";
const CONFIRM: Record<Exclude<Step, "menu">, { title: (n: string) => string; text: string; button: string; done: (n: string) => string }> = {
  remove: { title: (n) => `Remove ${n}?`, button: "Remove",
    text: "They leave the group and its chat. Only an admin can invite them back.",
    done: (n) => `${n} was removed. Only an admin can invite them back.` },
  ban: { title: (n) => `Ban ${n}?`, button: "Ban",
    text: "They are removed and cannot rejoin or ask to join. You can lift the ban later in Manage group.",
    done: (n) => `${n} is banned and cannot rejoin.` },
};

/** Everyone in the group. `canManage` (admins) adds a menu to every member who is not an admin. */
export function MembersSheet({ open, onClose, members, groupId, canManage = false, onChange }: {
  open: boolean; onClose: () => void; members: GroupMember[]; groupId: string; canManage?: boolean; onChange?: () => void;
}) {
  const [sel, setSel] = useState<{ m: GroupMember; step: Step } | null>(null);
  const [find, setFind] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const close = () => { if (busy) return; setSel(null); setErr(null); onClose(); };
  const back = () => { setErr(null); setSel(sel && sel.step !== "menu" ? { m: sel.m, step: "menu" } : null); };

  async function act(kind: "remove" | "ban", m: GroupMember) {
    setBusy(true);
    setErr(null);
    try {
      await (kind === "ban" ? groups.ban(groupId, m.user_id) : groups.removeMember(groupId, m.user_id));
      toast({ message: CONFIRM[kind].done(m.display_name), tone: "success" });
      setSel(null);
      onChange?.();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not do that");
    } finally {
      setBusy(false);
    }
  }

  const q = find.trim().toLowerCase();
  const list = members.filter((m) => !q || m.display_name.toLowerCase().includes(q));
  const confirm = sel && sel.step !== "menu" ? { ...CONFIRM[sel.step], step: sel.step } : null;
  const title = confirm && sel ? confirm.title(sel.m.display_name) : sel ? sel.m.display_name : `Members (${members.length})`;
  const footer = confirm && sel ? (
    <div className="sheet-foot">
      <button type="button" className="btn" onClick={back} disabled={busy}>Back</button>
      <button type="button" className="btn btn-danger" onClick={() => void act(confirm.step, sel.m)} disabled={busy}>
        {busy ? "Working…" : confirm.button}
      </button>
    </div>
  ) : sel ? <div className="sheet-foot"><button type="button" className="btn" onClick={back}>Back to members</button></div> : undefined;
  return (
    <BottomSheet open={open} onClose={close} title={title} description={confirm?.text} footer={footer}
      size={sel ? "auto" : "full"} width={520}>
      {confirm ? (err && <p role="alert" className="alert alert-error">{err}</p>)
        : sel ? (
          <ActionList label={`Actions for ${sel.m.display_name}`}>
            {!sel.m.is_agent && <ActionItem glyph="person" href={`/profile/${encodeURIComponent(sel.m.user_id)}`}>View profile</ActionItem>}
            <ActionItem glyph="withdraw" onClick={() => setSel({ m: sel.m, step: "remove" })}>Remove from group</ActionItem>
            <ActionItem glyph="block" danger onClick={() => setSel({ m: sel.m, step: "ban" })}>Ban from group</ActionItem>
          </ActionList>
        ) : (<>
          {members.length > 8 && (
            <div className="field">
              <label htmlFor="members-find" className="sr-only">Search members</label>
              <input id="members-find" type="search" placeholder="Search members" value={find} onChange={(e) => setFind(e.target.value)} />
            </div>
          )}
          <ul className="mlist" aria-label="All members">
            {list.map((m) => (
              <MemberRow key={m.user_id} m={m} end={canManage && m.role !== "admin" ? (
                <IconButton label={`Actions for ${m.display_name}`} icon={MoreIcon} aria-haspopup="menu" onClick={() => setSel({ m, step: "menu" })} />
              ) : undefined} />
            ))}
          </ul>
          {list.length === 0 && <EmptyState compact glyph="search" title="No member matches" />}
        </>)}
    </BottomSheet>
  );
}

export function GroupMembers({ state, groupId, canManage = false, onChange }: {
  state: ApiState<GroupMember[]>; groupId: string; canManage?: boolean; onChange?: () => void;
}) {
  const [all, setAll] = useState(false);
  const n = state.data?.length ?? 0;
  return (
    <section className="gsection" aria-labelledby="members-h">
      <SectionHeading id="members-h" glyph="group" action={n > 0 && (n > PREVIEW || canManage) ? (
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => setAll(true)} aria-haspopup="dialog"
          aria-label={`${canManage ? "Manage" : "See all"} ${n} members`}>{canManage ? "Manage" : "See all"}</button>
      ) : undefined}>Members</SectionHeading>
      {state.error ? <ErrorState compact message={state.error} onRetry={state.reload} />
        : state.loading || !state.data ? <Skeleton variant="row" count={3} />
          : state.data.length === 0 ? <EmptyState compact glyph="person" title="No members to show" />
            : (<>
              <ul className="mlist">{state.data.slice(0, PREVIEW).map((m) => <MemberRow key={m.user_id} m={m} />)}</ul>
              {n > PREVIEW && (
                <button type="button" className="gsee-all" onClick={() => setAll(true)} aria-haspopup="dialog">See all {n} members</button>
              )}
              <MembersSheet open={all} onClose={() => setAll(false)} members={state.data} groupId={groupId} canManage={canManage}
                onChange={() => { onChange?.(); state.reload(); }} />
            </>)}
    </section>
  );
}

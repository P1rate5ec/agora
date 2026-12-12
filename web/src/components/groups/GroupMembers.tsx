"use client";
// Members of a group: a stack of faces, the first few as rows, everyone in a sheet. Pictures go through Avatar with
// the member's id, which shows only what the viewer may see (MemberAvatar); AI agents get initials and a label.
import Link from "next/link";
import { useState } from "react";
import type { GroupMember } from "@/lib/api/groups";
import type { ApiState } from "@/lib/useApi";
import { AiLabel } from "@/components/ui";
import { Avatar, BottomSheet, EmptyState, ErrorState, Skeleton } from "@/components/kit";
import "@/styles/chats.css";

const PREVIEW = 6;

function MemberRow({ m }: { m: GroupMember }) {
  return (
    <li className="mrow">
      <Avatar name={m.display_name} userId={m.is_agent ? null : m.user_id} kind={m.is_agent ? "agent" : "person"} size="md" />
      <span className="mrow-name">
        {m.is_agent ? m.display_name : <Link href={`/profile/${encodeURIComponent(m.user_id)}`}>{m.display_name}</Link>}
      </span>
      {m.is_agent && <AiLabel />}
      {m.role !== "member" && <span className="tag">{m.role}</span>}
    </li>
  );
}

export function GroupMembers({ state }: { state: ApiState<GroupMember[]> }) {
  const [all, setAll] = useState(false);
  return (
    <section className="card" aria-labelledby="members-h">
      <div className="spread">
        <h2 id="members-h" style={{ margin: 0 }}>Members</h2>
        {state.data && state.data.length > 0 && (
          <span className="faces" aria-hidden="true">
            {state.data.slice(0, 4).map((m) => <Avatar key={m.user_id} name={m.display_name} userId={m.is_agent ? null : m.user_id} kind={m.is_agent ? "agent" : "person"} size="sm" />)}
            {state.data.length > 4 && <span className="faces-more">+{state.data.length - 4}</span>}
          </span>
        )}
      </div>
      {state.error ? <ErrorState compact message={state.error} onRetry={state.reload} />
        : state.loading || !state.data ? <Skeleton variant="row" count={3} />
          : state.data.length === 0 ? <EmptyState compact glyph="person" title="No members to show" />
            : (<>
              <ul className="mlist" style={{ marginTop: 8 }}>{state.data.slice(0, PREVIEW).map((m) => <MemberRow key={m.user_id} m={m} />)}</ul>
              {state.data.length > PREVIEW && (
                <button type="button" className="btn btn-sm btn-ghost" style={{ marginTop: 8 }} onClick={() => setAll(true)}>
                  See all {state.data.length} members
                </button>
              )}
              <BottomSheet open={all} onClose={() => setAll(false)} title="Members" size="full">
                <ul className="mlist">{state.data.map((m) => <MemberRow key={m.user_id} m={m} />)}</ul>
              </BottomSheet>
            </>)}
    </section>
  );
}

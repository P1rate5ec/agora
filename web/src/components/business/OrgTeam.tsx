"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { business, type Role, type Seat } from "@/lib/api/business";
import { useApi } from "@/lib/useApi";
import { ActionNote, useAction } from "./useAction";

export function inviteUrl(code: string): string {
  return `${typeof window === "undefined" ? "" : window.location.origin}/business/join#${code}`;
}

export function OrgTeam({ slug, role }: { slug: string; role: Role }) {
  const router = useRouter();
  const st = useApi(() => business.seats(slug), [slug]);
  const act = useAction();
  const [inviteRole, setInviteRole] = useState<"admin" | "member">("member");
  const [link, setLink] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const go = async (fn: () => Promise<unknown>) => { await act.run(async () => { await fn(); st.reload(); }); };
  const canRemove = (s: Seat) => s.role !== "owner" && (s.you || role === "owner" || (role === "admin" && s.role === "member"));
  return (
    <div className="stack">
      <Async state={st}>
        {(seats) => (
          <ul className="stack" style={{ listStyle: "none", padding: 0 }} aria-label="Team">
            {seats.map((s) => (
              <li key={s.seat_id} className="spread">
                <span>{s.name}{s.you && !s.link && s.name !== "You" ? " (you)" : ""} <span className="small muted">{s.role}{s.accepted || s.link ? "" : ", invited"}</span></span>
                <span className="row">
                  {role === "owner" && !s.you && s.accepted && (
                    <>
                      <button type="button" className="btn btn-sm btn-ghost" onClick={() => go(() => business.setRole(slug, s.seat_id, s.role === "admin" ? "member" : "admin"))}>
                        {s.role === "admin" ? "Make member" : "Make admin"}
                      </button>
                      <ConfirmButton label="Make owner" yesLabel="Transfer" question={`Make ${s.name} the owner? You become an admin.`}
                        onConfirm={() => go(async () => { await business.transfer(slug, s.seat_id); window.location.reload(); })} />
                    </>
                  )}
                  {canRemove(s) && (
                    <ConfirmButton label={s.you ? "Leave" : "Remove"} yesLabel={s.you ? "Leave" : "Remove"}
                      question={s.you ? "Leave this organisation?" : `Remove ${s.name}? Their access ends now.`}
                      onConfirm={async () => {
                        // Who left may not read the team any more: go away instead of loading it again.
                        if (s.you) await act.run(async () => { await business.removeSeat(slug, s.seat_id); router.push("/business"); });
                        else await go(() => business.removeSeat(slug, s.seat_id));
                      }} />
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Async>
      {role !== "member" && (
        <div className="stack">
          <div className="row" style={{ alignItems: "flex-end" }}>
            <div className="field"><label htmlFor="invite-role">Invite as</label>
              <Select id="invite-role" value={inviteRole} onChange={(v) => setInviteRole(v as "admin" | "member")}
                options={[{ value: "member", label: "Member" }, ...(role === "owner" ? [{ value: "admin", label: "Admin" }] : [])]} /></div>
            <button type="button" className="btn btn-sm btn-primary" disabled={act.busy}
              onClick={() => go(async () => { setCopied(false); setLink(inviteUrl((await business.inviteLink(slug, inviteRole)).code)); })}>Create invite link</button>
          </div>
          {link && (
            <div className="stack">
              <div className="field"><label htmlFor="invite-link">Send this to your teammate. It works once, for 14 days, and is shown only now.</label>
                <input id="invite-link" type="text" readOnly value={link} onFocus={(e) => e.target.select()} /></div>
              <div className="row">
                <button type="button" className="btn btn-sm" onClick={async () => { await navigator.clipboard?.writeText(link); setCopied(true); }}>Copy link</button>
                {copied && <span role="status" className="small">Copied.</span>}
              </div>
            </div>
          )}
          <p className="small muted">Teammates see each other&rsquo;s names. Anyone who holds the link can take the seat, so send it privately.</p>
        </div>
      )}
      <ActionNote error={act.error} note={act.note} />
    </div>
  );
}

"use client";
import { useId, useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { groups as groupsApi } from "@/lib/api/groups";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { coops, type Invitation } from "./client";
import { LIST, Part, Problem, RulesView, useAction } from "./parts";

export function Invitations({ onApplied }: { onApplied: () => void }) {
  const state = useApi(() => coops.invitations(), []);
  const [sent, setSent] = useState<string | null>(null);
  if (state.error) return <Part title="Invitations"><Problem text={state.error} /></Part>;
  if (!state.data?.length) return sent ? <p role="status" className="alert">{sent}</p> : null;
  return (
    <Part title="Invitations">
      {sent && <p role="status">{sent}</p>}
      <ul className="stack" style={LIST}>
        {state.data.map((i) => <InvitationCard key={i.id} i={i} onChange={state.reload}
          onApplied={(g) => { setSent(`${g} applied to ${i.coop.name}. The groups in it now vote on it.`); state.reload(); onApplied(); }} />)}
      </ul>
    </Part>
  );
}

function InvitationCard({ i, onChange, onApplied }: { i: Invitation; onChange: () => void; onApplied: (group: string) => void }) {
  const id = useId();
  const groups = useApi(() => groupsApi.mine(), []);
  const admin = (groups.data ?? []).filter((g) => g.my_role === "admin" && g.kind === "study");
  const [group, setGroup] = useState("");
  const [agreed, setAgreed] = useState(false);
  const { busy, error, setError, act } = useAction();
  const chosen = group || (admin.length === 1 ? admin[0]!.id : "");
  const n = i.coop.member_count;
  const known = i.coop.public_members;
  async function apply() {
    if (!chosen) return setError("Choose the group that applies.");
    if (!agreed) return setError("Read the rules and tick the box first.");
    if (await act(() => coops.apply(i.coop.id, chosen, i.coop.rulebook_version))) onApplied(admin.find((g) => g.id === chosen)?.name ?? "Your group");
    else onChange();
  }
  return (
    <li className="card stack">
      <h3 style={{ overflowWrap: "anywhere" }}>{i.coop.name}</h3>
      <p className="small muted">{i.invited_by ? `${i.invited_by} invited you. ` : ""}Answer by {formatDay(i.expires_at)}.</p>
      {i.coop.purpose && <p style={{ overflowWrap: "anywhere" }}>{i.coop.purpose}</p>}
      <p className="small">{n} {n === 1 ? "group is" : "groups are"} in it{known.length ? `${known.length < n ? ", among them" : ":"} ${known.join(", ")}` : ""}.{known.length < n ? " Private groups are not named here." : ""}</p>
      <details><summary>Read the rules</summary><RulesView rules={i.coop.rulebook} /></details>
      <p className="notice" role="note">{i.coop.statement}</p>
      {groups.data && !admin.length
        ? <p className="small muted">Only an admin of a group can apply. You run no group yet.</p>
        : (
          <>
            <div className="field"><label htmlFor={`${id}-g`}>Group that applies</label>
              <Select id={`${id}-g`} value={chosen} onChange={setGroup} options={admin.map((g) => ({ value: g.id, label: g.name }))} /></div>
            <label className="check"><input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} /> We read the rules and agree to them</label>
          </>
        )}
      <Problem text={error} />
      <div className="row">
        {admin.length > 0 && <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void apply()}>{busy ? "Sending…" : "Apply with this group"}</button>}
        <ConfirmButton className="" danger={false} label="Decline" question="Decline this invitation?" yesLabel="Decline it"
          onConfirm={async () => { if (await act(() => coops.endInvite(i.id))) onChange(); }} />
      </div>
    </li>
  );
}

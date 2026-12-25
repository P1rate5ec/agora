"use client";
// Choosing the two sides. Nobody types or pastes an id: your side is picked from the groups you run, the other side from
// the public group directory or the people you are connected with. A private group is in no list, so its admins can send
// a link (`?with=group:<id>`) that fills it in.
import { useEffect, useState } from "react";
import { groups, type Group, type GroupCard } from "@/lib/api/groups";
import { requests } from "@/lib/api/requests";
import { useApi } from "@/lib/useApi";
import { SegmentedControl, Select, toast } from "@/components/kit";

export interface Party { kind: "user" | "group"; id: string; name: string }

/** The groups this member runs, open ones only. */
export function useMyGroups() {
  return useApi(async () => (await groups.mine()).filter((g) => g.my_role === "admin" && g.status === "open"), []);
}

/** "As" select: myself (when allowed) or a group I run. */
export function MySide({ id, mine, value, onChange, allowMe }: {
  id: string; mine: Group[]; value: string; onChange: (v: string) => void; allowMe?: boolean;
}) {
  const options = [...(allowMe ? [{ value: "me", label: "Me, personally" }] : []), ...mine.map((g) => ({ value: g.id, label: g.name }))];
  return <Select id={id} value={value} onChange={onChange} options={options} placeholder="Choose your group…" />;
}

/** The side named by a link somebody sent (`?with=group:<id>`), or null. */
export function useLinkedParty(param: string | null): Party | null {
  const id = param?.startsWith("group:") ? param.slice(6) : "";
  const ok = /^[A-Za-z0-9_-]{1,64}$/.test(id);
  const [name, setName] = useState<string | null>(null);
  useEffect(() => {
    if (!ok) return;
    let live = true;
    groups.preview(id).then((g) => { if (live) setName(g.name); }, () => undefined);
    return () => { live = false; };
  }, [id, ok]);
  return ok ? { kind: "group", id, name: name ?? "The group that sent you the link" } : null;
}

export function PartyPicker({ id, value, onChange, people = false }: {
  id: string; value: Party | null; onChange: (p: Party | null) => void; people?: boolean;
}) {
  const [kind, setKind] = useState<"user" | "group">(people ? "user" : "group");
  if (value) {
    return (
      <div className="row">
        <span id={id} className="tag">{value.name}</span>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => onChange(null)}>Choose another</button>
      </div>
    );
  }
  return (
    <div className="stack">
      {people && <SegmentedControl label="Who is the other side?" value={kind} onChange={(v) => setKind(v as "user" | "group")}
        options={[{ value: "user", label: "A person" }, { value: "group", label: "A group" }]} />}
      {kind === "user" ? <PersonPick id={id} onPick={onChange} /> : <GroupPick id={id} onPick={onChange} />}
    </div>
  );
}

function PersonPick({ id, onPick }: { id: string; onPick: (p: Party) => void }) {
  const list = useApi(() => requests.connections(), []);
  if (list.error) return <p role="alert" className="alert alert-error">{list.error}</p>;
  if (!list.data) return <p className="small muted" role="status">Loading your connections…</p>;
  if (!list.data.length) return <p className="small muted">You are not connected with anybody yet. Connect first, or choose a group.</p>;
  return <Select id={id} value="" placeholder="Choose one of your connections…" options={list.data.map((c) => ({ value: c.user_id, label: c.display_name }))}
    onChange={(v) => { const c = list.data!.find((x) => x.user_id === v); if (c) onPick({ kind: "user", id: c.user_id, name: c.display_name }); }} />;
}

function GroupPick({ id, onPick }: { id: string; onPick: (p: Party) => void }) {
  const [q, setQ] = useState("");
  const [found, setFound] = useState<GroupCard[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function search() {
    setBusy(true);
    setErr(null);
    try {
      setFound((await groups.explore(q.trim(), 10)).groups.filter((g) => g.my_state !== "member"));
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not search groups.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="stack">
      <div className="row">
        <input id={id} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search groups by name" autoComplete="off" style={{ flex: "1 1 180px", minWidth: 0 }}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void search(); } }} />
        <button type="button" className="btn btn-sm" onClick={() => void search()} disabled={busy}>{busy ? "Searching…" : "Search"}</button>
      </div>
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      {found && !found.length && <p role="status" className="small muted">No public group matches. A private group is not listed: ask one of its admins to send you their link for this page.</p>}
      {!!found?.length && (
        <ul className="stack" aria-label="Groups found" style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {found.map((g) => (
            <li key={g.id} className="spread">
              <span><strong>{g.name}</strong> <span className="small muted">{g.member_count} {g.member_count === 1 ? "member" : "members"}</span></span>
              <button type="button" className="btn btn-sm" aria-label={`Choose ${g.name}`} onClick={() => onPick({ kind: "group", id: g.id, name: g.name })}>Choose</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** For admins of a private group: a link that lets somebody outside choose this group here. It gives no access. */
export function InviteLink({ path, mine }: { path: string; mine: Group[] }) {
  if (!mine.length) return null;
  async function copy(g: Group) {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}${path}?with=group:${encodeURIComponent(g.id)}`);
      toast(`Link for ${g.name} copied`);
    } catch {
      toast({ message: "Could not copy the link.", tone: "error" });
    }
  }
  return (
    <details>
      <summary className="small">Is your group private? Let another side find it</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <p className="small muted">Send them this link. It fills in your group on their form; it does not let anybody into the group.</p>
        <div className="row">{mine.map((g) => <button key={g.id} type="button" className="btn btn-sm" onClick={() => void copy(g)}>Copy link for {g.name}</button>)}</div>
      </div>
    </details>
  );
}

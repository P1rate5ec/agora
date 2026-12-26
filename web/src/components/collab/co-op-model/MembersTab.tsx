"use client";
import { useId, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { ConfirmButton } from "@/components/Confirm";
import { Select } from "@/components/kit/Select";
import { Async, StatusTag } from "@/components/ui";
import { account, requests } from "@/lib/api";
import { groups as groupsApi } from "@/lib/api/groups";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import type { TabProps } from "./CoopView";
import { RulesFields, draftOf, readDraft } from "./RulesForm";
import { coops, type MySeat } from "./client";
import { LIST, Part, Problem, useAction } from "./parts";
import { mySeat, records } from "./words";

export function MembersTab({ coop, changed, go }: TabProps) {
  const seat = mySeat(coop);
  const running = coop.status === "active";
  const asked = () => { changed(); go("votes"); };
  return (
    <div className="stack">
      <Part title="Groups in this co-op">
        <ul className="stack" style={LIST}>
          {coop.members.map((m) => (
            <li key={m.group_id} className="spread">
              <span style={{ overflowWrap: "anywhere" }}><strong>{m.group_name}</strong><br />
                <span className="small muted">{m.status === "left" ? "Left the co-op" : `${m.representative ? `${m.representative} speaks for it` : "Nobody speaks for it yet"} · ${records(m.units)} checked`}</span></span>
              {m.status === "left" ? <StatusTag status="closed" label="Left" /> : m.leaving_at && <StatusTag status="pending" label={`Leaves on ${formatDay(m.leaving_at)}`} />}
            </li>
          ))}
        </ul>
      </Part>
      <Applicants coop={coop} canAsk={running && !!seat} asked={asked} />
      {running && seat && <Invite coopId={coop.id} />}
      {running && coop.my_groups.filter((g) => g.is_admin).map((g) => <MyGroup key={g.group_id} g={g} coop={coop} changed={changed} />)}
      {running && seat && <Agreement coop={coop} asked={asked} />}
    </div>
  );
}

function Applicants({ coop, canAsk, asked }: { coop: TabProps["coop"]; canAsk: boolean; asked: () => void }) {
  const state = useApi(() => coops.applications(coop.id), [coop.id]);
  const { error, act } = useAction(state.reload);
  if (!state.data?.length) return state.error ? <Problem text={state.error} /> : null;
  return (
    <Part title="Groups that want to join">
      <Problem text={error} />
      <ul className="stack" style={LIST}>
        {state.data.map((a) => (
          <li key={a.member_id} className="spread">
            <span style={{ overflowWrap: "anywhere" }}><strong>{a.group_name}</strong>{a.representative ? `, represented by ${a.representative}` : ""}</span>
            {a.vote_open ? <button type="button" className="btn btn-sm" onClick={asked}>A vote is open</button>
              : canAsk && <button type="button" className="btn btn-sm btn-primary" aria-label={`Open a vote on ${a.group_name}`}
                onClick={() => void act(() => coops.propose(coop.id, "admit_member", { member_id: a.member_id })).then((ok) => { if (ok) asked(); })}>Open a vote</button>}
          </li>
        ))}
      </ul>
    </Part>
  );
}

/** People you may invite: your connections and the members of your groups. */
async function reachable(): Promise<{ id: string; name: string }[]> {
  const [me, links, mine] = await Promise.all([account.me(), requests.connections(), groupsApi.mine()]);
  const lists = await Promise.all(mine.slice(0, 20).map((g) => groupsApi.members(g.id).catch(() => [])));
  const all = new Map<string, string>(links.map((c) => [c.user_id, c.display_name]));
  for (const p of lists.flat()) if (!p.is_agent) all.set(p.user_id, p.display_name);
  all.delete(me.user_id);
  return [...all].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name));
}

function Invite({ coopId }: { coopId: string }) {
  const id = useId();
  const people = useApi(() => reachable(), []);
  const sent = useApi(() => coops.invites(coopId), [coopId]);
  const [who, setWho] = useState("");
  const [done, setDone] = useState<string | null>(null);
  const { busy, error, setError, act } = useAction(sent.reload);
  const waiting = new Set((sent.data ?? []).map((i) => i.user_id));
  const free = (people.data ?? []).filter((p) => !waiting.has(p.id));
  async function submit(e: FormEvent) {
    e.preventDefault();
    setDone(null);
    if (!who) return setError("Choose a person.");
    if (await act(() => coops.invite(coopId, who))) {
      setDone(`${people.data?.find((p) => p.id === who)?.name ?? "This person"} is invited.`);
      setWho("");
    }
  }
  return (
    <Part title="Invite someone">
      <p className="small muted">Invite a person who runs another group. They read the rules and apply with their group; then you all vote.</p>
      <Async state={people} empty={(d) => !d.length} emptyState={<p className="small">You can invite people you are connected with or share a group with. There is nobody yet.</p>}>
        {() => (
          <form className="stack" onSubmit={(e) => void submit(e)} aria-label="Invite someone" noValidate>
            <div className="field"><label htmlFor={`${id}-w`}>Person</label>
              <Select id={`${id}-w`} value={who} onChange={setWho} options={free.map((p) => ({ value: p.id, label: p.name }))} /></div>
            <Problem text={error} />
            <p role="status" className="small">{done}</p>
            <div><button type="submit" className="btn btn-primary" disabled={busy}>Invite</button></div>
          </form>
        )}
      </Async>
      {!!sent.data?.length && (
        <>
          <h3>Waiting for an answer</h3>
          <ul className="stack" style={LIST}>{sent.data.map((i) => (
            <li key={i.id} className="spread"><span>{i.name} <span className="small muted">until {formatDay(i.expires_at)}</span></span>
              <ConfirmButton label="Take back" question={`Take back the invitation to ${i.name}?`} yesLabel="Take it back" onConfirm={async () => { await act(() => coops.endInvite(i.id)); }} /></li>
          ))}</ul>
        </>
      )}
    </Part>
  );
}

/** What an admin decides for the own group: who speaks for it, and leaving. */
function MyGroup({ g, coop, changed }: { g: MySeat; coop: TabProps["coop"]; changed: () => void }) {
  const id = useId();
  const people = useApi(() => groupsApi.members(g.group_id), [g.group_id]);
  const [who, setWho] = useState("");
  const { busy, error, setError, act } = useAction();
  const router = useRouter();
  async function run(fn: () => Promise<unknown>) {
    const ok = await act(fn);
    changed();
    return ok;
  }
  async function leave() {
    let gone = false;
    const ok = await act(async () => { gone = (await coops.leave(coop.id, g.group_id)).left !== null; });
    // Once the last group of this member is out, the co-op can no longer be opened.
    if (ok && gone && coop.my_groups.length === 1) router.push("/co-op-model");
    else changed();
  }
  const me = coop.members.find((m) => m.group_id === g.group_id);
  const alone = coop.members.filter((m) => m.status === "active").length === 1;
  const days = coop.rulebook.exit.notice_days;
  const consequence = alone ? "Yours is the last group, so this closes the co-op for good."
    : `Your data is out of new rounds at once. ${days ? `Your seat and vote end in ${days} ${days === 1 ? "day" : "days"}.` : "Your seat and vote end now."}`;
  return (
    <Part title={`Your group: ${g.group_name}`}>
      <p className="small">{me?.representative ? `${me.representative} speaks and votes for it.` : "Nobody speaks or votes for it yet."}</p>
      <form className="stack" aria-label={`Representative of ${g.group_name}`} noValidate onSubmit={(e) => {
        e.preventDefault();
        if (!who) return setError("Choose a person.");
        void run(() => coops.setRepresentative(coop.id, g.group_id, who)).then((ok) => { if (ok) setWho(""); });
      }}>
        <div className="field"><label htmlFor={`${id}-r`}>Who speaks for this group</label>
          <Select id={`${id}-r`} value={who} onChange={setWho} options={(people.data ?? []).filter((p) => !p.is_agent).map((p) => ({ value: p.user_id, label: p.display_name }))} />
          <span className="hint">Someone from your group who is 18 or older. Votes that are already open keep the person they started with.</span></div>
        {people.error && <Problem text={people.error} />}
        <div><button type="submit" className="btn btn-sm" disabled={busy}>Change</button></div>
      </form>
      <Problem text={error} />
      <h3>Leaving</h3>
      {me?.leaving_at ? (
        <>
          <p>Your group gave notice and leaves on {formatDay(me.leaving_at)}. Its data is already out of new rounds.</p>
          <div><ConfirmButton danger={false} label="Stay after all" question="Take the notice back? Data that was withdrawn has to be added again." yesLabel="Stay" onConfirm={async () => { await run(() => coops.stay(coop.id, g.group_id)); }} /></div>
        </>
      ) : (
        <>
          <p className="small muted">{consequence} {coop.rulebook.exit.retain_released_shares ? "It keeps its share of released models." : "Its share of released models goes to the others."} A model that was already trained keeps what it learned.</p>
          <div><ConfirmButton label="Leave the co-op" question={`Leave with ${g.group_name}? ${consequence}`} yesLabel="Leave" onConfirm={leave} /></div>
        </>
      )}
    </Part>
  );
}

function Agreement({ coop, asked }: { coop: TabProps["coop"]; asked: () => void }) {
  const [draft, setDraft] = useState(() => draftOf(coop.rulebook));
  const [open, setOpen] = useState(false);
  const { busy, error, setError, act } = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    const rules = readDraft(draft);
    if (typeof rules === "string") return setError(rules);
    if (await act(() => coops.propose(coop.id, "change_rulebook", { rulebook: rules }))) asked();
  }
  return (
    <Part title="Change the agreement">
      <p className="small muted">Both of these need a yes from every group.</p>
      {!open ? (
        <div className="row">
          <button type="button" className="btn btn-sm" onClick={() => { setDraft(draftOf(coop.rulebook)); setOpen(true); }}>Change the rules</button>
          <ConfirmButton label="Close the co-op" question="Open a vote to close this co-op for good?" yesLabel="Open the vote"
            onConfirm={async () => { if (await act(() => coops.propose(coop.id, "dissolve"))) asked(); }} />
        </div>
      ) : (
        <form className="stack" onSubmit={(e) => void submit(e)} aria-label="Change the rules" noValidate>
          <RulesFields value={draft} onChange={setDraft} />
          <div className="row"><button type="submit" className="btn btn-primary" disabled={busy}>Put it to a vote</button>
            <button type="button" className="btn btn-ghost" onClick={() => setOpen(false)}>Close</button></div>
        </form>
      )}
      <Problem text={error} />
    </Part>
  );
}

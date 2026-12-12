"use client";
import { Select } from "@/components/kit/Select";
import { formatDay } from "@/lib/format";
import { useState } from "react";
import Link from "next/link";
import { ConfirmButton } from "@/components/Confirm";
import { Glyph } from "@/components/Glyph";
import { When } from "@/lib/format/When";
import { ActionItem, ActionList, Avatar, BottomSheet, EmptyState, ErrorState } from "@/components/kit";
import { RowList, SettingsRow } from "@/components/settings/Rows";
import { useApi } from "@/lib/useApi";
import { http } from "@/lib/api/http";
import {
  ALLOW_OPTIONS, DURATIONS, safety, type ContactAllow, type ContactOutside, type ContactPrefs, type MuteDuration, type Person,
} from "@/lib/api/safety";

/** Settings > Safety: who can reach you, people you blocked, muted or restricted, muted words, account status. Tools
 * that protect you without removing anyone's speech. */
export function SafetySection() {
  return (
    <>
      <section id="safety" className="card stack" aria-labelledby="safety-h">
        <h2 id="safety-h" className="gh"><Glyph k="protect" />Who can reach you</h2>
        <ContactPrefsForm />
        <FilteredRequests />
      </section>
      <section className="card stack" aria-labelledby="safety-people-h">
        <h2 id="safety-people-h" className="gh"><Glyph k="block" />People</h2>
        <p className="small muted">These change only what you see and who can reach you. Nobody is told when you mute
          or restrict them, and nothing they post is taken down for anyone else.</p>
        <PeopleList title="Blocked people" empty="You haven't blocked anyone." load={safety.blocks} remove={safety.unblock}
          action="Unblock" question={(n) => `Unblock ${n}? They will be able to see you and contact you again.`} />
        <PeopleList title="Muted people" empty="You haven't muted anyone." load={safety.mutes} remove={safety.unmute}
          action="Unmute" note="Their posts and messages are hidden from you." />
        <PeopleList title="Restricted people" empty="You haven't restricted anyone." load={safety.restricts} remove={safety.unrestrict}
          action="Remove" note="Their connect requests go quietly to your filtered requests. They can still see your public posts." />
      </section>
      <MutedWords />
      <RowList label="Account status">
        <SettingsRow href="/account-status" glyph="judge" title="Account status"
          summary="Moderator decisions about your account, and what happened to your reports" />
      </RowList>
    </>
  );
}

function PeopleList({ title, empty, load, remove, action, note, question }: {
  title: string; empty: string; load: () => Promise<Person[]>; remove: (id: string) => Promise<unknown>;
  action: string; note?: string; question?: (name: string) => string;
}) {
  const list = useApi(load);
  const [msg, setMsg] = useState<string | null>(null);
  const hid = `safety-${title.toLowerCase().replace(/\s+/g, "-")}`;
  async function drop(p: Person) {
    await remove(p.user_id);
    list.setData((list.data ?? []).filter((x) => x.user_id !== p.user_id));
    setMsg(`${action} done for ${p.display_name}.`);
  }
  return (
    <div className="st-block" aria-labelledby={hid}>
      <div className="st-sub-block">
        <h3 id={hid} className="st-sub">{title}</h3>
        {note && <p className="small muted">{note}</p>}
      </div>
      {list.error && <p role="alert" className="alert alert-error">{list.error}</p>}
      {list.data && list.data.length === 0 && <p className="small muted" style={{ margin: 0 }}>{empty}</p>}
      {list.data && list.data.length > 0 && (
        <ul className="st-people">
          {list.data.map((p) => (
            <li key={p.user_id}>
              <Avatar name={p.display_name} userId={p.user_id} size="sm" />
              <span className="st-person">{p.display_name}</span>
              {question
                ? <ConfirmButton label={action} question={question(p.display_name)} yesLabel={action} danger={false} onConfirm={() => drop(p)} />
                : <button type="button" className="btn btn-sm" onClick={() => void drop(p)} aria-label={`${action} ${p.display_name}`}>{action}</button>}
            </li>
          ))}
        </ul>
      )}
      <p role="status" className="small muted st-status">{msg}</p>
    </div>
  );
}

function expiry(iso: string | null): string {
  if (!iso) return "until you remove it";
  return `until ${formatDay(iso)}`;
}

/** M71: "Until Dec 18" / "Until you remove it" under the word, sentence case, no brackets. */
function expiryLabel(iso: string | null): string {
  const e = expiry(iso);
  return e.charAt(0).toUpperCase() + e.slice(1);
}

function MutedWords() {
  const words = useApi(() => safety.mutedWords());
  const [phrase, setPhrase] = useState("");
  const [duration, setDuration] = useState<MuteDuration>("forever");
  const [msg, setMsg] = useState<string | null>(null);
  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!phrase.trim()) return;
    try {
      const w = await safety.addMutedWord(phrase, duration);
      words.setData([...(words.data ?? []).filter((x) => x.phrase !== w.phrase), w]);
      setPhrase("");
      setMsg(`Posts with "${w.phrase}" are hidden from you ${expiry(w.expires_at)}.`);
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Could not add that word.");
    }
  }
  async function remove(id: string, p: string) {
    await safety.removeMutedWord(id);
    words.setData((words.data ?? []).filter((w) => w.id !== id));
    setMsg(`"${p}" is no longer muted.`);
  }
  return (
    <section className="card stack" aria-labelledby="safety-words-h">
      <h2 id="safety-words-h" className="gh"><Glyph k="quiet" />Muted words</h2>
      <p className="small muted">Posts in your feed that contain these words or phrases are hidden from you.</p>
      {words.data && words.data.length > 0 && (
        <ul className="st-people">
          {words.data.map((w) => (
            <li key={w.id}>
              <span className="st-person"><span>{w.phrase}</span><span className="small muted">{expiryLabel(w.expires_at)}</span></span>
              <button type="button" className="btn btn-sm" onClick={() => void remove(w.id, w.phrase)}>Remove<span className="sr-only"> muted word {w.phrase}</span></button>
            </li>
          ))}
        </ul>
      )}
      <form className="st-inline" onSubmit={add} aria-label="Add a muted word">
        <div className="field">
          <label htmlFor="mw-phrase">Word or phrase</label>
          <input id="mw-phrase" value={phrase} maxLength={100} onChange={(e) => setPhrase(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="mw-duration">For how long</label>
          <Select id="mw-duration" value={duration} onChange={(v) => setDuration(v as MuteDuration)} options={DURATIONS.map((d) => ({ value: String(d.value), label: d.label }))} />
        </div>
        <button type="submit" className="btn btn-primary" disabled={!phrase.trim()}>Mute word</button>
      </form>
      <p role="status" className="small muted st-status">{msg}</p>
    </section>
  );
}

function ContactPrefsForm() {
  const prefs = useApi(() => safety.contactPrefs());
  const [msg, setMsg] = useState<string | null>(null);
  async function save(next: Partial<ContactPrefs>) {
    const cur = prefs.data;
    if (!cur) return;
    const out = await safety.setContactPrefs((next.allow ?? cur.allow) as ContactAllow, (next.outside ?? cur.outside) as ContactOutside);
    prefs.setData(out);
    setMsg("Saved.");
  }
  const p = prefs.data;
  return (
    <div className="st-block" aria-busy={!p}>
      <div className="st-sub-block"><h3 id="contact-allow-h" className="st-sub">Who can send me connect requests</h3></div>
      {prefs.error && <p role="alert" className="alert alert-error">{prefs.error}</p>}
      <ActionList radio label="Who can send me connect requests">
        {ALLOW_OPTIONS.map((o) => (
          <ActionItem key={o.value} checked={p?.allow === o.value} disabled={!p} onClick={() => void save({ allow: o.value })}>{o.label}</ActionItem>
        ))}
      </ActionList>
      {p?.limited && (
        <p className="small muted">Some members can only send you a request when you share a group with them, whatever you choose here.</p>
      )}
      <div className="field">
        <label htmlFor="contact-outside">Requests from anyone else</label>
        <Select id="contact-outside" value={p?.outside ?? "filter"} disabled={!p} onChange={(v) => void save({ outside: v as ContactOutside })} options={[{ value: "filter", label: "Put them in my filtered requests" }, { value: "refuse", label: <>Don&apos;t let them send one</> }]} />
      </div>
      <p role="status" className="small muted st-status">{msg}</p>
    </div>
  );
}

function FilteredRequests() {
  const [open, setOpen] = useState(false);
  const list = useApi(() => safety.filteredRequests());
  const [msg, setMsg] = useState<string | null>(null);
  const count = list.data?.length ?? 0;
  async function act(id: string, action: "accept" | "decline") {
    try {
      await http.post(`/requests/${encodeURIComponent(id)}/${action}`);
      list.setData((list.data ?? []).filter((r) => r.id !== id));
      setMsg(action === "accept" ? "Accepted. Your intro chat is open." : "Declined.");
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "That didn't work. Try again.");
    }
  }
  return (
    <>
      <div className="st-inrows">
        <SettingsRow glyph="seek" title="Filtered requests" summary="From people outside your choice above, or people you restricted"
          value={list.data ? String(count) : undefined} label={`Filtered requests${list.data ? ` (${count})` : ""}`}
          expanded={open} onClick={() => setOpen(true)} />
      </div>
      <BottomSheet open={open} onClose={() => setOpen(false)} title="Filtered requests" width={520}
        description="Requests from people outside your choice above, or people you restricted. No one was notified.">
        <div id="filtered-requests" className="stack">
          {list.error && <ErrorState compact message={list.error} onRetry={list.reload} />}
          {list.data && count === 0 && <EmptyState compact glyph="seek" title="No filtered requests" text="Requests that skip your inbox appear here." />}
          {count > 0 && (
            <ul className="st-people">
              {(list.data ?? []).map((r) => (
                <li key={r.id} className="st-freq">
                  <span className="st-person">
                    {r.note && <span>{r.note}</span>}
                    <span className="small muted"><When at={r.created_at} /></span>
                  </span>
                  <span className="st-freq-actions">
                    <Link className="btn btn-sm btn-ghost" href={`/profile/${encodeURIComponent(r.from_user_id)}`}>View profile</Link>
                    <button type="button" className="btn btn-sm" onClick={() => void act(r.id, "decline")}>Decline</button>
                    <button type="button" className="btn btn-sm btn-primary" onClick={() => void act(r.id, "accept")}>Accept</button>
                  </span>
                </li>
              ))}
            </ul>
          )}
          <p role="status" className="small muted st-status">{msg}</p>
        </div>
      </BottomSheet>
    </>
  );
}

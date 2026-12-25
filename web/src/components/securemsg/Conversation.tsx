"use client";
import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import type { Loaded, SecureDevice } from "@/lib/securemsg/client";
import { SecureError } from "@/lib/securemsg/base";
import { formatClock, formatDay } from "@/lib/format";
import { EmptyState } from "@/components/ui";
import { Glyph } from "@/components/Glyph";
import { IconButton, MoreIcon, Skeleton } from "@/components/kit";
import { Select } from "@/components/kit/Select";
import { ConversationDetails } from "./ConversationDetails";
import { JoiningReview, KeyReview } from "./KeyReview";
import { TrustTag } from "./VerifyContact";
import { PaneHead, Problem, list, useAction, useDevice } from "./bits";

export const EXPIRY_CHOICES: [number, string][] = [[0, "Keep"], [3600, "1 hour"], [86400, "1 day"], [7 * 86400, "7 days"], [30 * 86400, "30 days"]];
const PAGE = 40;

export function expiryText(at: number | null, now = Date.now()): string | null {
  if (!at) return null;
  const s = Math.max(0, Math.round((at - now) / 1000));
  if (s < 3600) return `Disappears in ${Math.max(1, Math.round(s / 60))} min`;
  if (s < 86400) return `Disappears in ${Math.round(s / 3600)} h`;
  return `Disappears in ${Math.round(s / 86400)} d`;
}
export function conversationTitle(device: SecureDevice, thread: string): string {
  const c = device.conversation(thread);
  if (!c) return "";
  if (c.kind === "direct") return c.members[0] === device.userId ? "Notes to yourself" : device.name(c.members[0]!);
  return c.title ?? (c.members.length ? list(c.members.map((u) => device.name(u))) : "New group");
}

export function Conversation({ device, thread, ttlChoices = EXPIRY_CHOICES, onBack, onNote }: {
  device: SecureDevice; thread: string; ttlChoices?: [number, string][]; onBack: () => void; onNote: (text: string) => void;
}) {
  const version = useDevice(device);
  const c = device.conversation(thread);
  const [msgs, setMsgs] = useState<{ items: Loaded[]; more: boolean } | null>(null);
  const [limit, setLimit] = useState(PAGE);
  const [details, setDetails] = useState(false);
  const [loadError, setLoadError] = useState<unknown>(null);
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const members = c?.members.join() ?? "";

  useEffect(() => {
    let alive = true;
    device.messages(thread, limit).then((m) => { if (alive) { setMsgs(m); setLoadError(null); } }).catch((e: unknown) => { if (alive) setLoadError(e); });
    return () => { alive = false; };
  }, [device, thread, limit, version]);
  // Look at everyone's keys when the conversation opens, so a change shows before anything is written.
  const [checkError, setCheckError] = useState<unknown>(null);
  useEffect(() => {
    const users = members.split(",").filter((u) => u && u !== device.userId);
    if (users.length) device.check(users, thread).then(() => setCheckError(null)).catch(setCheckError);
  }, [device, thread, members]);
  useEffect(() => { void device.markRead(thread).catch(() => undefined); }, [device, thread, version]);
  const last = msgs?.items.at(-1)?.key;
  useLayoutEffect(() => {
    if (!last) return;
    if (box.current && box.current.scrollHeight > box.current.clientHeight) box.current.scrollTop = box.current.scrollHeight;
    else end.current?.scrollIntoView?.({ block: "nearest" });
  }, [last]);

  if (!c) return <EmptyState k="key" text="This conversation is no longer on this device." />;
  const title = conversationTitle(device, thread);
  const people = c.members.filter((u) => u !== device.userId).map((u) => device.contact(u));
  const changed = people.filter((p) => p.status === "changed");
  const blocked = changed.length > 0 || !!c.joining?.length || !!c.left;
  const verified = people.length > 0 && people.every((p) => p.status === "verified");
  return (
    <section aria-label={`Conversation with ${title}`}>
      <PaneHead title={title} onBack={onBack}
        sub={c.kind === "group" ? <><span>{c.members.length + 1} people</span>{verified && <span className="sm-ok"><Glyph k="trust" size="sm" /> All verified</span>}</> : people[0] && <TrustTag c={people[0]} />}
        actions={<IconButton label="Conversation details" icon={MoreIcon} onClick={() => setDetails(true)} />} />
      {/* In the conversation itself, never folded away: this is what stops a message from going to the wrong key. */}
      {changed.map((p) => <KeyReview key={p.user_id} device={device} c={p} onDone={onNote} />)}
      {!!c.joining?.length && !c.left && <JoiningReview device={device} thread={thread} users={c.joining} />}
      {c.left && <p className="notice">You are not in this group any more. The messages you have stay on this device.</p>}
      {!!checkError && !blocked && <p className="small muted" role="status">Could not look up keys just now. They are checked again before anything is sent.</p>}
      <Problem error={loadError} />
      <div className="sm-scroll" ref={box}>
        {!msgs ? <Skeleton variant="line" count={3} label="Loading messages" /> : msgs.items.length === 0
          ? <EmptyState k="key" compact text={c.left ? "No messages." : `No messages yet. What you write here is encrypted in this browser, for ${c.kind === "group" ? "the people in this group" : title}.`} />
          : (
            <>
              {msgs.more && <p style={{ textAlign: "center", paddingTop: 8 }}><button type="button" className="btn btn-sm btn-ghost" onClick={() => setLimit((n) => n + PAGE)}>Show earlier messages</button></p>}
              <Messages device={device} items={msgs.items} group={c.kind === "group"} />
            </>
          )}
        <div ref={end} />
      </div>
      {!c.left && <Composer key={thread} device={device} thread={thread} ttl={c.ttl} choices={ttlChoices} blocked={blocked} />}
      <ConversationDetails device={device} thread={thread} open={details} onClose={() => setDetails(false)} onNote={onNote} onGone={() => { setDetails(false); onBack(); }} ttlChoices={ttlChoices} />
    </section>
  );
}

function Messages({ device, items, group }: { device: SecureDevice; items: Loaded[]; group: boolean }) {
  const days = items.map((m) => formatDay(m.received));
  return (
    <ol className="sm-msgs" aria-label="Messages">
      {items.map((m, i) => (
        <Fragment key={m.key}>
          {days[i] !== days[i - 1] && <li className="sm-day">{days[i]}</li>}
          <Message device={device} m={m} group={group} />
        </Fragment>
      ))}
    </ol>
  );
}

const LONG = 3000;
const LINES = 40;
/** Always plain text. A very long one is folded, so nobody can bury a conversation under a single message. */
function Body({ text }: { text: string }) {
  const [all, setAll] = useState(false);
  const cut = text.split("\n", LINES + 1).slice(0, LINES).join("\n").slice(0, LONG);
  const long = cut.length < text.length;
  return (
    <>
      <p className="sm-msg-body" dir="auto">{long && !all ? `${cut.replace(/[\uD800-\uDBFF]$/, "").trimEnd()} …` : text}</p>
      {long && <button type="button" className="btn btn-sm btn-ghost" aria-expanded={all} onClick={() => setAll((v) => !v)}>{all ? "Show less" : "Show the whole message"}</button>}
    </>
  );
}

function Message({ device, m, group }: { device: SecureDevice; m: Loaded; group: boolean }) {
  const { busy, error, run } = useAction();
  const missing = error instanceof SecureError && error.code === "no_devices" && error.info.users?.length;
  const failed = m.status === "failed" || m.status === "sending";
  return (
    <li className={`sm-msg${m.outgoing ? " is-mine" : ""}${m.status === "failed" ? " is-failed" : ""}`}>
      {(group || m.outgoing) && <p className="sm-msg-who">{m.outgoing ? "You" : device.name(m.from_user)}</p>}
      <Body text={m.body} />
      <p className="sm-msg-meta">
        <span>{formatClock(m.received)}</span>
        {m.expires_at && <span>{expiryText(m.expires_at)}</span>}
        {!m.outgoing && m.received - m.sent > 3600_000 && <span>Written {formatDay(m.sent)} {formatClock(m.sent)}</span>}
        {m.status === "sending" && !busy && <span>Not confirmed</span>}
        {m.outgoing && !!m.missed?.length && <span className="sm-warn">Not delivered to {list(m.missed.map((u) => device.name(u)))}</span>}
        {m.outgoing && m.status === "sent" && <span>Sent</span>}
      </p>
      {failed && (
        <div className="stack">
          {m.error && <p className="small" role="alert">Not sent. {m.error}</p>}
          <Problem error={error} />
          <div className="row">
            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void run(() => device.retry(m, { skipMissing: !!missing }))}>{busy ? "Sending…" : missing ? "Send to the others" : "Try again"}</button>
            <button type="button" className="btn btn-sm btn-ghost" disabled={busy} onClick={() => void run(() => device.forgetMessage(m))}>Delete</button>
          </div>
        </div>
      )}
    </li>
  );
}

function Composer({ device, thread, ttl, choices, blocked }: { device: SecureDevice; thread: string; ttl: number; choices: [number, string][]; blocked: boolean }) {
  const [text, setText] = useState(() => device.conversation(thread)?.draft ?? "");
  // Unsent text is kept, sealed: a moment after typing stops, and when this closes or the page locks.
  const latest = useRef(text);
  useEffect(() => { latest.current = text; const t = setTimeout(() => void device.saveDraft(thread, text).catch(() => undefined), 1500); return () => clearTimeout(t); }, [device, thread, text]);
  useEffect(() => () => void device.saveDraft(thread, latest.current).catch(() => undefined), [device, thread]);
  const { busy, error, run, setError } = useAction();
  const some = device.conversation(thread)?.kind === "group" && error instanceof SecureError && error.code === "no_devices" && (error.info.users?.length ?? 0) > 0
    && error.info.users!.length < device.conversation(thread)!.members.length;
  const send = useCallback((skipMissing: boolean) => run(async () => { await device.send(thread, text, { skipMissing }); latest.current = ""; setText(""); }), [device, thread, text, run]);
  return (
    <form className="sm-compose" aria-label="Write a secure message" onSubmit={(e: FormEvent) => { e.preventDefault(); void send(false); }}>
      <label htmlFor="sm-body" className="sr-only">Message</label>
      <textarea id="sm-body" rows={2} value={text} disabled={blocked} dir="auto" placeholder={blocked ? "Decide about the change above first" : "Message"}
        onChange={(e) => { setText(e.target.value); if (error) setError(null); }}
        onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); if (!busy && !blocked) void send(false); } }} />
      <Problem error={error} />
      {some && <div><button type="button" className="btn btn-sm" disabled={busy} onClick={() => void send(true)}>Send to the others</button></div>}
      <div className="sm-compose-row">
        <div className="sm-compose-ttl"><label htmlFor="sm-exp">Disappear after</label>
          <Select id="sm-exp" look="chip" value={String(ttl)} onChange={(v) => void run(() => device.setOption(thread, { ttl: Number(v) }))} options={choices.map(([v, l]) => ({ value: String(v), label: l }))} /></div>
        <button className="btn btn-primary" disabled={busy || blocked || !text.trim()}>{busy ? "Encrypting…" : "Send encrypted"}</button>
      </div>
    </form>
  );
}

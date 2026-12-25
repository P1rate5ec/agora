"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import type { SecureConfig, SecureGroup } from "@/lib/api/securemsg";
import type { SecureDevice } from "@/lib/securemsg/client";
import type { Conversation as Conv } from "@/lib/securemsg/types";
import { formatDay } from "@/lib/format";
import { EmptyState, timeAgo } from "@/components/ui";
import { Glyph } from "@/components/Glyph";
import { ConfirmButton } from "@/components/Confirm";
import { Avatar } from "@/components/kit";
import { Conversation, EXPIRY_CHOICES, conversationTitle, expiryText } from "./Conversation";
import { DevicesPanel, needsYou } from "./DevicesPanel";
import { HeldPanel } from "./HeldPanel";
import { NewConversation } from "./NewConversation";
import { SettingsPanel } from "./SettingsPanel";
import { Problem, list, useAction, useDevice } from "./bits";

export { EXPIRY_CHOICES, expiryText };
export const SYNC_MS = 30_000;
const WAITING_PAUSE_MS = 10 * 60_000;
type Pane = { at: "none" | "new" | "devices" | "settings" | "held" } | { at: "thread"; thread: string };

/** Everything on an unlocked, approved device: the list on one side, one open thing on the other (one of them on a phone). */
export function SecureInbox({ device, config, note: firstNote = null, onLock, onRemoved }: {
  device: SecureDevice; config: SecureConfig; note?: string | null; onLock: () => void; onRemoved: () => void;
}) {
  const version = useDevice(device);
  const [pane, setPane] = useState<Pane>({ at: "none" });
  const [notes, setNotes] = useState<string[]>(firstNote ? [firstNote] : []);
  const [invites, setInvites] = useState<SecureGroup[]>([]);
  const [held, setHeld] = useState(0);
  const [newDevices, setNewDevices] = useState(0);
  const { busy, error, run } = useAction();
  const removed = device.state.device_state === "removed";
  const say = useCallback((t: string) => setNotes((n) => [...n.filter((x) => x !== t), t].slice(-4)), []);

  const pauseUntil = useRef(0);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const check = useCallback(async () => {
    const r = await device.sync();
    if (!alive.current) return;
    const bad = Object.entries(r.rejected);
    if (bad.length) say(`Deleted unread because they failed the security checks: ${list(bad.map(([u, n]) => `${n} message${n === 1 ? "" : "s"} said to be from ${device.name(u)}`))}. If it keeps happening, ask them another way.`);
    if (r.waiting) pauseUntil.current = Date.now() + WAITING_PAUSE_MS; // each look downloads them all again
    if (r.waiting) say(`${r.waiting} more message${r.waiting === 1 ? " is" : "s are"} waiting on Agora because too many are kept aside already. Decide about those first.`);
    const [groups, mine] = [await device.groups(), await device.myDevices()];
    if (!alive.current) return;
    setInvites(groups.filter((g) => g.my_state === "invited"));
    setNewDevices(mine.filter(needsYou).length);
  }, [device, say]);
  const [quiet, setQuiet] = useState(false); // the background check failed: say so without an alarm
  useEffect(() => {
    if (removed) return;
    const tick = () => { if (Date.now() < pauseUntil.current) return; check().then(() => setQuiet(false), () => { if (alive.current) setQuiet(true); }); };
    const first = setTimeout(tick, 0);
    const t = setInterval(tick, SYNC_MS);
    return () => { clearTimeout(first); clearInterval(t); };
  }, [check, removed]);
  useEffect(() => {
    let on = true;
    device.heldItems().then((h) => { if (on) setHeld(h.length); }).catch(() => undefined);
    return () => { on = false; };
  }, [device, version]);

  const home = useCallback(() => setPane({ at: "none" }), []);
  const openThread = (thread: string) => setPane({ at: "thread", thread });
  const openUser = (user: string) => void run(async () => openThread((await device.openDirect({ user_id: user, display_name: device.name(user) })).thread));
  const convs = device.conversations();
  const open = pane.at === "thread" ? pane.thread : null;
  const choices = EXPIRY_CHOICES.filter(([s]) => !s || (s >= config.min_expiry_seconds && s <= config.retention_days * 86400));
  return (
    <div>
      {removed && (
        <div className="alert alert-error stack" role="alert">
          <span>This device was removed from your account. You can read what is here, but not send or receive. Save a backup before you remove it if you want to keep the messages.</span>
          <span className="row"><ConfirmButton label="Remove from this browser" yesLabel="Remove" question="Delete the keys and messages in this browser?" onConfirm={onRemoved} /></span>
        </div>
      )}
      <div role="status" aria-live="polite">
        {notes.map((n) => <p key={n} className="notice spread"><span>{n}</span><button type="button" className="btn btn-sm btn-ghost" onClick={() => setNotes((x) => x.filter((y) => y !== n))}>OK</button></p>)}
      </div>
      <Problem error={error} />
      <div className="sm-layout" data-pane={pane.at === "none" ? "list" : "open"}>
        <div className="sm-side">
          <div className="sm-bar">
            <button type="button" className="btn btn-primary btn-sm" disabled={removed} onClick={() => setPane({ at: "new" })}>New conversation</button>
            <button type="button" className="btn btn-sm" disabled={busy || removed} onClick={() => void run(check)}>{busy ? "Checking…" : "Check for messages"}</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={onLock}>Lock</button>
          </div>
          {quiet && !error && <p className="small muted">Could not check for new messages just now. Trying again by itself.</p>}
          {device.ownAlarm && (
            <button type="button" className="sm-row sm-flag" onClick={() => setPane({ at: "devices" })}><Glyph k="danger" className="sm-warn" />
              <span className="sm-row-main"><span className="sm-row-name">Your list of devices was changed</span><span className="sm-row-text">It no longer matches. Look first</span></span></button>
          )}
          {newDevices > 0 && (
            <button type="button" className="sm-row sm-flag" onClick={() => setPane({ at: "devices" })}><Glyph k="danger" className="sm-warn" />
              <span className="sm-row-main"><span className="sm-row-name">{newDevices === 1 ? "A new device" : `${newDevices} new devices`} on your account</span><span className="sm-row-text">Check that it is yours</span></span></button>
          )}
          {held > 0 && (
            <button type="button" className="sm-row sm-flag" onClick={() => setPane({ at: "held" })}><Glyph k="caution" className="sm-warn" />
              <span className="sm-row-main"><span className="sm-row-name">{held} message{held === 1 ? "" : "s"} kept aside</span><span className="sm-row-text">Still locked: needs your decision</span></span></button>
          )}
          {invites.map((g) => <Invite key={g.conv} device={device} g={g} onJoined={(t) => { setInvites((x) => x.filter((y) => y.conv !== g.conv)); openThread(t); }} onGone={() => setInvites((x) => x.filter((y) => y.conv !== g.conv))} />)}
          {convs.length === 0 ? <EmptyState k="key" compact text="No secure conversations on this device yet." /> : (
            <ul className="sm-list" aria-label="Conversations">
              {convs.map((c) => <li key={c.thread}><Row device={device} c={c} open={open === c.thread} onOpen={() => openThread(c.thread)} /></li>)}
            </ul>
          )}
          <div className="sm-bar">
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPane({ at: "devices" })}>My devices</button>
            <button type="button" className="btn btn-sm btn-ghost" onClick={() => setPane({ at: "settings" })}>Backup and settings</button>
          </div>
          <p className="small muted">{device.state.backup_at ? `Last backup ${formatDay(device.state.backup_at)}.` : "No backup yet: if this browser's data is cleared, your messages are gone."}</p>
        </div>
        <div className="sm-pane">
          {pane.at === "none" && <EmptyState k="key" text="Choose a conversation, or start a new one." />}
          {pane.at === "new" && <NewConversation device={device} maxGroup={config.max_group_members} onBack={home} onOpen={openThread} />}
          {pane.at === "devices" && <DevicesPanel device={device} onBack={home} onNote={say} onRemovedThis={onRemoved} />}
          {pane.at === "settings" && <SettingsPanel device={device} onBack={home} onNote={say} />}
          {pane.at === "held" && <HeldPanel device={device} onBack={home} onOpen={openUser} onNote={say} />}
          {pane.at === "thread" && <Conversation key={pane.thread} device={device} thread={pane.thread} ttlChoices={choices} onBack={home} onNote={say} />}
        </div>
      </div>
    </div>
  );
}

function Row({ device, c, open, onOpen }: { device: SecureDevice; c: Conv; open: boolean; onOpen: () => void }) {
  const title = conversationTitle(device, c.thread);
  const alert = !c.left && (!!c.joining?.length || c.members.some((u) => u !== device.userId && device.contact(u).status === "changed"));
  const unread = c.muted ? 0 : c.unread;
  return (
    <button type="button" className={`sm-row${unread ? " is-unread" : ""}`} aria-current={open} onClick={onOpen}>
      <Avatar name={title} size="md" />
      <span className="sm-row-main">
        <span className="sm-row-name">{title}</span>
        <span className="sm-row-text">{alert ? <span className="sm-warn">Keys or people changed: look first</span> : c.preview ? `${c.preview.from === device.userId ? "You: " : c.kind === "group" ? `${device.name(c.preview.from)}: ` : ""}${c.preview.text}` : c.left ? "You left" : "No messages"}</span>
      </span>
      <span className="sm-row-end">
        <span>{timeAgo(new Date(c.updated).toISOString())}</span>
        {unread > 0 && <span className="tag">{unread} new</span>}
        {alert && <Glyph k="caution" size="sm" className="sm-warn" />}
      </span>
    </button>
  );
}

function Invite({ device, g, onJoined, onGone }: { device: SecureDevice; g: SecureGroup; onJoined: (thread: string) => void; onGone: () => void }) {
  const { busy, error, run } = useAction();
  const others = g.members.filter((m) => m.user_id !== device.userId).map((m) => m.display_name);
  return (
    <section className="sm-device is-new" aria-label="Group invitation">
      <strong><Glyph k="group" size="sm" /> {g.invited_by ? `${g.invited_by.display_name} invites you to a group` : "Group invitation"}</strong>
      <p className="small">With {list(others)}. They will all read what you write there.</p>
      <Problem error={error} />
      <div className="row">
        <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => void run(async () => onJoined((await device.joinGroup(g)).thread))}>Join</button>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void run(async () => { await device.declineGroup(g.conv); onGone(); })}>Decline</button>
      </div>
    </section>
  );
}

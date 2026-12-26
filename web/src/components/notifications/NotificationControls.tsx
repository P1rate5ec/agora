"use client";
// Notification extras for Settings: pause all, quiet hours, e-mail in use, browser notifications, test.
// API: lib/api/notifyprefs.ts (services/agora/modules/notifications/router.py).
import { Select } from "@/components/kit/Select";
import { TimeField } from "@/components/kit/TimeField";
import { SwitchRow } from "@/components/kit/Controls";
import { formatHm } from "@/lib/format";
import { useEffect, useState } from "react";
import { disableBrowserPush, enableBrowserPush, notifyPrefs, remaining, type NotificationControls, type PauseChoice } from "@/lib/api/notifyprefs";
import { getSession } from "@/lib/auth/session";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { Glyph } from "@/components/Glyph";

const PAUSES: { v: PauseChoice; label: string }[] = [
  { v: "1h", label: "1 hour" }, { v: "8h", label: "8 hours" }, { v: "24h", label: "24 hours" }, { v: "forever", label: "Until I turn them back on" },
];

function Status({ msg }: { msg: string | null }) {
  return <p role="status" className="small muted" style={{ margin: 0 }}>{msg}</p>;
}

function errText(e: unknown): string {
  return e instanceof Error ? e.message : "Something went wrong. Please try again.";
}

function browserZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

function zones(current: string): string[] {
  const intl = Intl as unknown as { supportedValuesOf?: (k: string) => string[] };
  const all = intl.supportedValuesOf ? intl.supportedValuesOf("timeZone") : [];
  return Array.from(new Set([current, browserZone(), "UTC", ...all]));
}

export function NotificationExtrasSection() {
  const state = useApi(() => notifyPrefs.controls());
  return (
    <section id="notification-extras" className="card stack" aria-labelledby="notif-extras-h">
      <h2 id="notif-extras-h" className="gh"><Glyph k="quiet" />Pause, quiet hours and delivery</h2>
      <Async state={state}>{(c) => <Controls initial={c} onChange={state.setData} />}</Async>
    </section>
  );
}

function Controls({ initial, onChange }: { initial: NotificationControls; onChange: (c: NotificationControls) => void }) {
  const c = initial;
  const merge = (p: Partial<NotificationControls>) => onChange({ ...c, ...p });
  return (
    <>
      <p className="small muted st-lead">Security notices about your account always reach you, even when notifications are paused or quiet.</p>
      <PauseBlock c={c} merge={merge} />
      <QuietBlock c={c} merge={merge} />
      <EmailBlock c={c} merge={merge} />
      <BrowserBlock c={c} merge={merge} />
    </>
  );
}

type BlockProps = { c: NotificationControls; merge: (p: Partial<NotificationControls>) => void };

function PauseBlock({ c, merge }: BlockProps) {
  const [choice, setChoice] = useState<PauseChoice>("1h");
  const [msg, setMsg] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(t);
  }, []);
  const left = remaining(c.paused_until, now);
  const paused = c.paused_indefinitely || !!left;
  return (
    <div className="st-block" role="group" aria-labelledby="pause-h">
      <h3 id="pause-h" className="st-sub">Pause all notifications</h3>
      {paused ? (
        <>
          <p className="small">{c.paused_indefinitely ? "Notifications are paused until you turn them back on." : `Notifications are paused for ${left} more.`}
            {" "}New items still collect in your notifications list.</p>
          <div className="row">
            <button type="button" className="btn btn-sm btn-primary" onClick={async () => {
              try { merge(await notifyPrefs.resume()); setMsg("Notifications are back on."); } catch (e) { setMsg(errText(e)); }
            }}>Turn notifications back on</button>
          </div>
        </>
      ) : (
        <div className="st-inline">
          <div className="field">
            <label htmlFor="pause-for">Pause for</label>
            <Select id="pause-for" value={choice} onChange={(v) => setChoice(v as PauseChoice)} options={PAUSES.map((p) => ({ value: String(p.v), label: p.label }))} />
          </div>
          <button type="button" className="btn" onClick={async () => {
            try { merge(await notifyPrefs.pause(choice)); setNow(Date.now()); setMsg("Notifications paused."); } catch (e) { setMsg(errText(e)); }
          }}>Pause</button>
        </div>
      )}
      <Status msg={msg} />
    </div>
  );
}

function QuietBlock({ c, merge }: BlockProps) {
  const [on, setOn] = useState(!!(c.quiet_start && c.quiet_end));
  const [start, setStart] = useState(c.quiet_start ?? "22:00");
  const [end, setEnd] = useState(c.quiet_end ?? "07:00");
  const [tz, setTz] = useState(c.timezone || browserZone());
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <form className="st-block" aria-labelledby="quiet-h" onSubmit={async (e) => {
      e.preventDefault();
      try {
        merge(await notifyPrefs.setQuietHours(on ? start : null, on ? end : null, tz));
        setMsg(on ? `Quiet from ${formatHm(start)} to ${formatHm(end)} (${tz}).` : "Quiet hours are off.");
      } catch (err) { setMsg(errText(err)); }
    }}>
      <div className="st-sub-block">
        <h3 id="quiet-h" className="st-sub">Quiet hours</h3>
        <p className="small muted">During quiet hours pushes wait until the quiet time ends.</p>
      </div>
      {/* The switch applies at once when it turns quiet hours off (nothing else to fill in); turning it on opens the
          times, which the button saves. The button is only offered while quiet hours are on (design review). */}
      <SwitchRow label="Use quiet hours" checked={on} onChange={async (e) => {
        const v = e.target.checked;
        setOn(v);
        if (v || !(c.quiet_start && c.quiet_end)) return;
        try { merge(await notifyPrefs.setQuietHours(null, null, tz)); setMsg("Quiet hours are off."); }
        catch (err) { setOn(true); setMsg(errText(err)); }
      }} />
      <div className="st-fields">
        <div className="field"><label htmlFor="quiet-start">From</label>
          <TimeField id="quiet-start" value={start} disabled={!on} onChange={setStart} required={on} /></div>
        <div className="field"><label htmlFor="quiet-end">Until</label>
          <TimeField id="quiet-end" value={end} disabled={!on} onChange={setEnd} required={on} /></div>
        <div className="field"><label htmlFor="quiet-tz">Time zone</label>
          <Select id="quiet-tz" value={tz} onChange={(v) => setTz(v)} options={zones(tz).map((z) => ({ value: String(z), label: z }))} /></div>
      </div>
      <div className="row"><button type="submit" className="btn btn-sm btn-primary" disabled={!on}>Save quiet hours</button></div>
      <Status msg={msg} />
    </form>
  );
}

function EmailBlock({ c, merge }: BlockProps) {
  const [msg, setMsg] = useState<string | null>(null);
  const e = c.email;
  const toggle = async (patch: { email_opt_out?: boolean; email_include_body?: boolean; digest_every?: "daily" | "weekly" }, done: string) => {
    try {
      const p = await notifyPrefs.setEmail(patch);
      const optedOut = !!p.email_opt_out;
      merge({ ...p, email: { ...e, opted_out: optedOut, digest_on: e.digest_kinds.length > 0 && !optedOut } });
      setMsg(done);
    } catch (err) { setMsg(errText(err)); }
  };
  return (
    <div className="st-block" role="group" aria-labelledby="email-h">
      <h3 id="email-h" className="st-sub">E-mail</h3>
      {e.address ? <p className="small">We send e-mail to <strong>{e.address}</strong>.</p>
        : <p className="small">Your account has no e-mail address, so Agora cannot e-mail you.</p>}
      {e.problem && (
        <div className="alert alert-error small" role="alert">
          <p>{e.problem === "bounce" ? "Mail to this address came back, so Agora stopped writing to it. Check the address under Account, or try again if the mailbox works."
            : "A mail from Agora was reported as spam, so only security notices are sent to this address."}</p>
          <button type="button" className="btn btn-sm" onClick={async () => {
            try { await notifyPrefs.retryMail(); merge({ email: { ...e, problem: null } }); setMsg("Agora writes to this address again."); } catch (err) { setMsg(errText(err)); }
          }}>Write to this address again</button>
        </div>
      )}
      <p className="small muted">
        {e.opted_out ? "You stopped all e-mail from Agora, except security notices about your account."
          : e.digest_on ? `The digest is on for ${e.digest_kinds.length} kind${e.digest_kinds.length === 1 ? "" : "s"} of notification. Choose them in the list above.`
            : "The digest is off. Turn on \u201cE-mail digest\u201d for any kind in the list above to get one."}
      </p>
      {!e.opted_out && e.notice_kinds && (
        <p className="small muted">{e.notice_kinds.length
          ? `E-mail at once is on for ${e.notice_kinds.length} kind${e.notice_kinds.length === 1 ? "" : "s"} of notification.`
          : "E-mail at once is off. You can turn it on for requests, invitations and interviews in the list above."}</p>
      )}
      <div className="row">
        {e.opted_out
          ? <button type="button" className="btn btn-sm" onClick={() => toggle({ email_opt_out: false }, "Agora can e-mail you again.")}>Turn e-mail back on</button>
          : <button type="button" className="btn btn-sm" onClick={() => toggle({ email_opt_out: true }, "You will get no more e-mail, except security notices.")}>Stop all e-mail</button>}
      </div>
      {e.digest_on && (
        <div className="field">
          <label htmlFor="digest-every">Send the digest</label>
          <Select id="digest-every" value={c.digest_every ?? "daily"} options={[{ value: "daily", label: "Every day" }, { value: "weekly", label: "Every week" }]}
            onChange={(v) => toggle({ digest_every: v as "daily" | "weekly" }, v === "weekly" ? "One digest a week." : "One digest a day.")} />
        </div>
      )}
      <SwitchRow label="Include message text in e-mail digests" hint="Off: titles only." checked={!!c.email_include_body}
        onChange={(ev) => toggle({ email_include_body: ev.target.checked }, ev.target.checked ? "Digests will include message text." : "Digests will show titles only.")} />
      <Status msg={msg} />
    </div>
  );
}

function BrowserBlock({ c, merge }: BlockProps) {
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<string>) => {
    setBusy(true);
    try { setMsg(await fn()); } catch (e) { setMsg(errText(e)); } finally { setBusy(false); }
  };
  return (
    <div className="st-block" role="group" aria-labelledby="browser-h">
      <h3 id="browser-h" className="st-sub">Browser and devices</h3>
      <p className="small muted">{c.webpush.subscriptions ? `Browser notifications are on in ${c.webpush.subscriptions} browser${c.webpush.subscriptions === 1 ? "" : "s"}.`
        : "Browser notifications are off. Your browser asks for permission only after you click the button."}</p>
      <div className="row">
        <button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => run(async () => {
          const r = await enableBrowserPush(getSession()?.userId);
          if (r.ok) merge({ webpush: { ...c.webpush, subscriptions: c.webpush.subscriptions + 1 } });
          return r.message;
        })}>Turn on browser notifications</button>
        {c.webpush.subscriptions > 0 && (
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => run(async () => {
            await disableBrowserPush();
            merge({ webpush: { ...c.webpush, subscriptions: Math.max(0, c.webpush.subscriptions - 1) } });
            return "Browser notifications are off for this browser.";
          })}>Turn off in this browser</button>
        )}
        <button type="button" className="btn btn-sm" disabled={busy} onClick={() => run(async () => {
          const r = await notifyPrefs.test();
          return r.devices ? "Test sent. It should appear in a moment." : "Test added to your notifications list. No browser or phone is set up for push yet.";
        })}>Send a test notification</button>
      </div>
      <Status msg={msg} />
    </div>
  );
}

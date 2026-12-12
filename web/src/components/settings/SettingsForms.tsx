"use client";
import { useState, type ReactNode } from "react";
import { agents, notifications, profile } from "@/lib/api";
import type { AiSettings } from "@/lib/api/agents";
import type { ChannelFlags, NotificationPrefs } from "@/lib/api/notifications";
import type { Profile, ProfileField } from "@/lib/api/profile";
import { useApi } from "@/lib/useApi";
import { useT, type MessageKey } from "@/lib/i18n";
import { Async } from "../ui";
import { toast } from "../kit";
import { Glyph } from "../Glyph";
import { VisibilitySelect } from "../VisibilitySelect";

const VIS_FIELDS: ProfileField[] = [
  "bio", "fields", "methods", "topics", "career_stage", "goals", "open_questions", "availability", "languages", "links",
];

function Saved({ msg, error }: { msg: string | null; error?: string | null }) {
  return (
    <>
      {error && <p role="alert" className="alert alert-error small">{error}</p>}
      <p role="status" className="small muted st-saved">{msg}</p>
    </>
  );
}

/** Saves a settings card: the confirmation (also as a toast), or what went wrong, never silence. */
function useSave(): { msg: string | null; error: string | null; busy: boolean; save: (fn: () => Promise<unknown>, done: string) => Promise<void> } {
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function save(fn: () => Promise<unknown>, done: string) {
    setMsg(null);
    setError(null);
    setBusy(true);
    try {
      await fn();
      setMsg(done);
      toast({ message: done, tone: "success" });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not save. Try again.");
    } finally {
      setBusy(false);
    }
  }
  return { msg, error, busy, save };
}

/** A labelled on/off switch: a real checkbox (role="switch") with its label and an optional helper line. */
export function Switch({ checked, onChange, children, hint, id }: {
  checked: boolean; onChange: (v: boolean) => void; children: ReactNode; hint?: ReactNode; id: string;
}) {
  return (
    <label className="sw" htmlFor={id}>
      <span className="sw-text"><span id={`${id}-label`}>{children}</span>{hint && <span className="small muted" id={`${id}-hint`}>{hint}</span>}</span>
      <input id={id} type="checkbox" role="switch" checked={checked} aria-labelledby={`${id}-label`} aria-describedby={hint ? `${id}-hint` : undefined}
        onChange={(e) => onChange(e.target.checked)} />
      <span className="sw-track" aria-hidden="true"><span className="sw-thumb" /></span>
    </label>
  );
}

export function PrivacySection({ initial }: { initial: Profile }) {
  const t = useT();
  const [vis, setVis] = useState(initial.visibility);
  const { msg, error, busy, save } = useSave();
  return (
    <form id="privacy" className="card stack" aria-labelledby="privacy-h" onSubmit={(e) => { e.preventDefault(); void save(() => profile.update({ visibility: vis }), t("settings.privacy.saved")); }}>
      <h2 id="privacy-h" className="gh"><Glyph k="private" />{t("settings.privacy.title")}</h2>
      <p className="small muted">{t("settings.privacy.intro")}</p>
      <div className="st-vis">
        {VIS_FIELDS.map((f) => (
          <VisibilitySelect key={f} id={`set-vis-${f}`} label={t(`field.${f}` as MessageKey)} value={vis[f] ?? "public"} onChange={(v) => setVis({ ...vis, [f]: v })} />
        ))}
      </div>
      <div className="st-actions"><button className="btn btn-primary" type="submit" disabled={busy}>{t("settings.privacy.save")}</button></div>
      <Saved msg={msg} error={error} />
    </form>
  );
}

/** Loads the AI settings only when the agents module is on (its routes answer 404 while it is off). */
export function AiSettingsCard() {
  const ai = useApi(() => agents.settings());
  return <Async state={ai} skeleton="field" skeletonCount={3}>{(s) => <AiSection initial={s} />}</Async>;
}

function AiSection({ initial }: { initial: AiSettings }) {
  const t = useT();
  const [s, setS] = useState(initial);
  const { msg, error, busy, save } = useSave();
  return (
    <form id="ai" className="card stack" aria-labelledby="ai-h" onSubmit={(e) => { e.preventDefault(); void save(() => agents.update(s), t("settings.ai.saved")); }}>
      <h2 id="ai-h" className="gh"><Glyph k="know" />{t("settings.ai.title")}</h2>
      <p className="small muted">{t("settings.ai.intro")}</p>
      <div className="st-switches">
        <Switch id="ai-optin" checked={s.ai_opt_in} onChange={(v) => setS({ ...s, ai_opt_in: v })}>{t("settings.ai.optIn")}</Switch>
        <Switch id="ai-prescreen" checked={s.allow_prescreen} onChange={(v) => setS({ ...s, allow_prescreen: v })}>{t("settings.ai.prescreen")}</Switch>
        <Switch id="ai-rooms" checked={s.allow_rooms} onChange={(v) => setS({ ...s, allow_rooms: v })}>{t("settings.ai.rooms")}</Switch>
      </div>
      <div className="st-actions"><button className="btn btn-primary" type="submit" disabled={busy}>{t("settings.ai.save")}</button></div>
      <Saved msg={msg} error={error} />
    </form>
  );
}

/** Kinds most members get (notifications are sent with these kinds; others appear once saved). Labels: settings.notif.kind.<kind>. */
const COMMON_KINDS = [
  "connect_request", "request_accepted", "chat.message", "feed.mention", "feed.follow", "group_invite",
  "group_join_request", "escrow_funded", "escrow_delivered",
];
/** Kinds that belong to a feature module: listed only while that module is on for the member. */
const KIND_MODULE: Record<string, string> = { escrow_funded: "escrow", escrow_delivered: "escrow" };
const CHANNELS = ["in_app", "push", "email_digest"] as const;

export function NotifSection({ initial, enabled }: { initial: NotificationPrefs; enabled: (module: string) => boolean }) {
  const t = useT();
  const [kinds, setKinds] = useState(initial.kinds);
  const [includeBody, setIncludeBody] = useState(initial.push_include_body);
  const { msg, error, busy, save } = useSave();
  const flag = (k: string, ch: keyof ChannelFlags) => kinds[k]?.[ch] ?? initial.defaults[ch];
  const setFlag = (k: string, ch: keyof ChannelFlags, v: boolean) => setKinds({ ...kinds, [k]: { ...kinds[k], [ch]: v } });
  return (
    <form id="notifications" className="card stack" aria-labelledby="notif-h" onSubmit={(e) => {
      e.preventDefault();
      void save(() => notifications.setPrefs({ kinds, push_include_body: includeBody }), t("settings.notif.saved"));
    }}>
      <h2 id="notif-h" className="gh"><Glyph k="bell" />{t("settings.notif.title")}</h2>
      <Switch id="notif-body" checked={includeBody} onChange={setIncludeBody}>{t("settings.notif.body")}</Switch>
      <p className="small muted">{t("settings.notif.defaults")}</p>
      <div className="st-kinds">
        {[...COMMON_KINDS, ...Object.keys(kinds).filter((k) => !COMMON_KINDS.includes(k))]
          .filter((k) => !KIND_MODULE[k] || enabled(KIND_MODULE[k])).map((k) => (
          <fieldset key={k} className="st-kind">
            <legend>{COMMON_KINDS.includes(k) ? t(`settings.notif.kind.${k}` as MessageKey) : k}</legend>
            <div className="st-chans">
              {CHANNELS.map((ch) => (
                <label key={ch} className="st-chan">
                  <input type="checkbox" checked={flag(k, ch)} onChange={(e) => setFlag(k, ch, e.target.checked)} />
                  <span>{t(`settings.notif.ch.${ch}`)}</span>
                </label>
              ))}
            </div>
          </fieldset>
        ))}
      </div>
      <div className="st-actions"><button className="btn btn-primary" type="submit" disabled={busy}>{t("settings.notif.save")}</button></div>
      <Saved msg={msg} error={error} />
    </form>
  );
}

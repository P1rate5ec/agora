"use client";
import { useState, type ReactNode } from "react";
import { SwitchRow } from "@/components/kit/Controls";
import { agents, notifications, profile } from "@/lib/api";
import type { AiSettings } from "@/lib/api/agents";
import type { ChannelFlags, NotificationPrefs } from "@/lib/api/notifications";
import type { Profile, ProfileField } from "@/lib/api/profile";
import { useApi } from "@/lib/useApi";
import { currentLang, isMessageKey, useT, type MessageKey } from "@/lib/i18n";
import { Async } from "../ui";
import { BottomSheet, toast } from "../kit";
import { SettingsRow } from "./Rows";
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
  return <SwitchRow id={id} label={children} hint={hint} checked={checked} onChange={(e) => onChange(e.target.checked)} />;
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
          <VisibilitySelect key={f} id={`set-vis-${f}`} label={t(`field.${f}` as MessageKey)} value={vis[f] ?? "matches"} onChange={(v) => setVis({ ...vis, [f]: v })} />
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
  "group_join_request", "group_join_approved", "group_interview", "group_interview_decision", "escrow_funded", "escrow_delivered",
];
/** Kinds that belong to a feature module: listed only while that module is on for the member. */
const KIND_MODULE: Record<string, string> = { escrow_funded: "escrow", escrow_delivered: "escrow" };
/** Features with one row for all their notifications: the server applies a choice saved for "agents" to every "agents.*". */
export const FEATURE_KINDS = ["agents", "byoagent", "bots", "signedskills", "ftlabs", "humanhand", "overmyshoulder", "outsideear", "securemsg", "anomaly", "handover"];
for (const m of FEATURE_KINDS) KIND_MODULE[m] = m;
/** Never named outside the app (services notifications/pushprivacy.py PRIVATE_MODULES). */
const PRIVATE_KINDS = ["outsideear", "securemsg", "anomaly", "handover"];
const CHANNELS = ["in_app", "push", "email", "email_digest"] as const;

const NEW_FIT = "matching.new_fit";

/** `newFit`: the server offers the notice about new people who fit (its kind is not listed otherwise). */
export function NotifSection({ initial, enabled, newFit = false }: {
  initial: NotificationPrefs; enabled: (module: string) => boolean; newFit?: boolean;
}) {
  const t = useT();
  const [kinds, setKinds] = useState(initial.kinds);
  const [includeBody, setIncludeBody] = useState(initial.push_include_body);
  const [open, setOpen] = useState<string | null>(null);
  const flag = (k: string, ch: keyof ChannelFlags) => kinds[k]?.[ch] ?? initial.defaults[ch] ?? false;
  // "E-mail at once" exists only for the few kinds the API names; the others have the digest.
  const channels = (k: string) => CHANNELS.filter((ch) => ch !== "email" || !!initial.email_kinds?.includes(k));
  // M70: every change applies at once (optimistic); a refused save puts the old choice back and says so.
  async function apply(nextKinds: NotificationPrefs["kinds"], nextBody: boolean) {
    const before = { kinds, includeBody };
    setKinds(nextKinds);
    setIncludeBody(nextBody);
    try {
      await notifications.setPrefs({ kinds: nextKinds, push_include_body: nextBody,
        // The e-mail speaks the language the member uses here, unless they already chose one.
        ...(initial.language === null ? { language: currentLang() } : {}) });
    } catch {
      setKinds(before.kinds);
      setIncludeBody(before.includeBody);
      toast({ message: t("settings.notif.saveFailed"), tone: "error" });
    }
  }
  const setFlag = (k: string, ch: keyof ChannelFlags, v: boolean) => void apply({ ...kinds, [k]: { ...kinds[k], [ch]: v } }, includeBody);
  const label = (k: string) => t(`settings.notif.kind.${k}` as MessageKey);
  const summary = (k: string) => {
    const on = channels(k).filter((ch) => flag(k, ch)).map((ch) => t(`settings.notif.short.${ch}`));
    return on.length ? on.join(" · ") : t("settings.notif.off");
  };
  const common = [...COMMON_KINDS, ...(newFit ? [NEW_FIT] : []), ...FEATURE_KINDS];
  const list = [...common, ...Object.keys(kinds).filter((k) => !common.includes(k) && k !== NEW_FIT)]
    // B2: only kinds with a member-facing label are listed (saved prefs for others are kept, never dropped).
    .filter((k) => isMessageKey(`settings.notif.kind.${k}`))
    .filter((k) => !KIND_MODULE[k] || enabled(KIND_MODULE[k]));
  return (
    <section id="notifications" className="card stack" aria-labelledby="notif-h">
      <h2 id="notif-h" className="gh"><Glyph k="bell" />{t("settings.notif.kinds")}</h2>
      <p className="small muted">{t("settings.notif.defaults")}</p>
      <div className="st-inrows" role="list" aria-label={t("settings.notif.kinds")}>
        {list.map((k) => (
          <div role="listitem" key={k}>
            <SettingsRow title={label(k)} summary={summary(k)} expanded={open === k} onClick={() => setOpen(k)} />
          </div>
        ))}
      </div>
      <div className="st-block">
        <Switch id="notif-body" checked={includeBody} onChange={(v) => void apply(kinds, v)} hint={t("settings.notif.previews.hint")}>
          {t("settings.notif.previews")}
        </Switch>
      </div>
      <BottomSheet open={open !== null} onClose={() => setOpen(null)} title={open ? label(open) : ""} width={440}>
        {open && (
          <div className="st-switches">
            {PRIVATE_KINDS.includes(open) && <p className="small muted flush">{t("settings.notif.private")}</p>}
            {channels(open).map((ch) => (
              <SwitchRow key={ch} id={`notif-${open}-${ch}`} label={t(`settings.notif.ch.${ch}.full`)} checked={flag(open, ch)}
                hint={ch !== "email" ? undefined : t(initial.email_opt_out ? "settings.notif.ch.email.optedOut" : "settings.notif.ch.email.hint")}
                onChange={(e) => setFlag(open, ch, e.target.checked)} />
            ))}
          </div>
        )}
      </BottomSheet>
    </section>
  );
}

"use client";
import { useState } from "react";
import { account, agents, notifications, profile } from "@/lib/api";
import type { AiSettings } from "@/lib/api/agents";
import type { ChannelFlags, NotificationPrefs } from "@/lib/api/notifications";
import type { Profile, ProfileField } from "@/lib/api/profile";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth/AuthProvider";
import { Async, PageHeader } from "@/components/ui";
import { VisibilitySelect } from "@/components/VisibilitySelect";
import { FeedLinkCard } from "@/components/FeedLink";
import { CodePrefsSection } from "@/components/CodePrefs";
import { Glyph } from "@/components/Glyph";
import { ReputationSettingsSection } from "@/components/Reputation";

const VIS_FIELDS: { key: ProfileField; label: string }[] = [
  { key: "bio", label: "Bio" }, { key: "fields", label: "Fields" }, { key: "methods", label: "Methods" },
  { key: "topics", label: "Topics" }, { key: "career_stage", label: "Career stage" }, { key: "goals", label: "Goals" },
  { key: "open_questions", label: "Open questions" }, { key: "availability", label: "Availability" },
  { key: "languages", label: "Languages" }, { key: "links", label: "Links" },
];

export default function SettingsPage() {
  const [result] = useState(() => {
    if (typeof window === "undefined") return null;
    const q = new URLSearchParams(window.location.search);
    const feed = q.get("feed");
    return feed ? { feed, reason: q.get("reason") ?? undefined } : null;
  });
  const p = useApi(() => profile.me());
  const ai = useApi(() => agents.settings());
  const prefs = useApi(() => notifications.prefs());
  return (
    <>
      <PageHeader title="Settings" />
      <div className="stack">
        <FeedLinkCard result={result} />
        <Async state={p}>{(prof) => <PrivacySection initial={prof} />}</Async>
        <Async state={ai}>{(s) => <AiSection initial={s} />}</Async>
        <Async state={prefs}>{(s) => <NotifSection initial={s} />}</Async>
        <ReputationSettingsSection />
        <CodePrefsSection />
        <DataSection />
      </div>
    </>
  );
}

function Saved({ msg }: { msg: string | null }) {
  return <p role="status" className="small muted" style={{ margin: 0 }}>{msg}</p>;
}

function PrivacySection({ initial }: { initial: Profile }) {
  const [vis, setVis] = useState(initial.visibility);
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <form className="card stack" aria-labelledby="privacy-h" onSubmit={async (e) => { e.preventDefault(); await profile.update({ visibility: vis }); setMsg("Privacy saved."); }}>
      <h2 id="privacy-h" className="gh"><Glyph k="key" />Privacy and visibility</h2>
      <p className="small muted">Choose who sees each field: public, followers, matches only, or just you.</p>
      {VIS_FIELDS.map((f) => (
        <VisibilitySelect key={f.key} id={`set-vis-${f.key}`} label={f.label} value={vis[f.key] ?? "public"} onChange={(v) => setVis({ ...vis, [f.key]: v })} />
      ))}
      <div className="row"><button className="btn btn-primary btn-sm" type="submit">Save privacy</button></div>
      <Saved msg={msg} />
    </form>
  );
}

function AiSection({ initial }: { initial: AiSettings }) {
  const [s, setS] = useState(initial);
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <form className="card stack" aria-labelledby="ai-h" onSubmit={async (e) => { e.preventDefault(); await agents.update(s); setMsg("AI settings saved."); }}>
      <h2 id="ai-h" className="gh"><Glyph k="know" />AI</h2>
      <p className="small muted">AI is off by default for private content. We never train AI on your content, and we use providers with zero data retention.</p>
      <label className="check"><input type="checkbox" checked={s.ai_opt_in} onChange={(e) => setS({ ...s, ai_opt_in: e.target.checked })} />
        <span>Allow AI features to read my private content (summaries, assistants)</span></label>
      <label className="check"><input type="checkbox" checked={s.allow_prescreen} onChange={(e) => setS({ ...s, allow_prescreen: e.target.checked })} />
        <span>Let AI agents pre-screen possible matches for me (results need my approval)</span></label>
      <label className="check"><input type="checkbox" checked={s.allow_rooms} onChange={(e) => setS({ ...s, allow_rooms: e.target.checked })} />
        <span>Allow AI study rooms to use my shared fields</span></label>
      <div className="row"><button className="btn btn-primary btn-sm" type="submit">Save AI settings</button></div>
      <Saved msg={msg} />
    </form>
  );
}

/** Kinds most members get (notifications are sent with these kinds; others appear once saved). */
const COMMON_KINDS: Record<string, string> = {
  connect_request: "Connect requests", request_accepted: "Accepted connections", "chat.message": "Chat messages and mentions",
  "feed.mention": "Feed mentions", "feed.follow": "New followers", group_invite: "Group invitations",
  group_join_request: "Requests to join your groups", escrow_funded: "Deals: funded", escrow_delivered: "Deals: delivered",
};

function NotifSection({ initial }: { initial: NotificationPrefs }) {
  const [kinds, setKinds] = useState(initial.kinds);
  const [includeBody, setIncludeBody] = useState(initial.push_include_body);
  const [msg, setMsg] = useState<string | null>(null);
  const flag = (k: string, ch: keyof ChannelFlags) => kinds[k]?.[ch] ?? initial.defaults[ch];
  const setFlag = (k: string, ch: keyof ChannelFlags, v: boolean) => setKinds({ ...kinds, [k]: { ...kinds[k], [ch]: v } });
  return (
    <form className="card stack" aria-labelledby="notif-h" onSubmit={async (e) => {
      e.preventDefault();
      await notifications.setPrefs({ kinds, push_include_body: includeBody });
      setMsg("Notification settings saved.");
    }}>
      <h2 id="notif-h" className="gh"><Glyph k="report" />Notifications</h2>
      <label className="check"><input type="checkbox" checked={includeBody} onChange={(e) => setIncludeBody(e.target.checked)} />
        <span>Show message text in push notifications</span></label>
      <p className="small muted">Defaults: in-app and push on, email digest off. Change them per kind below.</p>
      {[...Object.keys(COMMON_KINDS), ...Object.keys(kinds).filter((k) => !(k in COMMON_KINDS))].map((k) => (
        <fieldset key={k} className="row">
          <legend>{COMMON_KINDS[k] ?? k}</legend>
          {(["in_app", "push", "email_digest"] as const).map((ch) => (
            <label key={ch} className="check"><input type="checkbox" checked={flag(k, ch)} onChange={(e) => setFlag(k, ch, e.target.checked)} />
              <span>{ch.replace("_", " ")}</span></label>
          ))}
        </fieldset>
      ))}
      <div className="row"><button className="btn btn-primary btn-sm" type="submit">Save notifications</button></div>
      <Saved msg={msg} />
    </form>
  );
}

function DataSection() {
  const { signOut } = useAuth();
  const [confirm, setConfirm] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  async function exportData() {
    const data = await account.exportData();
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "agora-export.json";
    a.click();
    URL.revokeObjectURL(url);
    setMsg("Export downloaded.");
  }
  async function del(e: React.FormEvent) {
    e.preventDefault();
    if (confirm !== "DELETE") return;
    await account.deleteAccount();
    signOut();
  }
  return (
    <section className="card stack" aria-labelledby="data-h">
      <h2 id="data-h" className="gh"><Glyph k="resources" />Your data</h2>
      <div className="row"><button className="btn btn-sm" type="button" onClick={exportData}>Download my data</button></div>
      <Saved msg={msg} />
      <form className="stack" onSubmit={del}>
        <div className="field">
          <label htmlFor="del-confirm">Delete account: type DELETE to confirm</label>
          <span className="hint">Deletes your Agora profile and linked chat and feed accounts. This cannot be undone.</span>
          <input id="del-confirm" type="text" value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="off" />
        </div>
        <div className="row"><button className="btn btn-danger btn-sm" type="submit" disabled={confirm !== "DELETE"}>Delete my account</button></div>
      </form>
    </section>
  );
}

"use client";
import { Select } from "@/components/kit/Select";
import { isReauthRequired } from "@/lib/vault/keyChange";
import { REAUTH_ASK, ReauthAsk } from "./privacy/ReauthAsk";
import Link from "next/link";
import { useState } from "react";
import { reputation, RANK_VISIBILITY, type RankVisibility } from "@/lib/api/reputation";
import { useApi } from "@/lib/useApi";
import { useT } from "@/lib/i18n";
import { formatNumber } from "@/lib/format";
import { Glyph } from "./Glyph";
import { CosmicBadge } from "./rank/CosmicBadge";
import { forgetMember } from "@/lib/members";

/** Rank card for a profile, like the karma line on a Reddit profile: the cosmic ladder badge, rank name, post and comment
 * Radiants and visible awards. Renders nothing when the member hides their rank, is under review, or has none (agents). */
export function RankBadge({ userId, own }: { userId: string; own?: boolean }) {
  const t = useT();
  const r = useApi(() => reputation.user(userId).catch(() => null), [userId]);
  const mine = useApi(() => (own ? reputation.settings().catch(() => null) : Promise.resolve(null)), [own]);
  const d = r.data;
  const level = RANK_VISIBILITY.find((l) => l.value === mine.data?.rank_visibility);
  if (!d?.visible || !d.rank) return null;
  const shown = (d.awards ?? []).filter((a) => a.visible && !a.revoked);
  return (
    <section className="card" aria-label="Rank" style={{ marginTop: 16 }}>
      <div className="spread">
        <div className="row" style={{ alignItems: "center", flexWrap: "nowrap" }}>
          <CosmicBadge step={d.rank.step} size={56} label="" />
          <div className="stack" style={{ gap: 2, minWidth: 0, overflowWrap: "anywhere" }}>
            <strong title={`Step ${d.rank.step} of ${d.rank.steps}`}>{d.rank.name}</strong>
            {d.radiants && (
              <span className="small muted">
                {[
                  t(d.radiants.total === 1 ? "rep.sum.total.one" : "rep.sum.total", { n: formatNumber(d.radiants.total) }),
                  t("rep.sum.posts", { n: formatNumber(d.radiants.post) }),
                  t("rep.sum.comments", { n: formatNumber(d.radiants.comment) }),
                  ...(d.rank.parsecs > 0 ? [t(d.rank.parsecs === 1 ? "rep.sum.parsecs.one" : "rep.sum.parsecs", { n: formatNumber(d.rank.parsecs) })] : []),
                ].join(" · ")}
              </span>
            )}
            {shown.length > 0 && <span className="row">{shown.map((a) => <span key={a.id} className="tag">{a.name}</span>)}</span>}
          </div>
        </div>
        {own && (
          <span className="small">
            {level && <span className="muted">Shown to: {level.label.toLowerCase()} · </span>}
            <Link href="/reputation">Your reputation</Link>
          </span>
        )}
      </div>
    </section>
  );
}

/** Settings: who sees your rank badge and Radiants (default: all members, like Reddit; the founder 2026-12-10). */
export function ReputationSettingsSection({ me }: { me?: string }) {
  const s = useApi(() => reputation.settings());
  const [msg, setMsg] = useState<string | null>(null);
  const value = s.data?.rank_visibility ?? "public";
  async function change(v: RankVisibility) {
    const next = await reputation.setVisibility(v);
    s.setData(next);
    if (me) forgetMember(me);
    setMsg("Rank visibility saved.");
  }
  return (
    <section className="card stack" aria-labelledby="rep-h">
      <h2 id="rep-h" className="gh"><Glyph k="honor" />Reputation</h2>
      <p className="small muted">Your rank badge shows next to your name, and your post and comment
        Radiants show on your profile, to signed-in members. You can narrow that or hide it here. Who voted for what
        and your Radiant history are never shown to anyone. Awards can be hidden one by one on
        your <Link href="/reputation">reputation page</Link>. There is no public leaderboard.</p>
      <div className="spread">
        <label htmlFor="set-rank-vis">Who sees your rank and Radiants</label>
        <Select id="set-rank-vis" value={value} disabled={!s.data} onChange={(v) => void change(v as RankVisibility)} options={RANK_VISIBILITY.map((l) => ({ value: String(l.value), label: l.label }))} />
      </div>
      <p role="status" className="small muted" style={{ margin: 0 }}>{msg}</p>
      <ReputationExport />
    </section>
  );
}

/** Download your reputation data (ledger, awards, settings). A sensitive download: an old sign-in is asked to sign
 * in again first, the same step as the account export. */
function ReputationExport() {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [reauth, setReauth] = useState(false);
  async function download() {
    setBusy(true);
    setReauth(false);
    setNote(null);
    try {
      const data = await reputation.exportMine();
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = "agora-reputation.json";
      a.click();
      URL.revokeObjectURL(url);
      setNote("Your reputation data is downloaded.");
    } catch (e) {
      if (isReauthRequired(e)) { setReauth(true); setNote(REAUTH_ASK); }
      else setNote(e instanceof Error && e.message ? e.message : "Could not prepare the download. Try again.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div className="row"><button type="button" className="btn btn-sm" disabled={busy} onClick={() => void download()}>Download my reputation data</button></div>
      {note && <p role="status" className="small muted" style={{ margin: 0 }}>{note}</p>}
      {reauth && <ReauthAsk onCancel={() => { setReauth(false); setNote(null); }} />}
    </div>
  );
}

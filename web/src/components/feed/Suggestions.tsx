"use client";
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { feed, groups as groupsApi } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useT } from "@/lib/i18n";
import { Avatar, Skeleton } from "@/components/kit";
import { Glyph } from "@/components/Glyph";

/** "Suggested for you": people and groups. Hidden entirely when there is nothing to suggest or it failed to load
 * (suggestions are a nicety; the feed is the content). */
export function Suggestions() {
  const t = useT();
  const sugg = useApi(() => feed.suggestions());
  const d = sugg.data;
  if (sugg.error || (d && d.people.length + d.groups.length === 0)) return null;
  return (
    <div className="card home-sugg">
      <h2 className="home-sugg-h"><Glyph k="bond" />{t("home.suggested")}</h2>
      {!d ? <Skeleton variant="row" count={2} size={32} /> : (
        <ul className="home-sugg-list">
          {d.people.map((s) => (
            <li key={s.user_id} className="home-sugg-row">
              <Avatar name={s.display_name} userId={s.user_id} size="sm" />
              <span className="home-sugg-text">
                <Link href={`/profile/${encodeURIComponent(s.user_id)}`}>{s.display_name}</Link>
                {s.why && <span className="home-sugg-why">{s.why}</span>}
              </span>
              <span className="pc-tag">{t("home.person")}</span>
            </li>
          ))}
          {d.groups.map((g) => <SuggestedGroup key={g.group_id} g={g} />)}
        </ul>
      )}
    </div>
  );
}

/** Suggested groups are ones the member is not in yet: join first, then open the chat (a direct link was a 403). */
function SuggestedGroup({ g }: { g: { group_id: string; name: string; status_id?: string | null } }) {
  const t = useT();
  const router = useRouter();
  // M18: a discussion group's name carries its channel kind ("Single-cell modelling (discuss)"); members see the name.
  const name = g.name.replace(/\s*\((discuss|discussion)\)\s*$/i, "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function join() {
    setBusy(true);
    setErr(null);
    try {
      if (g.status_id) {
        const r = await feed.discuss(g.status_id);
        router.push(`/chats/${encodeURIComponent(r.group_id ?? g.group_id)}`);
      } else {
        await groupsApi.requestJoin(g.group_id);
        setErr(t("home.requestSent"));
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : t("home.joinFailed"));
    } finally {
      setBusy(false);
    }
  }
  return (
    <li className="home-sugg-row home-sugg-group">
      <Avatar name={name} size="sm" kind="group" />
      <span className="home-sugg-text">
        <span>{name}</span>
        <span className="home-sugg-why">{t("home.group")}</span>
        {err && <span className="home-sugg-why" role="status">{err}</span>}
      </span>
      <button type="button" className="btn btn-sm" onClick={join} disabled={busy} aria-label={t("home.joinNamed", { name })}>{t("home.join")}</button>
    </li>
  );
}

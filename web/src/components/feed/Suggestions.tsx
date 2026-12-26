"use client";
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { feed, groups as groupsApi } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useT } from "@/lib/i18n";
import { Avatar, SectionHeading, Skeleton, toast } from "@/components/kit";

/** "Suggested for you": people (with Follow) and groups (with Join). Hidden entirely when there is nothing to suggest
 * or it failed to load (suggestions are a nicety; the feed is the content). */
export function Suggestions() {
  const t = useT();
  const sugg = useApi(() => feed.suggestions());
  const d = sugg.data;
  const ids = (d?.people ?? []).map((p) => p.user_id);
  // One batch read for every Follow button (GET /feed/following); unknown until it answers, then the button shows.
  const follows = useApi(() => (ids.length ? feed.following(ids) : Promise.resolve({ following: {} as Record<string, boolean> })), [ids.join(",")]);
  if (sugg.error || (d && d.people.length + d.groups.length === 0)) return null;
  return (
    <section className="card home-sugg" aria-labelledby="home-sugg-h">
      <SectionHeading glyph="recommend" id="home-sugg-h">{t("home.suggested")}</SectionHeading>
      {!d ? <Skeleton variant="row" count={2} size={32} /> : (
        <ul className="home-sugg-list">
          {d.people.map((s) => (
            <li key={s.user_id} className="home-sugg-row">
              <Avatar name={s.display_name} userId={s.user_id} size="sm" />
              <span className="home-sugg-text">
                <Link href={`/profile/${encodeURIComponent(s.user_id)}`}>{s.display_name}</Link>
                {s.why && <span className="home-sugg-why">{s.why}</span>}
              </span>
              <FollowButton userId={s.user_id} name={s.display_name} following={follows.data?.following[s.user_id]} />
            </li>
          ))}
          {d.groups.map((g) => <SuggestedGroup key={g.group_id} g={g} />)}
        </ul>
      )}
    </section>
  );
}

/** Follow / Following, optimistic: flips at once and flips back with an error toast if the feed refuses. Unfollowing
 * from a suggestion is one tap too (it is undone just as easily). `following` undefined = not known yet. */
function FollowButton({ userId, name, following }: { userId: string; name: string; following: boolean | undefined }) {
  const t = useT();
  const [mine, setMine] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const on = mine ?? following;
  if (on === undefined) return <span className="home-sugg-btn-ph" aria-hidden="true" />;
  async function toggle() {
    const next = !on;
    setMine(next);
    setBusy(true);
    try {
      await (next ? feed.follow(userId) : feed.unfollow(userId));
    } catch (e) {
      setMine(!next);
      toast({ message: `${t("home.followFailed")} ${e instanceof Error ? e.message : ""}`.trim(), tone: "error" });
    } finally {
      setBusy(false);
    }
  }
  return (
    <button type="button" className={`btn btn-sm home-sugg-btn${on ? " is-on" : ""}`} aria-pressed={on} disabled={busy}
      aria-label={on ? t("home.unfollowNamed", { name }) : t("home.followNamed", { name })} onClick={() => void toggle()}>
      {on ? t("home.followingBtn") : t("home.followBtn")}
    </button>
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
        <span className="home-sugg-name">{name}</span>
        <span className="home-sugg-why">{t("home.group")}</span>
        {err && <span className="home-sugg-why" role="status">{err}</span>}
      </span>
      <button type="button" className="btn btn-sm home-sugg-btn" onClick={join} disabled={busy} aria-label={t("home.joinNamed", { name })}>{t("home.join")}</button>
    </li>
  );
}

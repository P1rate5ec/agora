"use client";
import { BlindSpotCard } from "@/components/Wave2Cards";
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { feed, groups as groupsApi } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { StatusCard } from "@/components/StatusCard";
import { FeedLinkCard } from "@/components/FeedLink";
import { Glyph } from "@/components/Glyph";

type Tab = "following" | "foryou";

export default function HomePage() {
  const [tab, setTab] = useState<Tab>("following");
  const timeline = useApi(() => feed.homeTimeline());
  const forYou = useApi(() => feed.forYouTimeline());
  const sugg = useApi(() => feed.suggestions());
  const current = tab === "following" ? timeline : forYou;
  // Posting needs a linked feed: show the one-click connect where the composer would be, instead of letting the
  // member write a post that can only fail.
  const unlinked = timeline.data?.feed_linked === false;

  return (
    <>
      <PageHeader title="Home" subtitle="Posts from people you follow, plus picks from Agora." />
      {unlinked ? <FeedLinkCard /> : <Composer onPosted={() => { timeline.reload(); setTab("following"); }} />}
      <BlindSpotCard />
      <div className="tabs" role="tablist" aria-label="Feed">
        <button role="tab" id="tab-following" aria-controls="panel" aria-selected={tab === "following"} onClick={() => setTab("following")}>Following</button>
        <button role="tab" id="tab-foryou" aria-controls="panel" aria-selected={tab === "foryou"} onClick={() => setTab("foryou")}>For you</button>
      </div>
      <div className="stack">
        <section id="panel" role="tabpanel" aria-labelledby={`tab-${tab}`}>
          {current.data?.feed_linked === false ? <p className="muted">Your timeline shows up here once your feed is connected.</p>
            : (
              <Async state={current} empty={(d) => d.items.length === 0}>
                {(d) => d.items.map((s) => <StatusCard key={s.id} s={s} />)}
              </Async>
            )}
        </section>
        <aside aria-label="Suggestions" className="card">
          <h2 className="gh"><Glyph k="bond" />Suggested for you</h2>
          <Async state={sugg} empty={(d) => d.people.length + d.groups.length === 0}>
            {(d) => (
              <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
                {d.people.map((s) => (
                  <li key={s.user_id} className="spread">
                    <span><Link href={`/profile/${encodeURIComponent(s.user_id)}`}>{s.display_name}</Link>
                      {s.why && <><br /><span className="small muted">{s.why}</span></>}</span>
                    <span className="tag">person</span>
                  </li>
                ))}
                {d.groups.map((g) => <SuggestedGroup key={g.group_id} g={g} />)}
              </ul>
            )}
          </Async>
        </aside>
      </div>
    </>
  );
}

/** Suggested groups are ones the member is not in yet: join first, then open the chat (a direct link was a 403). */
function SuggestedGroup({ g }: { g: { group_id: string; name: string; status_id?: string | null } }) {
  const router = useRouter();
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
        setErr("Request sent. You can open the chat once an admin lets you in.");
      }
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Could not join");
    } finally {
      setBusy(false);
    }
  }
  return (
    <li className="stack" style={{ gap: 4 }}>
      <span className="spread">
        <span>{g.name}</span>
        <span className="row">
          <span className="tag">group</span>
          <button type="button" className="btn btn-sm" onClick={join} disabled={busy} aria-label={`Join ${g.name}`}>Join</button>
        </span>
      </span>
      {err && <span className="small muted" role="status">{err}</span>}
    </li>
  );
}

function Composer({ onPosted }: { onPosted: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      await feed.post(text.trim());
      setText("");
      setMsg({ ok: true, text: "Posted to your feed." });
      onPosted();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Could not post" });
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="card stack" onSubmit={submit} aria-labelledby="compose-h">
      <h2 id="compose-h" className="gh flush"><Glyph k="write" />Write a post</h2>
      <label htmlFor="compose-text" className="sr-only">Your post</label>
      <textarea id="compose-text" maxLength={500} value={text} onChange={(e) => setText(e.target.value)}
        placeholder="Share a paper, a question or a result" />
      <div className="spread">
        <span className="small muted">{500 - text.length} characters left · posts go to your feed, connected in <Link href="/settings">Settings</Link></span>
        <button className="btn btn-primary btn-sm" type="submit" disabled={busy || !text.trim()}>{busy ? "Posting…" : "Post"}</button>
      </div>
      {msg && <p role={msg.ok ? "status" : "alert"} className={msg.ok ? "small muted" : "alert alert-error"}>{msg.text}</p>}
    </form>
  );
}

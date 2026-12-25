"use client";
import { useEffect, useState, type FormEvent } from "react";
import { surveys, type Reaction, type Reactions } from "@/lib/api/surveys";
import { useApi } from "@/lib/useApi";
import { timeAgo } from "@/components/ui";
import { AskButton, ConfirmButton } from "@/components/Confirm";

/** Likes, dislikes and comments on one poll or survey. Comments carry pen names only. */
export function Discussion({ id }: { id: string }) {
  const list = useApi(() => surveys.comments(id), [id]);
  const [counts, setCounts] = useState<Reactions | null>(null);
  const [msg, setMsg] = useState<{ error: boolean; text: string } | null>(null);
  useEffect(() => {
    let live = true;
    surveys.reaction(id).then((r) => { if (live) setCounts(r); }).catch(() => {});
    return () => { live = false; };
  }, [id]);

  async function run(fn: () => Promise<void>, fallback: string) {
    setMsg(null);
    try { await fn(); } catch (x) { setMsg({ error: true, text: x instanceof Error ? x.message : fallback }); }
  }
  async function add(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const text = String(new FormData(form).get("text") ?? "").trim();
    if (!text) return;
    await run(async () => { await surveys.comment(id, text); form.reset(); list.reload(); }, "Could not post");
  }
  const react = (v: Reaction) => run(async () => setCounts(await surveys.react(id, counts?.mine === v ? "none" : v)), "Could not react");

  return (
    <section className="card stack" aria-label="Discussion">
      <div className="spread">
        <h2>Discussion</h2>
        <div className="row">
          {(["like", "dislike"] as const).map((v) => (
            <button key={v} type="button" className={`btn btn-sm${counts?.mine === v ? " btn-primary" : ""}`} aria-pressed={counts?.mine === v} onClick={() => react(v)}>
              {v === "like" ? "Like" : "Dislike"}{counts ? ` (${v === "like" ? counts.likes : counts.dislikes})` : ""}
            </button>
          ))}
        </div>
      </div>
      {msg && <p role={msg.error ? "alert" : "status"} className={msg.error ? "alert alert-error" : "small"}>{msg.text}</p>}
      {list.error && <p role="alert" className="alert alert-error">{list.error}</p>}
      {(list.data ?? []).length === 0 ? <p className="small muted">{list.loading ? "Loading comments…" : "No comments yet."}</p> : (
        <ul className="stack" style={{ listStyle: "none", padding: 0 }} aria-label="Comments">
          {list.data!.map((c) => (
            <li key={c.id} className="stack">
              <div className="spread small"><strong>{c.author}</strong><span className="muted">{c.created_at ? timeAgo(c.created_at) : ""}</span></div>
              <p style={{ overflowWrap: "anywhere" }}>{c.text}</p>
              <div className="row">
                {c.mine
                  ? <ConfirmButton label="Delete" question="Delete your comment?" yesLabel="Delete comment" onConfirm={() => run(async () => { await surveys.removeComment(c.id); list.reload(); }, "Could not delete")} />
                  : <AskButton label="Report" className="btn-sm btn-ghost" required prompt="What is wrong with this comment?" submitLabel="Send report"
                      onSubmit={(reason) => run(async () => { await surveys.reportComment(c.id, reason); setMsg({ error: false, text: "Report sent to Agora staff." }); }, "Could not report")} />}
              </div>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={add} className="stack" aria-label="Add a comment">
        <div className="field"><label htmlFor={`sv-comment-${id}`}>Comment</label><textarea id={`sv-comment-${id}`} name="text" maxLength={2000} rows={2} /></div>
        <p className="small muted">Comments show your pen name. A comment can show that you took part, and on a survey aimed at a field it hints at your interests.</p>
        <div><button className="btn btn-sm">Post comment</button></div>
      </form>
    </section>
  );
}

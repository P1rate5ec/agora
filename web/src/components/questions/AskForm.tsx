"use client";
// Ask a question (or edit one). While the title is typed, similar questions are shown so people find an existing
// thread first. Audience and anonymity are fixed once asked (the server refuses to change them), so editing hides them.
import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { communityLabel, questions, type Audience, type QuestionFull, type Similar } from "@/lib/api/questions";
import { Body } from "./parts";
import { useQuery } from "@/lib/useApi";
import { errText } from "./parts";

const splitList = (v: string) => v.split(",").map((x) => x.trim()).filter(Boolean);

export function AskForm({ editing, defaultCommunity = "", groups = [], onSaved, onCancel }: {
  editing?: QuestionFull; defaultCommunity?: string; groups?: { id: string; name: string }[];
  onSaved: (q: QuestionFull) => void; onCancel?: () => void;
}) {
  const [title, setTitle] = useState(editing?.title ?? "");
  const [body, setBody] = useState(editing?.body ?? "");
  const [fields, setFields] = useState<string[]>(editing?.fields ?? []);
  const [community, setCommunity] = useState(editing?.community?.slug ?? defaultCommunity);
  const [fieldDraft, setFieldDraft] = useState("");
  const [tags, setTags] = useState(editing?.tags.join(", ") ?? "");
  const [audience, setAudience] = useState<Audience>("members");
  const [groupId, setGroupId] = useState("");
  const [anonymous, setAnonymous] = useState(false);
  const [similar, setSimilar] = useState<Similar[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const known = useQuery(["questions", "communities"], () => questions.communities());

  useEffect(() => {
    if (editing || title.trim().length < 8) return;
    let live = true;
    const h = setTimeout(() => {
      questions.similar(title).then((r) => { if (live) setSimilar(r.items); }).catch(() => { if (live) setSimilar([]); });
    }, 400);
    return () => { live = false; clearTimeout(h); };
  }, [title, editing]);

  function addField(v: string) {
    const f = v.trim().slice(0, 60);
    if (!f || fields.length >= 3 || fields.some((x) => x.toLowerCase() === f.toLowerCase())) return;
    setFields([...fields, f]);
    setFieldDraft("");
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setErr(null);
    const tagList = splitList(tags);
    if (title.trim().length < 10) { setErr("Give the question a title of at least 10 characters."); return; }
    if (tagList.length > 5) { setErr("Use at most 5 tags."); return; }
    if (audience === "group" && !groupId) { setErr("Pick the group that should see it."); return; }
    setBusy(true);
    try {
      const out = editing
        ? await questions.edit(editing.id, { title: title.trim(), body, fields, tags: tagList })
        : await questions.ask({ title: title.trim(), body, fields, tags: tagList, audience, group_id: audience === "group" ? groupId : null, anonymous,
          community: community || null });
      onSaved(out);
    } catch (ex) {
      setErr(errText(ex, "That did not post. Try again."));
    } finally {
      setBusy(false);
    }
  }

  // Communities the member can post in: approved ones they joined or run, plus the one they came from.
  const postable = [...(known.data?.home ?? []), ...(known.data?.popular ?? [])]
    .filter((c) => (c.status ?? "approved") === "approved" && (c.joined || c.role || c.slug === defaultCommunity));
  const picked = postable.find((c) => c.slug === community);
  const rules = useQuery(["questions", "community", community || "-"], () => community ? questions.community(community) : Promise.resolve(null));
  const fieldNames = [...(known.data?.fields ?? []).map((f) => f.name), ...(picked?.fields ?? [])];
  const suggestions = [...new Set(fieldNames)].filter((n) => !fields.some((f) => f.toLowerCase() === n.toLowerCase())).slice(0, 8);

  return (
    <form className="stack q-ask" onSubmit={submit} aria-label={editing ? "Edit question" : "Ask a question"}>
      <div className="field">
        <label htmlFor="q-ask-title">Question</label>
        <input id="q-ask-title" value={title} maxLength={200} required minLength={10} autoFocus={!editing}
          placeholder="What do you want to know? Be specific." onChange={(e) => setTitle(e.target.value)} />
        <span className="hint">{title.length}/200</span>
      </div>
      {!editing && title.trim().length >= 8 && similar.length > 0 && (
        <aside className="card q-similar" aria-label="Similar questions">
          <p className="small"><strong>Already asked?</strong> These look similar:</p>
          <ul className="plain">
            {similar.map((s) => (
              <li key={s.id}><Link href={`/questions/${encodeURIComponent(s.id)}`}>{s.title}</Link>{" "}
                <span className="small muted">{s.answer_count} answer{s.answer_count === 1 ? "" : "s"}{s.answered ? " · solved" : ""}</span></li>
            ))}
          </ul>
        </aside>
      )}
      <div className="field">
        <label htmlFor="q-ask-body">Details (optional)</label>
        <textarea id="q-ask-body" rows={6} value={body} maxLength={10000} onChange={(e) => setBody(e.target.value)}
          placeholder="Context, what you tried, what would count as an answer. Put code between ``` lines." />
        <span className="hint">Don&apos;t paste anything you are not ready to share with the audience below. Edits replace the old text; no history is kept.</span>
      </div>
      <div className="field">
        <label htmlFor="q-ask-community">Community</label>
        {editing ? (
          <p className="small">{editing.community ? communityLabel(editing.community.slug) : "None"} <span className="muted">(can&apos;t be changed)</span></p>
        ) : (
          <select id="q-ask-community" value={community} onChange={(e) => setCommunity(e.target.value)}>
            <option value="">No community (all members&apos; feed)</option>
            {postable.map((c) => <option key={c.slug} value={c.slug}>{communityLabel(c.slug)} · {c.name}</option>)}
            {community && !picked && <option value={community}>{communityLabel(community)}</option>}
          </select>
        )}
        {!editing && rules.data?.rules && (
          <details className="q-rules" open>
            <summary className="small">Rules of {communityLabel(community)}</summary>
            <Body text={rules.data.rules} className="q-body small" />
          </details>
        )}
        {!editing && <span className="hint">Join a community to post in it. <Link href="/questions/communities/new">Request a new one</Link>.</span>}
      </div>
      <fieldset className="field">
        <legend>Research fields (up to 3)</legend>
        <div className="row">
          {fields.map((f) => (
            <button key={f} type="button" className="tag tag-accent" aria-label={`Remove ${f}`} onClick={() => setFields(fields.filter((x) => x !== f))}>
              {f} ×
            </button>
          ))}
          {fields.length < 3 && (
            <input aria-label="Add a research field" placeholder="Add a field, e.g. Phycology" value={fieldDraft} maxLength={60}
              onChange={(e) => setFieldDraft(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); addField(fieldDraft); } }}
              onBlur={() => addField(fieldDraft)} />
          )}
        </div>
        {fields.length < 3 && suggestions.length > 0 && (
          <div className="row small">
            {suggestions.map((n) => (
              <button key={n} type="button" className="tag" onClick={() => addField(n)}>+ {n}</button>
            ))}
          </div>
        )}
      </fieldset>
      <div className="field">
        <label htmlFor="q-ask-tags">Tags (optional, comma separated, up to 5)</label>
        <input id="q-ask-tags" value={tags} maxLength={200} placeholder="e.g. crispr, protocols" onChange={(e) => setTags(e.target.value)} />
      </div>
      {!editing && (
        <>
          <fieldset className="field">
            <legend>Who can see it</legend>
            <label className="check"><input type="radio" name="aud" checked={audience === "members"} onChange={() => setAudience("members")} /> All Agora members</label>
            <label className="check"><input type="radio" name="aud" checked={audience === "connections"} onChange={() => setAudience("connections")} /> Only my connections</label>
            {groups.length > 0 && (
              <label className="check"><input type="radio" name="aud" checked={audience === "group"} onChange={() => setAudience("group")} /> One of my groups{" "}
                {audience === "group" && (
                  <select aria-label="Group" value={groupId} onChange={(e) => setGroupId(e.target.value)}>
                    <option value="">Choose…</option>
                    {groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
                  </select>
                )}
              </label>
            )}
            <span className="hint">This can&apos;t be changed later. Questions are never public on the web.</span>
          </fieldset>
          <div className="field">
            <label className="check"><input type="checkbox" checked={anonymous} onChange={(e) => setAnonymous(e.target.checked)} /> Ask anonymously</label>
            <span className="hint">Your name is hidden from everyone. Moderators can still see it if the question is reported.</span>
          </div>
        </>
      )}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy}>{editing ? "Save" : "Post question"}</button>
        {onCancel && <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>}
      </div>
    </form>
  );
}

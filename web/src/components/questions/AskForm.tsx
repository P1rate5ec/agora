"use client";
// Ask a question (or edit one). While the title is typed, similar questions are shown so people find an existing
// thread first. Audience and anonymity are fixed once asked (the server refuses to change them), so editing hides them.
// A new question's draft is kept until it is posted: in this tab's storage (lib/drafts.ts, so a reload or a session that
// ran out loses nothing), except an anonymous one, which stays in memory only.
import { Select } from "@/components/kit/Select";
import { SwitchRow } from "@/components/kit";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useDesktopAutoFocus } from "@/lib/autoFocus";
import { getSessionState } from "@/lib/auth/session";
import { loadDraft, saveDraft } from "@/lib/drafts";
import { communityLabel, questions, type Audience, type QuestionFull, type Similar } from "@/lib/api/questions";
import { useQuery } from "@/lib/useApi";
import { Body, errText } from "./parts";
import { CommunityPicker } from "./CommunityPicker";
import { IDENTIFYING_HINT, mayIdentify } from "./Composer";

const splitList = (v: string) => v.split(",").map((x) => x.trim()).filter(Boolean);

interface Draft { title: string; body: string; fields: string[]; tags: string; audience: Audience; groupId: string; anonymous: boolean; community: string }
const DRAFT = "question";
let saved: { user: string; draft: Draft } | null = null;
const userNow = () => getSessionState().session?.userId ?? "";
const keptDraft = () => (saved?.user === userNow() ? saved.draft : loadDraft<Draft>(DRAFT));
function keepDraft(d: Draft) {
  saved = { user: userNow(), draft: d };
  saveDraft(DRAFT, !d.anonymous && (d.title.trim() || d.body.trim()) ? d : null);
}
/** Forget the draft (after posting). */
export const clearAskDraft = () => { saved = null; saveDraft(DRAFT, null); };

export const ASK_ANON_HINT = "Your name is hidden from everyone. Moderators can still see it if the question is reported.";

export function AskForm({ editing, defaultCommunity = "", groups = [], onSaved, onCancel }: {
  editing?: QuestionFull; defaultCommunity?: string; groups?: { id: string; name: string }[];
  onSaved: (q: QuestionFull) => void; onCancel?: () => void;
}) {
  const [d] = useState(() => (editing ? null : keptDraft()));
  // A new question starts in its title on desktops; phones wait for a tap (no keyboard on arrival, D2).
  const titleRef = useRef<HTMLTextAreaElement>(null);
  useDesktopAutoFocus(titleRef, !editing);
  const [title, setTitle] = useState(editing?.title ?? d?.title ?? "");
  const [body, setBody] = useState(editing?.body ?? d?.body ?? "");
  const [fields, setFields] = useState<string[]>(editing?.fields ?? d?.fields ?? []);
  const [community, setCommunity] = useState(editing?.community?.slug ?? (defaultCommunity || d?.community || ""));
  const [fieldDraft, setFieldDraft] = useState("");
  const [tags, setTags] = useState(editing?.tags.join(", ") ?? d?.tags ?? "");
  const [audience, setAudience] = useState<Audience>(d?.audience ?? "members");
  const [groupId, setGroupId] = useState(d?.groupId ?? "");
  const [anonymous, setAnonymous] = useState(d?.anonymous ?? false);
  const [similar, setSimilar] = useState<Similar[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [tried, setTried] = useState(false);
  const known = useQuery(["questions", "communities"], () => questions.communities());

  useEffect(() => {
    if (!editing) keepDraft({ title, body, fields, tags, audience, groupId, anonymous, community });
  }, [editing, title, body, fields, tags, audience, groupId, anonymous, community]);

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

  const tagList = splitList(tags);
  const problems = {
    title: title.trim().length < 10 ? "Give the question a title of at least 10 characters." : null,
    tags: tagList.length > 5 ? "Use at most 5 tags." : null,
    group: !editing && audience === "group" && !groupId ? "Pick the group that should see it." : null,
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    setErr(null);
    setTried(true);
    const first = problems.title ?? problems.tags ?? problems.group;
    if (first) { setErr(first); return; }
    setBusy(true);
    try {
      const out = editing
        ? await questions.edit(editing.id, { title: title.trim(), body, fields, tags: tagList })
        : await questions.ask({ title: title.trim(), body, fields, tags: tagList, audience, group_id: audience === "group" ? groupId : null, anonymous: anonymous && audience !== "connections",
          community: community || null });
      if (!editing) clearAskDraft();
      onSaved(out);
    } catch (ex) {
      setErr(errText(ex, "That did not post. Try again."));
    } finally {
      setBusy(false);
    }
  }

  // Communities the member can post in: approved ones they joined or run, plus the one they came from.
  const seen = new Set<string>();
  const postable = [...(known.data?.home ?? []), ...(known.data?.popular ?? [])]
    .filter((c) => (c.status ?? "approved") === "approved" && (c.joined || c.role || c.slug === defaultCommunity))
    .filter((c) => !seen.has(c.slug) && seen.add(c.slug));
  const picked = postable.find((c) => c.slug === community);
  const rules = useQuery(["questions", "community", community || "-"], () => community ? questions.community(community) : Promise.resolve(null));
  const fieldNames = [...(known.data?.fields ?? []).map((f) => f.name), ...(picked?.fields ?? [])];
  const suggestions = [...new Set(fieldNames)].filter((n) => !fields.some((f) => f.toLowerCase() === n.toLowerCase())).slice(0, 8);
  const show = (k: keyof typeof problems) => (tried ? problems[k] : null);

  return (
    <form className="q-ask" onSubmit={submit} aria-label={editing ? "Edit question" : "Ask a question"} noValidate>
      <div className="field">
        <label htmlFor="q-ask-title">Question</label>
        <textarea ref={titleRef} id="q-ask-title" className="q-ask-title" rows={2} value={title} maxLength={200} required
          aria-invalid={show("title") ? true : undefined} aria-describedby="q-ask-title-hint"
          placeholder="What do you want to know? Be specific." onChange={(e) => setTitle(e.target.value.replace(/\n/g, " "))} />
        <span id="q-ask-title-hint" className={`hint q-hint-row${show("title") ? " q-field-err" : ""}`}>
          <span>{show("title") ?? "At least 10 characters."}</span><span aria-hidden="true">{title.length}/200</span>
        </span>
      </div>
      {!editing && title.trim().length >= 8 && similar.length > 0 && (
        <aside className="q-similar" aria-label="Similar questions">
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
          placeholder="Context, what you tried, what would count as an answer." />
        <span className="hint">Code goes between two lines of three backticks (```).</span>
      </div>
      <div className="field">
        <span className="q-label" id="q-ask-community-l">Community</span>
        {editing ? (
          <p className="small">{editing.community ? communityLabel(editing.community.slug) : "None"} <span className="muted">(can&apos;t be changed)</span></p>
        ) : (
          <CommunityPicker value={community} options={postable} onChange={setCommunity} loading={!known.data} />
        )}
        {!editing && rules.data?.rules && (
          <details className="q-rules">
            <summary className="small">Rules of {communityLabel(community)}</summary>
            <Body text={rules.data.rules} className="q-body small" />
          </details>
        )}
        {!editing && <span className="hint">Join a community to post in it. <Link href="/questions/communities/new">Request a new one</Link>.</span>}
      </div>
      <fieldset className="field">
        <legend>Research fields (up to 3)</legend>
        <div className="q-taginput">
          {fields.map((f) => (
            <button key={f} type="button" className="q-chip is-on q-chip-sm" aria-label={`Remove ${f}`} onClick={() => setFields(fields.filter((x) => x !== f))}>
              {f} <span aria-hidden="true">×</span>
            </button>
          ))}
          {fields.length < 3 && (
            <input aria-label="Add a research field" placeholder={fields.length ? "Add another" : "Add a field, e.g. Phycology"} value={fieldDraft} maxLength={60}
              onChange={(e) => setFieldDraft(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); addField(fieldDraft); } }}
              onBlur={() => addField(fieldDraft)} />
          )}
        </div>
        {fields.length < 3 && suggestions.length > 0 && (
          <div className="q-chiprow q-fade" data-scroll-x="">
            {suggestions.map((n) => (
              <button key={n} type="button" className="q-chip q-chip-sm press" onClick={() => addField(n)}>+ {n}</button>
            ))}
          </div>
        )}
      </fieldset>
      <div className="field">
        <label htmlFor="q-ask-tags">Tags (optional, comma separated, up to 5)</label>
        <input id="q-ask-tags" value={tags} maxLength={200} placeholder="e.g. crispr, protocols" aria-invalid={show("tags") ? true : undefined}
          onChange={(e) => setTags(e.target.value)} />
        {show("tags") && <span className="hint q-field-err">{show("tags")}</span>}
      </div>
      {!editing && (
        <>
          <fieldset className="field">
            <legend>Who can see it</legend>
            <div className="q-seg">
              <label className="q-seg-item"><input type="radio" name="aud" checked={audience === "members"} onChange={() => setAudience("members")} /> All Agora members</label>
              <label className="q-seg-item"><input type="radio" name="aud" checked={audience === "connections"} onChange={() => setAudience("connections")} /> Only my connections</label>
              {groups.length > 0 && (
                <label className="q-seg-item"><input type="radio" name="aud" checked={audience === "group"} onChange={() => setAudience("group")} /> One of my groups</label>
              )}
            </div>
            {audience === "group" && groups.length > 0 && (
              <Select aria-label="Group" value={groupId} onChange={(v) => setGroupId(v)} aria-invalid={show("group") ? true : undefined} options={[{ value: "", label: "Choose…" }, ...groups.map((g) => ({ value: String(g.id), label: g.name }))]} />
            )}
            {show("group") && <span className="hint q-field-err">{show("group")}</span>}
            <span className="hint">This can&apos;t be changed later. Questions are never public on the web.</span>
          </fieldset>
          <SwitchRow className="q-anon-row" label="Ask anonymously"
            hint={audience === "connections" ? "Not available for questions to your connections only: who your connections are could give you away." : ASK_ANON_HINT}
            checked={anonymous && audience !== "connections"} disabled={audience === "connections"}
            onChange={(e) => setAnonymous(e.target.checked)} />
          {anonymous && audience === "group" && <p className="small muted">In a small group, others may be able to guess who asked.</p>}
          {anonymous && audience !== "connections" && mayIdentify(`${title} ${body}`) && <p className="q-warn small" role="status">{IDENTIFYING_HINT}</p>}
        </>
      )}
      {err && <p role="alert" className="alert alert-error">{err}</p>}
      <div className="q-ask-acts">
        {onCancel && <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>}
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Posting…" : editing ? "Save" : "Post question"}</button>
      </div>
    </form>
  );
}

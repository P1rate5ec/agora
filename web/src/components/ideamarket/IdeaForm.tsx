"use client";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ErrorState, Skeleton } from "@/components/kit";
import { ideaMarket, PUBLIC_WARNING, type IdeaDetailWire } from "@/lib/api/ideamarket";
import { ApiError } from "@/lib/api/http";
import { getSession } from "@/lib/auth/session";
import { useApi } from "@/lib/useApi";
import { Choices } from "@/components/evidence/parts";
import { PublicNote } from "@/components/evidence/PublicNote";
import { errorText, Problem, useAction } from "@/components/deals/parts";
import { TermsFields, useTerms } from "./TermsFields";

export function LegalNotice() {
  return <p className="notice" role="note">Ideas alone are generally not legally protectable. This is not legal advice.</p>;
}
const split = (s: string) => [...new Set(s.split(",").map((x) => x.trim()).filter(Boolean))];

/** Seal an idea, or edit its teaser part (`was`). It stays private unless the member asks to post it and has read the note about
 * patents. Before that, the public part is compared with the sealed text. */
export function IdeaForm({ was, onDone }: { was?: IdeaDetailWire; onDone: (i: IdeaDetailWire) => void }) {
  const [title, setTitle] = useState(was?.title ?? "");
  const [teaser, setTeaser] = useState(was?.teaser ?? "");
  const [full, setFull] = useState("");
  const [fields, setFields] = useState(was?.fields.join(", ") ?? "");
  const terms = useTerms(was?.terms);
  const [leak, setLeak] = useState<string | null>(null);
  const [fine, setFine] = useState(false);
  const [where, setWhere] = useState<"private" | "market">("private");
  const [read, setRead] = useState(false);
  const a = useAction();
  const router = useRouter();
  const secret = was ? was.full_text ?? "" : full;
  const changed = () => { setLeak(null); setFine(false); a.setError(null); };

  const list = split(fields);
  const same = (x: string, y: string) => x.trim() === y;
  const note = terms.draft.note.trim();
  /** Something others can read would change: the same question as when it was first posted. */
  const goesPublic = was ? was.status !== "private" && (!same(title, was.title) || !same(teaser, was.teaser) || list.join() !== was.fields.join() || note !== (was.terms?.note ?? "")) : where === "market";

  async function submit(e: FormEvent) {
    e.preventDefault();
    const t = terms.read();
    const wrong = title.trim().length < 3 ? "The title needs at least 3 characters." : teaser.trim().length < 10 ? "The teaser needs at least 10 characters."
      : !was && full.trim().length < 20 ? "The sealed idea needs at least 20 characters." : list.length === 0 ? "Name at least one field, so that people who can judge or build it find it."
        : list.length > 12 ? "Name at most 12 fields." : typeof t === "string" ? t : goesPublic && !read ? "Read the note about patents and tick the box first." : null;
    if (wrong || typeof t === "string") { a.setError(wrong); return; }
    await a.run(async () => {
      if (!fine) {
        const { copied } = await ideaMarket.leakCheck([title, teaser, t.note, list.join(" ")].join("\n"), secret);
        if (copied) { setLeak(copied); return; }
      }
      const body = { title: title.trim(), teaser: teaser.trim(), fields: list, terms: t, ...(fine ? { confirm_public_overlap: true } : {}), ...(goesPublic ? { acknowledge_disclosure: read } : {}) };
      try {
        onDone(was ? await ideaMarket.edit(was.id, body) : await ideaMarket.create({ ...body, full_text: full, publish: goesPublic }));
      } catch (err) {
        // one public part on its own repeats the sealed text: the member decides
        if (err instanceof ApiError && err.status === 409 && /repeats words/.test(err.message)) { setLeak(""); return; }
        throw new Error(errorText(err));
      }
    });
  }

  return (
    <form className="deal-form stack" onSubmit={(e) => void submit(e)} aria-label={was ? "Edit idea" : "New idea"} noValidate>
      <section className="card stack">
        <h2>The public part</h2>
        <p className="small muted" style={{ margin: 0 }}>{(was ? was.status === "private" : where === "private") ? "Only you can read this until you post it. Then every member can." : "Every member can read this."} Say what the idea does and for whom, not how it works.</p>
        <div className="field"><label htmlFor="id-title">Title</label><input id="id-title" maxLength={200} value={title} onChange={(e) => { changed(); setTitle(e.target.value); }} /></div>
        <div className="field"><label htmlFor="id-teaser">Teaser (public)</label><textarea id="id-teaser" rows={3} maxLength={1000} value={teaser} onChange={(e) => { changed(); setTeaser(e.target.value); }} /></div>
        <div className="field"><label htmlFor="id-fields">Fields, separated by commas</label><input id="id-fields" value={fields} placeholder="Ecology, Materials science" onChange={(e) => { changed(); setFields(e.target.value); }} />
          <span className="hint">People who work in one of these fields can score the idea.</span></div>
        {was && <p className="small muted" style={{ margin: 0 }}>If you change this part, earlier scores no longer count. The people who gave them are asked to look again.</p>}
      </section>
      <section className="card stack">
        <h2>The sealed part</h2>
        {was ? <p style={{ margin: 0 }}>The sealed text cannot change: its seal proves what you wrote and when. For a new version, post a new idea.</p> : (
          <>
            <p className="small muted" style={{ margin: 0 }}>Kept encrypted. It is opened to a builder only after you have both signed the Idea Agreement.</p>
            <div className="field"><label htmlFor="id-full">Full idea (sealed)</label><textarea id="id-full" rows={8} maxLength={50_000} value={full} onChange={(e) => { changed(); setFull(e.target.value); }} />
              <span className="hint">You cannot change it once it is sealed.</span></div>
          </>)}
      </section>
      <section className="card stack">
        <h2>Your terms</h2>
        <p className="small muted" style={{ margin: 0 }}>{was ? "For new builders. Matches already open keep their own terms." : "Where a talk with a builder starts. Both of you can suggest changes before signing."}</p>
        <TermsFields draft={terms.draft} set={(p) => { changed(); terms.set(p); }} />
      </section>
      {!was && (
        <section className="card stack">
          <Choices legend="Who can see it?" name="id-where" value={where} onChange={(v) => { a.setError(null); setRead(false); setWhere(v); }} options={[
            { value: "private", label: "Only me", hint: "Sealed with the time. You can post it later." },
            { value: "market", label: "Post it on the Idea Market", hint: "Every member sees the public part. Counts as publishing." }]} />
        </section>)}
      {goesPublic && <PublicNote warning={was?.public_warning ?? PUBLIC_WARNING} checked={read} onChange={(v) => { a.setError(null); setRead(v); }} label="I have read this. Make the public part public" />}
      <LegalNotice />
      {leak !== null && (
        <div role="alert" className="alert alert-warning stack">
          <p style={{ margin: 0 }}><strong>The public part repeats words of your sealed idea{leak ? ":" : "."}</strong>{leak && <> “{leak}”</>}</p>
          <p style={{ margin: 0 }}>Reword it so that the teaser does not give the idea away.</p>
          <label className="check"><input type="checkbox" checked={fine} onChange={(e) => setFine(e.target.checked)} /> <span>These words may be public. Keep them as they are.</span></label>
        </div>)}
      <Problem error={a.error} />
      <div className="row">
        <button className="btn btn-primary" type="submit" disabled={a.busy || (leak !== null && !fine)}>{a.busy ? "Checking…" : was ? "Save changes" : where === "market" ? "Seal and post" : "Seal and keep private"}</button>
        <button className="btn btn-ghost" type="button" onClick={() => router.back()}>Cancel</button>
      </div>
    </form>
  );
}

export function EditIdea({ id }: { id: string }) {
  const router = useRouter();
  const state = useApi(() => ideaMarket.get(id), [id]);
  if (state.error) return <ErrorState message={state.error} onRetry={state.reload} />;
  if (!state.data) return <Skeleton variant="field" count={4} label="Loading the idea" />;
  if (state.data.owner_id !== getSession()?.userId) return <ErrorState message="Only the originator can change this idea." />;
  return <IdeaForm was={state.data} onDone={() => router.replace(`/idea-market/${encodeURIComponent(id)}`)} />;
}

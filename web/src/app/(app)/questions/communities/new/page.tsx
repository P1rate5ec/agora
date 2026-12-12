"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { COMMUNITY_SLUG, communityLabel, questions, slugify } from "@/lib/api/questions";
import { invalidate } from "@/lib/queryCache";
import { useQuery } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { errText } from "@/components/questions/parts";

/** /questions/communities/new: request a community. Agora staff review every one before it goes live. */
export default function RequestCommunityPage() {
  const mine = useQuery(["questions", "communities"], () => questions.communities());
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [touched, setTouched] = useState(false);
  const [description, setDescription] = useState("");
  const [rules, setRules] = useState("");
  const [fields, setFields] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const address = touched ? slug : slugify(name);
  const requests = (mine.data?.home ?? []).filter((c) => c.status && c.status !== "approved");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setErr(null);
    if (name.trim().length < 3) { setErr("Give the community a name of at least 3 characters."); return; }
    if (!COMMUNITY_SLUG.test(address) || address.includes("--")) {
      setErr("The address must be 3 to 40 lower-case letters, digits or single hyphens."); return;
    }
    const list = fields.split(",").map((f) => f.trim()).filter(Boolean);
    if (list.length > 3) { setErr("Use at most 3 research fields."); return; }
    setBusy(true);
    try {
      const c = await questions.requestCommunity({ slug: address, name: name.trim(), description: description.trim(), rules: rules.trim(), fields: list });
      invalidate(["questions"]);
      setSent(c.slug);
      setName(""); setSlug(""); setTouched(false); setDescription(""); setRules(""); setFields("");
    } catch (ex) {
      setErr(errText(ex, "The request did not go through. Try again."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="q-ask-page">
      <Link href="/questions/communities" className="q-back small">← Communities</Link>
      <PageHeader title="Request a community" topBarTitle="New community" subtitle="Communities gather questions on one subject so people find each other. Agora staff review every request before it goes live." />
      {sent && <p role="status" className="alert q-sent">Sent. {communityLabel(sent)} is waiting for review; you&apos;ll get a notification when staff decide. You will be its owner.</p>}
      <form className="q-ask" onSubmit={submit} aria-label="Request a community" noValidate>
        <div className="field">
          <label htmlFor="c-name">Name</label>
          <input id="c-name" value={name} maxLength={80} required placeholder="e.g. Kelp aquaculture" onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="c-slug">Address</label>
          <div className="q-slug"><span className="muted">a/</span>
            <input id="c-slug" value={address} maxLength={40} placeholder="kelp-aquaculture"
              onChange={(e) => { setTouched(true); setSlug(e.target.value.toLowerCase()); }} /></div>
          <span className="hint">3 to 40 lower-case letters, digits or hyphens. It can&apos;t be changed later.{address && <> Members will find it at <strong>{communityLabel(address)}</strong>.</>}</span>
        </div>
        <div className="field">
          <label htmlFor="c-desc">What it is for</label>
          <textarea id="c-desc" rows={3} maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)}
            placeholder="One or two sentences members see before they join." />
        </div>
        <div className="field">
          <label htmlFor="c-rules">Rules (optional)</label>
          <textarea id="c-rules" rows={5} maxLength={5000} value={rules} onChange={(e) => setRules(e.target.value)}
            placeholder={"1. Stay on topic\n2. Cite sources when you can"} />
          <span className="hint">Your rules add to Agora&apos;s; they can&apos;t loosen them.</span>
        </div>
        <div className="field">
          <label htmlFor="c-fields">Research fields (optional, comma separated, up to 3)</label>
          <input id="c-fields" value={fields} maxLength={200} placeholder="e.g. Phycology, Aquaculture" onChange={(e) => setFields(e.target.value)} />
        </div>
        {err && <p role="alert" className="alert alert-error">{err}</p>}
        <p className="hint">Agora staff read every request, usually within a few days. You become its owner and can add admins.</p>
        <div className="q-ask-acts"><button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Sending…" : "Send for review"}</button></div>
      </form>
      {requests.length > 0 && (
        <section className="stack" aria-label="Your requests">
          <h2 className="section-h">Your requests</h2>
          <ul className="plain q-dir-list">
            {requests.map((c) => (
              <li key={c.slug} className="q-dir-card is-waiting small">
                <strong>{communityLabel(c.slug)}</strong> · {c.name} · {c.status === "pending" ? "waiting for review" : c.status}
                {c.review_note && <p className="muted">Note from Agora staff: {c.review_note}</p>}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

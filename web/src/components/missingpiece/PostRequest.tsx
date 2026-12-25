"use client";
// Post a missing piece. Asking the right few people is the default; the open board is a choice.
import { useState, type FormEvent } from "react";
import { ListInput } from "@/components/ListInput";
import { Select } from "@/components/kit";
import { groups } from "@/lib/api";
import { missingpiece, type OfferCode, type PieceRequest, type Visibility } from "@/lib/api/missingpiece";
import { useApi } from "@/lib/useApi";
import { ownGroups } from "@/components/datafinder/ownGroups";
import { errText } from "./common";
import { OFFER_LABELS } from "./RequestCard";

const FREE_OFFERS: OfferCode[] = ["acknowledgement", "coauthorship", "skill_swap"];

export function PostRequest({ initialTitle = "", onDone, onCancel }: { initialTitle?: string; onDone: (r: PieceRequest) => void; onCancel: () => void }) {
  const [title, setTitle] = useState(initialTitle.slice(0, 300));
  const [description, setDescription] = useState("");
  const [skills, setSkills] = useState<string[]>([]);
  const [field, setField] = useState("");
  const [offers, setOffers] = useState<OfferCode[]>([]);
  const [visibility, setVisibility] = useState<Visibility>("targeted");
  const [groupId, setGroupId] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const mine = useApi(() => groups.mine(), []);
  const settings = useApi(() => missingpiece.settings(), []);
  const paid = settings.data?.paid_available ?? false;
  const toggle = (o: OfferCode) => setOffers(offers.includes(o) ? offers.filter((x) => x !== o) : [...offers, o]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!title.trim()) { setErr("Say in one line what is missing."); return; }
    if (!description.trim() && !skills.length) { setErr("Add a few details or at least one skill, so we can find the right people."); return; }
    setBusy(true); setErr(null);
    try {
      onDone(await missingpiece.create({ title: title.trim(), description: description.trim(), skills, field: field.trim(), offers, visibility, group_id: groupId || null }));
    } catch (ex) {
      setErr(errText(ex, "That did not post. Try again."));
      setBusy(false);
    }
  }
  return (
    <form className="mp-form" onSubmit={submit} aria-label="Post a missing piece" noValidate>
      <div className="field">
        <label htmlFor="mp-title">What is missing?</label>
        <input id="mp-title" name="title" value={title} maxLength={300} required onChange={(e) => setTitle(e.target.value)} placeholder="Our model diverges when the time step changes" aria-describedby="mp-title-h" />
        <span className="hint" id="mp-title-h">One line, one problem.</span>
      </div>
      <div className="field">
        <label htmlFor="mp-desc">Details</label>
        <textarea id="mp-desc" name="description" rows={6} value={description} maxLength={5000} onChange={(e) => setDescription(e.target.value)}
          placeholder="What you tried, where it stops, what a good answer looks like" aria-describedby="mp-desc-h" />
        <span className="hint" id="mp-desc-h">Leave out anything you cannot share yet. The people we ask will read this.</span>
      </div>
      <ListInput id="mp-skills" label="Skills that would help" hint="For example: Julia, stochastic PDEs" value={skills} onChange={setSkills} max={20} />
      <div className="mp-two">
        <div className="field"><label htmlFor="mp-field">Field (optional)</label>
          <input id="mp-field" value={field} maxLength={200} onChange={(e) => setField(e.target.value)} placeholder="Ecology" /></div>
        <div className="field"><label htmlFor="mp-group">For a group (optional)</label>
          <Select id="mp-group" value={groupId} onChange={setGroupId} options={[{ value: "", label: "Just me" }, ...ownGroups(mine.data ?? []).map((g) => ({ value: g.id, label: g.name }))]} /></div>
      </div>
      <fieldset className="field">
        <legend>Who can see it?</legend>
        <label className="mp-choice"><input type="radio" name="mp-vis" checked={visibility === "targeted"} onChange={() => setVisibility("targeted")} />
          <span><strong>Only the people we ask</strong><span className="small muted">We ask up to five people whose work fits. Nobody else sees your name or the problem. After three days without an offer we ask a few more.</span></span></label>
        <label className="mp-choice"><input type="radio" name="mp-vis" checked={visibility === "board"} onChange={() => setVisibility("board")} />
          <span><strong>Those people and the open board</strong><span className="small muted">Every member can read it and offer to help.</span></span></label>
      </fieldset>
      <fieldset className="field">
        <legend>What you offer (optional)</legend>
        {FREE_OFFERS.map((o) => <label key={o} className="check"><input type="checkbox" checked={offers.includes(o)} onChange={() => toggle(o)} /> {OFFER_LABELS[o]}</label>)}
        {paid && <label className="check"><input type="checkbox" checked={offers.includes("paid")} onChange={() => toggle("paid")} /> Payment</label>}
        <span className="hint">An offer is a promise between you two, not a contract.</span>
      </fieldset>
      {err && <p className="mp-err" role="alert">{err}</p>}
      <div className="mp-acts">
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Finding people…" : "Post and find people"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

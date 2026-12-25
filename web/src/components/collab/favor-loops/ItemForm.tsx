"use client";
// Add or edit one offer or need.
import { useState } from "react";
import { SegmentedControl, Select } from "@/components/kit";
import { CATEGORIES, favorApi, type Item, type Kind } from "./api";
import { errorText } from "./words";

export function ItemForm({ item, onDone, onCancel }: { item?: Item; onDone: (saved: Item) => void; onCancel: () => void }) {
  const [kind, setKind] = useState<Kind>(item?.kind ?? "offer");
  const [category, setCategory] = useState(item?.category ?? "code_review");
  const [title, setTitle] = useState(item?.title ?? "");
  const [description, setDescription] = useState(item?.description ?? "");
  const [tags, setTags] = useState(item?.tags.join(", ") ?? "");
  const [hours, setHours] = useState(String(item?.hours ?? 1));
  const [remote, setRemote] = useState(item?.remote_ok ?? true);
  const [region, setRegion] = useState(item?.region ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const n = Number(hours);
    if (!title.trim()) return setError("Give it a short title.");
    if (!(n > 0 && n <= 200)) return setError("Hours must be a number between 0 and 200.");
    if (!remote && !region.trim()) return setError("Say where you can meet, or allow remote help.");
    const body = { category, title: title.trim(), description: description.trim(), hours: n, remote_ok: remote, region: region.trim(),
      tags: tags.split(",").map((t) => t.trim()).filter(Boolean).slice(0, 12) };
    setBusy(true);
    setError("");
    try {
      onDone(item ? await favorApi.edit(item.id, body) : await favorApi.add({ kind, ...body }));
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  };

  return (
    <form className="card stack" aria-label={item ? "Edit listing" : "New listing"} onSubmit={submit} noValidate>
      {!item && (
        <SegmentedControl label="Is this something you offer or need?" value={kind} onChange={(v) => setKind(v as Kind)}
          options={[{ value: "offer", label: "I can offer" }, { value: "need", label: "I need" }]} />
      )}
      <div className="field">
        <label htmlFor="fl-category">Kind of help</label>
        <Select id="fl-category" value={category} onChange={setCategory} options={[...CATEGORIES]} />
      </div>
      <div className="field">
        <label htmlFor="fl-title">Title</label>
        <input id="fl-title" value={title} maxLength={300} required onChange={(e) => setTitle(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="fl-desc">Details (optional)</label>
        <textarea id="fl-desc" rows={3} maxLength={3000} value={description} aria-describedby="fl-desc-hint" onChange={(e) => setDescription(e.target.value)} />
        <span className="hint" id="fl-desc-hint">People in a proposed loop with you can read this. Your name is shown only once everyone accepts.</span>
      </div>
      <div className="field">
        <label htmlFor="fl-tags">Keywords, separated by commas (optional)</label>
        <input id="fl-tags" value={tags} aria-describedby="fl-tags-hint" onChange={(e) => setTags(e.target.value)} />
        <span className="hint" id="fl-tags-hint">Shared keywords help find the right match, for example: python, statistics.</span>
      </div>
      <div className="field">
        <label htmlFor="fl-hours">About how many hours</label>
        <input id="fl-hours" type="number" inputMode="decimal" min={0.5} max={200} step={0.5} value={hours} onChange={(e) => setHours(e.target.value)} />
      </div>
      <label className="check"><input type="checkbox" checked={remote} onChange={(e) => setRemote(e.target.checked)} /> Remote help is fine</label>
      <div className="field">
        <label htmlFor="fl-region">{remote ? "City or region (optional)" : "City or region where you can meet"}</label>
        <input id="fl-region" value={region} maxLength={64} onChange={(e) => setRegion(e.target.value)} />
      </div>
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? "Saving…" : item ? "Save changes" : "Add listing"}</button>
        <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

"use client";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { tickles, type TickleKind, type TickleVisibility } from "@/lib/api/tickles";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState, PageHeader } from "@/components/ui";
import { GroupPicker, PreviewTag } from "@/components/FeatureScreen";
import { BottomSheet, SegmentedControl } from "@/components/kit";
import { Select } from "@/components/kit/Select";
import { useAction } from "@/components/settleit/parts";
import { KINDS } from "./parts";

function TickleCreate({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const [groupId, setGroupId] = useState("");
  const [title, setTitle] = useState("");
  const [premise, setPremise] = useState("");
  const [kind, setKind] = useState<TickleKind>("hypothetical");
  const [visibility, setVisibility] = useState<TickleVisibility>("private");
  const { run, busy, problem } = useAction(() => {});
  async function submit(e: FormEvent) {
    e.preventDefault();
    await run(async () => {
      const t = await tickles.create({ group_id: groupId, title: title.trim(), premise: premise.trim(), kind, visibility });
      router.push(`/tickles/${encodeURIComponent(t.id)}`);
    });
  }
  return (
    <BottomSheet open={open} onClose={onClose} title="Start a tickle">
      <form className="stack" onSubmit={(e) => void submit(e)} aria-label="New tickle">
        <GroupPicker value={groupId} onChange={setGroupId} />
        <div className="field"><label htmlFor="tk-title">Title</label><input id="tk-title" required minLength={3} maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="What if the Moon had oceans?" /></div>
        <div className="field"><label htmlFor="tk-premise">Premise (optional)</label><textarea id="tk-premise" rows={3} maxLength={5000} value={premise} onChange={(e) => setPremise(e.target.value)} /></div>
        <div className="field"><label htmlFor="tk-kind">Kind</label>
          <Select id="tk-kind" value={kind} onChange={(v) => setKind(v as TickleKind)} options={Object.entries(KINDS).map(([value, label]) => ({ value, label }))} /></div>
        <div className="field"><span aria-hidden="true" className="fx-label">Who can see it</span>
          <SegmentedControl label="Who can see it" value={visibility} onChange={(v) => setVisibility(v as TickleVisibility)}
            options={[{ value: "private", label: "My group" }, { value: "public", label: "Everyone signed in" }]} />
          <span className="hint">{visibility === "public" ? "Anyone signed in can read and propose; only the group votes." : "Only the group can read, propose and vote."}</span></div>
        {problem}
        <div><button className="btn btn-primary" type="submit" disabled={busy || !groupId || title.trim().length < 3}>{busy ? "Creating…" : "Create tickle"}</button></div>
      </form>
    </BottomSheet>
  );
}

export function TickleList() {
  const [limit, setLimit] = useState(30);
  const [creating, setCreating] = useState(false);
  const state = useApi(() => tickles.list({ limit }), [limit]);
  return (
    <>
    <PageHeader title="Tickles" subtitle="Hypothetical questions, world-building and “is sci-fi becoming real?”. Your group votes proposals into the canon."
      actions={<><PreviewTag /><button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>Start a tickle</button></>} />
    <div className="stack">
      <TickleCreate open={creating} onClose={() => setCreating(false)} />
      <section aria-label="All tickles" className="stack">
        <Async state={state} empty={(d) => !d.items.length} emptyState={<EmptyState k="imagine" text="No tickles yet. Start one for your group." />}>
          {(d) => (
            <>
              <ul className="stack" style={{ listStyle: "none", padding: 0 }}>
                {d.items.map((t) => (
                  <li key={t.id} className="card stack">
                    <Link href={`/tickles/${encodeURIComponent(t.id)}`}><strong>{t.title}</strong></Link>
                    {t.premise && <p className="muted">{t.premise.length > 160 ? `${t.premise.slice(0, 160)}…` : t.premise}</p>}
                    <div className="row"><span className="tag">{KINDS[t.kind]}</span><span className="tag">{t.visibility === "public" ? "Public" : "Group only"}</span>
                      {t.status === "archived" && <span className="tag">Archived</span>}</div>
                  </li>
                ))}
              </ul>
              {d.items.length === limit && limit < 200 && <button type="button" className="btn" onClick={() => setLimit(limit + 30)}>Show more</button>}
            </>
          )}
        </Async>
      </section>
    </div>
    </>
  );
}

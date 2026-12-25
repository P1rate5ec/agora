"use client";
// Staff (admins): the fine-tuning labs, their experts (found by name) and how many projects each takes at once.
import { useId, useState, type FormEvent } from "react";
import type { Lab } from "@/lib/api/ftlabs";
import { search, canSearch, type SearchResult } from "@/lib/api/search";
import { staffQueues } from "@/lib/api/staffQueues";
import { Dialog, toast } from "@/components/kit";
import { StaffStepUp } from "@/components/StaffStepUp";
import { refusalOf, StaffAction, staffErrorText, StaffPanel, StaffRow, StaffRows, useStaffList } from "../staffKit";

function AddExpert({ lab, onDone }: { lab: Lab; onDone: () => void }) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [title, setTitle] = useState("Expert");
  const [found, setFound] = useState<SearchResult[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [stepUp, setStepUp] = useState(false);
  async function guard(fn: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setErr(null);
    try { await fn(); } catch (e) {
      if (refusalOf(e) === "step_up") setStepUp(true);
      else setErr(staffErrorText(e));
    } finally { setBusy(false); }
  }
  function look(e: FormEvent) {
    e.preventDefault();
    if (!canSearch(q)) { setErr("Type at least three letters of the name."); return; }
    void guard(async () => {
      const r = await search.query(q.trim(), "people", 10);
      if (r.unavailable.people) throw new Error(r.unavailable.people);
      const there = new Set(lab.staff.map((s) => s.user_id));
      setFound(r.results.filter((p) => p.type === "people" && !there.has(p.id)));
    });
  }
  const add = (p: SearchResult) => void guard(async () => {
    await staffQueues.addLabStaff(lab.id, p.id, title.trim() || "Expert");
    setOpen(false);
    toast({ message: `${p.title} joined ${lab.name}.`, tone: "success" });
    onDone();
  });
  return (
    <>
      <button type="button" className="btn btn-sm" aria-label={`Add expert to ${lab.name}`} onClick={() => { setQ(""); setFound(null); setErr(null); setStepUp(false); setOpen(true); }}>Add expert</button>
      <Dialog open={open} onClose={() => { if (!busy) setOpen(false); }} title={`Add an expert to ${lab.name}?`}>
        <form className="stack" onSubmit={look}>
          <p className="flush">Experts read and run the projects groups bring to this lab. They also need the lab role on their account.</p>
          <div className="field"><label htmlFor={`${id}-t`}>Title</label><input id={`${id}-t`} type="text" maxLength={80} value={title} onChange={(e) => setTitle(e.target.value)} /></div>
          <div className="field"><label htmlFor={`${id}-q`}>Name</label><input id={`${id}-q`} type="search" autoComplete="off" maxLength={100} value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <div><button className="btn btn-sm" disabled={busy}>{busy ? "Working…" : "Search"}</button></div>
        </form>
        {stepUp && <StaffStepUp />}
        {err && <p role="alert" className="alert alert-error">{err}</p>}
        {found && (found.length === 0 ? <p role="status" className="muted">Nobody found by that name.</p> : (
          <StaffRows label="People found">
            {found.map((p) => <StaffRow key={p.id} label={p.title} title={<strong>{p.title}</strong>} meta={p.snippet} actions={<button type="button" className="btn btn-sm btn-primary" disabled={busy} aria-label={`Add ${p.title}`} onClick={() => add(p)}>Add</button>} />)}
          </StaffRows>
        ))}
      </Dialog>
    </>
  );
}

const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

export function LabQueue() {
  const q = useStaffList(staffQueues.labs);
  const capacity = { name: "capacity", label: "Projects at once", type: "number" as const, min: 1, max: 1000, required: true };
  return (
    <StaffPanel title="Fine-tuning labs" role="admin" state={q} isEmpty={(d) => d.length === 0} empty="No lab yet."
      actions={<StaffAction label="New lab" title="Open a lab?" confirm="Open lab" effect={<p>Groups can ask this lab for help as soon as it exists. Add its experts next.</p>}
        fields={[{ name: "name", label: "Name", required: true, maxLength: 160 }, { name: "field", label: "Field", required: true, maxLength: 80 }, { name: "description", label: "What it is good at", maxLength: 500 }, { ...capacity, initial: "3" }]}
        run={async (v) => { await staffQueues.createLab({ name: v.name!, field: v.field!, capacity: Math.round(Number(v.capacity)), description: v.description ?? "" }); return "The lab is open."; }} onDone={q.reload} />}>
      {(d) => (
        <StaffRows label="Fine-tuning labs">
          {d.map((l) => (
            <StaffRow key={l.id} label={l.name} title={<strong>{l.name}</strong>} meta={<>{l.field} · {plural(l.staff.length, "expert")} · {l.free_places} of {plural(l.capacity, "place")} free</>}
              actions={<>
                <AddExpert lab={l} onDone={q.reload} />
                <StaffAction label="Edit" name={`Edit ${l.name}`} title={`Edit ${l.name}?`} confirm="Save" effect={<p>Fewer places do not end projects that already run.</p>}
                  fields={[{ name: "description", label: "What it is good at", initial: l.description, maxLength: 500 }, { ...capacity, initial: String(l.capacity) }]}
                  run={async (v) => { await staffQueues.updateLab(l.id, { capacity: Math.round(Number(v.capacity)), description: v.description ?? "" }); return "Saved."; }} onDone={q.reload} />
              </>}>
              {l.staff.length > 0 && (
                <StaffRows label={`Experts of ${l.name}`}>
                  {l.staff.map((s, i) => (
                    <StaffRow key={s.user_id ?? i} label={s.name} title={s.name} meta={s.title}
                      actions={s.user_id && <StaffAction danger label="Remove" name={`Remove ${s.name} from ${l.name}`} title={`Remove ${s.name}?`} confirm="Remove"
                        effect={<p>They can no longer read or run this lab&rsquo;s projects.</p>} run={async () => { await staffQueues.removeLabStaff(l.id, s.user_id!); return "Removed."; }} onDone={q.reload} />} />
                  ))}
                </StaffRows>
              )}
            </StaffRow>
          ))}
        </StaffRows>
      )}
    </StaffPanel>
  );
}

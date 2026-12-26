"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { groups as groupsApi } from "@/lib/api/groups";
import { houseExam, type ExamSummary } from "@/lib/api/houseExam";
import { useApi } from "@/lib/useApi";
import { PreviewTag } from "@/components/FeatureScreen";
import { Async, EmptyState, PageHeader } from "@/components/ui";
import { BottomSheet, Select, StateTag } from "@/components/kit";
import { plural, useAct } from "./parts";

function status(x: ExamSummary): string {
  if (x.runs.needs_grading) return "Answers wait for marks";
  if (x.questions.draft) return `${plural(x.questions.draft, "draft")} to review`;
  if (x.runs.open) return "A model is taking it now";
  if (!x.questions.approved) return "Needs questions";
  if (x.runs.done >= 2) return "Ready to compare";
  return "Ready to run";
}

function NewExam({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const mine = useApi(() => groupsApi.mine(), []);
  const [chosen, setGroup] = useState("");
  const [store, setStore] = useState<"local" | "group_server">("local");
  const { busy, act, error } = useAct();
  const options = (mine.data ?? []).filter((g) => g.status !== "archived").map((g) => ({ value: g.id, label: g.name }));
  const group = chosen || options[0]?.value || "";
  const where = useApi(() => (group ? houseExam.storage(group) : Promise.resolve({ local: true, group_server: false })), [group]);
  async function submit(ev: FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const title = String(new FormData(ev.currentTarget).get("title") ?? "").trim();
    const x = await act(() => houseExam.create(group, title, where.data?.group_server ? store : "local"));
    if (x) router.push(`/house-exam/${encodeURIComponent(x.id)}`);
  }
  return (
    <Async state={mine} skeleton="field">
      {() => options.length === 0 ? (
        <EmptyState k="group" title="You need a group first" text="An exam belongs to a group, because its members write and approve the questions together."
          actions={[{ label: "Go to your groups", href: "/chats" }]} />
      ) : (
        <form className="stack" onSubmit={submit} aria-label="New exam">
          {error}
          <div className="field"><label htmlFor="he-group">Group</label><Select id="he-group" value={group} onChange={setGroup} options={options} />
            <span className="small muted">Everyone in this group can read the questions and the results.</span></div>
          <div className="field"><label htmlFor="he-title">Name of the exam</label><input id="he-title" name="title" type="text" required maxLength={200} placeholder="Our lab methods, 2026" /></div>
          {where.data?.group_server && (
            <div className="field"><label htmlFor="he-store">Where the questions are kept</label>
              <Select id="he-store" value={store} onChange={(v) => setStore(v as "local" | "group_server")} options={[{ value: "local", label: "On Agora, encrypted" }, { value: "group_server", label: "On your group's own server, encrypted" }]} /></div>
          )}
          <div className="row"><button className="btn btn-primary" disabled={busy}>{busy ? "Creating…" : "Create exam"}</button>
            <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button></div>
        </form>
      )}
    </Async>
  );
}

export function ExamList() {
  const list = useApi(() => houseExam.list(), []);
  const [open, setOpen] = useState(false);
  const add = <button type="button" className="btn btn-primary" onClick={() => setOpen(true)}>New exam</button>;
  return (
    <>
    <PageHeader title="House Exam" subtitle="Test AI models on your own questions, not on someone else's benchmark."
      actions={<><PreviewTag />{list.data?.length ? add : null}</>} />
    <div className="stack">
      <Async state={list}>
        {(rows) => rows.length === 0 ? (
          <EmptyState k="verify" title="No exam yet" text="Write a few questions you already know the answer to, let the model you use now take them, then a new one.">{add}</EmptyState>
        ) : (
            <ul className="ait-list" aria-label="Exams of your groups">
              {rows.map((x) => (
                <li key={x.id} className="card">
                  <div className="spread">
                    <div>
                      <h2 className="kit-card-title"><Link href={`/house-exam/${encodeURIComponent(x.id)}`}>{x.title}</Link></h2>
                      <p className="small muted">{x.group_name} · {plural(x.questions.approved, "question")} · {plural(x.runs.done, "finished run")}{x.current_model ? ` · you use: ${x.current_model}` : ""}</p>
                    </div>
                    <StateTag tone={x.runs.needs_grading || x.questions.draft ? "turn" : "quiet"}>{status(x)}</StateTag>
                  </div>
                </li>
              ))}
            </ul>
        )}
      </Async>
      <BottomSheet open={open} onClose={() => setOpen(false)} title="New exam"><NewExam onClose={() => setOpen(false)} /></BottomSheet>
    </div>
    </>
  );
}

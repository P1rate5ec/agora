"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { groups } from "@/lib/api";
import { LICENSES, publishing, type ManuscriptRow } from "@/lib/api/publishing";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState, timeAgo } from "@/components/ui";
import { BottomSheet, Chips, SegmentedControl, Select, StateTag } from "@/components/kit";
import { Problem, useAct } from "./parts";
import { STATUS } from "./words";

/** What each row waits for, in a few words. */
function turn(m: ManuscriptRow): string {
  if (m.needs_my_confirmation) return "Waiting for you to confirm";
  if (m.status === "ready") return m.confirmed < m.authors.length ? `${m.confirmed} of ${m.authors.length} authors confirmed` : "Ready to post";
  if (m.status === "draft") return m.version ? `Version ${m.version}` : "No text yet";
  if (m.status === "under_review") return `Review round ${m.round}`;
  return `Version ${m.version}`;
}

function NewManuscript({ open, onClose }: { open: boolean; onClose: () => void }) {
  const router = useRouter();
  const mine = useApi(() => groups.mine(), []);
  const { busy, error, run } = useAct();
  const [group, setGroup] = useState("");
  const [title, setTitle] = useState("");
  const [format, setFormat] = useState("markdown");
  const [license, setLicense] = useState(LICENSES[0]!.value);
  const chosen = group || (mine.data?.length === 1 ? String(mine.data[0]!.id) : "");
  const submit = (ev: FormEvent) => {
    ev.preventDefault();
    void run(async () => {
      const m = await publishing.create({ group_id: chosen, title: title.trim(), format, license });
      router.push(`/publishing/${encodeURIComponent(m.id)}`);
    });
  };
  const none = mine.data?.length === 0;
  return (
    <BottomSheet open={open} onClose={onClose} title="New manuscript" description="Everyone in the group can read and edit it. Nobody else sees it until you post it."
      footer={none ? undefined : <button className="btn btn-primary" form="pub-new" disabled={busy || !chosen || !title.trim()}>{busy ? "Creating…" : "Create"}</button>}>
      {none ? <EmptyState compact k="group" title="You need a group first" text="Manuscripts belong to a group, even if you are its only member." actions={[{ label: "Go to chats and groups", href: "/chats" }]} /> : (
        <form id="pub-new" className="stack" onSubmit={submit}>
          <div className="field"><label htmlFor="pub-title">Working title</label>
            <input id="pub-title" value={title} maxLength={300} required onChange={(ev) => setTitle(ev.target.value)} /></div>
          <div className="field"><label htmlFor="pub-group">Group</label>
            <Select id="pub-group" value={chosen} onChange={setGroup} options={[{ value: "", label: mine.loading ? "Loading…" : "Choose a group", disabled: true }, ...(mine.data ?? []).map((g) => ({ value: String(g.id), label: g.name }))]} /></div>
          <div className="field"><span className="pub-label">Written in</span>
            <SegmentedControl label="Written in" value={format} onChange={setFormat} options={[{ value: "markdown", label: "Plain text" }, { value: "latex", label: "LaTeX" }]} />
            <p className="hint">Plain text can use Markdown: # for headings, * for emphasis.</p></div>
          <div className="field"><label htmlFor="pub-license">Licence once it is public</label>
            <Select id="pub-license" value={license} onChange={setLicense} options={LICENSES} />
            <p className="hint">You can change it until you post.</p></div>
          <Problem text={error ?? mine.error} />
        </form>
      )}
    </BottomSheet>
  );
}

export function ManuscriptList() {
  const state = useApi(() => publishing.list(), []);
  const [group, setGroup] = useState("all");
  const [creating, setCreating] = useState(false);
  return (
    <>
      <div className="spread" style={{ marginBottom: 16 }}>
        <p className="muted" style={{ margin: 0 }}>Write with your group, post in public, and get open reviews.</p>
        <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>New manuscript</button>
      </div>
      <NewManuscript open={creating} onClose={() => setCreating(false)} />
      <Async state={state}>
        {(rows) => {
          if (!rows.length) return <EmptyState k="write" title="No manuscripts yet" text="Start one for any group you are in. It stays private to the group until its authors post it." />;
          const names = [...new Map(rows.map((r) => [r.group_id, r.group_name])).entries()];
          const shown = group === "all" ? rows : rows.filter((r) => r.group_id === group);
          return (
            <div className="stack">
              {names.length > 1 && <Chips label="Group" value={group} onChange={setGroup} items={[{ id: "all", label: "All groups" }, ...names.map(([id, label]) => ({ id, label }))]} />}
              <ul className="pub-card-list" aria-label="Manuscripts">
                {shown.map((m) => (
                  <li key={m.id} className="card">
                    <div className="spread">
                      <h2 className="pub-h"><Link href={`/publishing/${encodeURIComponent(m.id)}`}>{m.title}</Link></h2>
                      <StateTag tone={m.needs_my_confirmation ? "turn" : "quiet"}>{STATUS[m.status]}</StateTag>
                    </div>
                    <p>{m.needs_my_confirmation ? <strong>{turn(m)}</strong> : turn(m)}</p>
                    <p className="small muted">{m.group_name || "Another group"}{m.authors.length ? ` · ${m.authors.join(", ")}` : " · no authors listed yet"} · changed {timeAgo(m.updated_at)}</p>
                  </li>
                ))}
              </ul>
            </div>
          );
        }}
      </Async>
    </>
  );
}

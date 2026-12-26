"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { publishing, type BoardRole, type Journal, type PolicyKey } from "@/lib/api/publishing";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { SectionHeading, Select, TabPanel, Tabs } from "@/components/kit";
import { Doi, PeopleSearch, Problem, sentence, useAct } from "./parts";
import { BOARD, isUnwritten, POLICY, SUBMISSION } from "./words";
import { ReportContent } from "@/components/ReportContent";

type Props = { j: Journal; meId: string; reload: () => void };
const KEYS = Object.keys(POLICY) as PolicyKey[];

function BoardInvitation({ j, reload }: Props) {
  const { busy, error, run } = useAct();
  return (
    <section className="card stack pub-now" aria-label="Your invitation">
      <SectionHeading glyph="point">You are invited to the board</SectionHeading>
      <p>As <strong>{BOARD[j.my_invitation!].toLowerCase()}</strong>. {j.my_invitation === "editor_in_chief" ? "You look after the rules, decide on papers and publish them." : j.my_invitation === "handling_editor" ? "You decide on papers, with written reasons." : "You help choose papers and stand behind the journal with your name."} Your name is shown on the journal&rsquo;s page only if you say yes, and you can leave at any time.</p>
      <Problem text={error} />
      <div className="row"><button type="button" className="btn btn-primary" disabled={busy} onClick={() => run(async () => { await publishing.answerBoard(j.id, true); reload(); }, "Welcome to the board")}>Yes, I will serve</button>
        <button type="button" className="btn" disabled={busy} onClick={() => run(async () => { await publishing.answerBoard(j.id, false); reload(); }, "You said no")}>No, thank you</button></div>
    </section>
  );
}

function Rules({ j, reload }: Props) {
  const { busy, error, run } = useAct();
  const [editing, setEditing] = useState<PolicyKey | "about" | null>(null);
  const [text, setText] = useState("");
  const save = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => { await publishing.updateJournal(j.id, editing === "about" ? { description: text.trim() } : { policies: { [editing!]: text.trim() } }); setEditing(null); reload(); }, "Saved");
  };
  const block = (key: PolicyKey | "about", label: string, hint: string, value: string) => (
    <section className="card stack" key={key} aria-label={label}>
      <SectionHeading action={j.can_edit && editing !== key ? <button type="button" className="btn btn-sm" onClick={() => { setEditing(key); setText(isUnwritten(value) ? "" : value); }}>{isUnwritten(value) ? "Write it" : "Edit"}<span className="sr-only">: {label}</span></button> : undefined}>{label}</SectionHeading>
      {editing === key ? (
        <form className="stack" onSubmit={save}>
          <div className="field"><label htmlFor="jr-text">{label}</label><textarea id="jr-text" rows={8} maxLength={key === "about" ? 5000 : 20000} value={text} autoFocus onChange={(e) => setText(e.target.value)} /><p className="hint">{hint}</p></div>
          <Problem text={error} />
          <div className="row"><button className="btn btn-primary btn-sm" disabled={busy || !text.trim()}>Save</button><button type="button" className="btn btn-sm btn-ghost" onClick={() => setEditing(null)}>Cancel</button></div>
        </form>
      ) : isUnwritten(value) ? <p className="muted">Not written yet.</p> : <p className="pub-plain">{value}</p>}
    </section>
  );
  return <div className="stack">{block("about", "About", "What this journal publishes and for whom.", j.description)}{KEYS.map((k) => block(k, POLICY[k].label, POLICY[k].hint, j.policies[k]))}</div>;
}

function Board({ j, meId, reload }: Props) {
  const router = useRouter();
  const { busy, error, run } = useAct();
  const [role, setRole] = useState<BoardRole>("board_member");
  const all = [...j.board, ...j.invited];
  const remove = (id: string, name: string) => <ConfirmButton label="Remove" question={`Remove ${name} from the board?`} yesLabel="Remove" onConfirm={async () => { await run(async () => { await publishing.removeBoard(j.id, id); reload(); }, `${name} was removed`); }} />;
  return (
    <div className="stack">
      <section className="card stack" aria-label="Editorial board">
        <SectionHeading glyph="multitude">Editorial board</SectionHeading>
        {all.length ? <ul className="pub-rows">{all.map((b) => <li key={b.user_id}><div className="pub-row-main"><strong>{b.accepted ? <Link href={`/profile/${encodeURIComponent(b.user_id)}`}>{b.display_name}</Link> : b.display_name}</strong><p className="small muted">{BOARD[b.role]}{b.accepted ? "" : " · has not answered yet"}</p></div>{j.is_admin && remove(b.user_id, b.display_name)}</li>)}</ul> : <p className="muted">Nobody yet.</p>}
        <Problem text={error} />
        {j.my_role && meId && <div><ConfirmButton label="Leave the board" question={`Leave the board of "${j.name}"? If too few people are left, the journal pauses.`} yesLabel="Leave" onConfirm={async () => { if (await run(() => publishing.removeBoard(j.id, meId), "You left the board")) router.push("/publishing?tab=journals"); }} /></div>}
      </section>
      {j.is_admin && (
        <section className="card stack" aria-label="Invite to the board">
          <SectionHeading>Invite to the board</SectionHeading>
          <p className="muted">They serve only after they say yes. Choose someone already listed to change their role.</p>
          <div className="field"><label htmlFor="jb-role">Role</label><Select id="jb-role" value={role} onChange={(v) => setRole(v as BoardRole)} options={Object.entries(BOARD).map(([value, label]) => ({ value, label }))} /></div>
          <PeopleSearch label="Person" busy={busy} choose={(p) => <button type="button" className="btn btn-sm" disabled={busy} onClick={() => run(async () => { await publishing.addBoard(j.id, p.id, role); reload(); }, `${p.name} was asked`)}>Ask<span className="sr-only"> {p.name}</span></button>} />
        </section>
      )}
    </div>
  );
}

function Papers({ j }: { j: Journal }) {
  const { busy, error, run } = useAct();
  const list = useApi(() => publishing.papers(j.id), [j.id]);
  const pool = useApi(() => (j.status === "active" ? publishing.candidates(j.id) : Promise.resolve([])), [j.id, j.status]);
  const order = ["selected", "accepted", "revise", "published", "rejected", "withdrawn"];
  return (
    <div className="stack">
      <section className="stack" aria-label="Papers here">
        <SectionHeading glyph="decide">Papers here</SectionHeading>
        <Async state={list} empty={(r) => !r.length} emptyState={<p className="muted">No paper has been sent or picked yet.</p>}>
          {(rows) => (
            <ul className="pub-card-list">
              {[...rows].sort((a, b) => order.indexOf(a.status) - order.indexOf(b.status)).map((s) => (
                <li key={s.id} className="card"><div className="spread"><h3 className="pub-h"><Link href={`/publishing/journals/${encodeURIComponent(j.id)}/papers/${encodeURIComponent(s.id)}`}>{s.manuscript_title}</Link></h3><span className={`tag${s.status === "selected" ? " tag-accent" : ""}`}>{SUBMISSION[s.status]}</span></div>
                  <p className="small muted">{s.origin === "author" ? "Sent by an author" : "Picked by an editor"}, {formatDay(s.created_at)}</p></li>
              ))}
            </ul>
          )}
        </Async>
      </section>
      {j.status === "active" && (
        <section className="stack" aria-label="Papers you could pick">
          <SectionHeading glyph="seek">Papers you could pick</SectionHeading>
          <p className="muted">Public, reviewed, and with no other journal right now. Picking one tells its authors; they can say no.</p>
          <Problem text={error} />
          <Async state={pool} empty={(r) => !r.length} emptyState={<p className="muted">None at the moment.</p>}>
            {(rows) => <ul className="pub-card-list">{rows.map((c) => <li key={c.id} className="card"><h3 className="pub-h">{c.title}</h3><p className="small muted">{c.authors.join(", ")} · <Doi doi={c.doi} isTest={c.is_test} /></p><p className="pub-plain">{c.abstract}</p>
              <div><button type="button" className="btn btn-sm" disabled={busy} onClick={() => run(async () => { await publishing.pick(j.id, c.id); list.reload(); pool.reload(); }, "The authors were told")}>Consider it<span className="sr-only">: {c.title}</span></button></div></li>)}</ul>}
          </Async>
        </section>
      )}
    </div>
  );
}

/** What still keeps the journal closed, and (admins) opening it. */
function Opening({ j, reload }: Props) {
  const { busy, error, run } = useAct();
  const [issn, setIssn] = useState("");
  if (j.status === "active" || !(j.my_role || j.is_admin)) return j.status === "paused" ? <p className="card" role="status">This journal is paused until its board and rules are complete again. Published articles stay.</p> : null;
  const other = j.activation_problems.filter((p) => !/ISSN/.test(p));
  return (
    <section className="card stack pub-now" aria-label="Before it can open">
      <SectionHeading glyph="point">{j.status === "paused" ? "Paused" : "Before it can open"}</SectionHeading>
      {j.activation_problems.length ? <ul>{j.activation_problems.map((p) => <li key={p}>{sentence(p.replace("COPE-style policies still placeholders", "not every rule is written yet").replace("ISSN is a placeholder", "it needs an ISSN, the number libraries use for a journal").replace(/ \(real.*\)$/, " who said yes"))}</li>)}</ul> : <p>Everything is in place.</p>}
      {!j.is_admin ? <p className="muted">Agora staff open it once this list is empty.</p> : (
        <form className="stack" onSubmit={(e) => { e.preventDefault(); void run(async () => { await publishing.activate(j.id, issn.trim()); reload(); }, "The journal is open"); }}>
          {j.issn_is_placeholder && <div className="field"><label htmlFor="j-issn">ISSN</label><input id="j-issn" value={issn} maxLength={9} placeholder="1234-5678" onChange={(e) => setIssn(e.target.value)} /><p className="hint">From the national ISSN centre. Agora checks the form, not who it belongs to.</p></div>}
          <Problem text={error} />
          <div><button className="btn btn-primary" disabled={busy || other.length > 0 || (j.issn_is_placeholder && !issn.trim())}>Open the journal</button></div>
        </form>
      )}
    </section>
  );
}

export function JournalPage(p: Props) {
  const { j } = p;
  const [tab, setTab] = useState(j.my_role ? "papers" : j.status === "setup" ? "rules" : "articles");
  return (
    <div className="stack">
      <p className="muted" style={{ margin: 0 }}>{j.field}{j.issn_is_placeholder ? "" : ` · ISSN ${j.issn}`}{j.my_role ? ` · you are ${BOARD[j.my_role].toLowerCase()}` : ""}</p>
      {j.description && <p className="pub-plain">{j.description}</p>}
      <div><ReportContent surface="publishing:journal" id={j.id} what="this journal" /></div>
      {j.my_invitation && <BoardInvitation {...p} />}
      <Opening {...p} />
      <Tabs base="jn" label="Journal" value={tab} onChange={setTab} items={[...(j.my_role ? [{ id: "papers", label: "Editors" }] : []), { id: "articles", label: "Articles" }, { id: "rules", label: "Rules" }, { id: "board", label: "Board" }]} />
      <TabPanel base="jn" id={tab}>
        {tab === "papers" && <Papers j={j} />}
        {tab === "articles" && (j.articles.length ? (
          <ul className="pub-card-list" aria-label="Articles">{j.articles.map((a) => <li key={a.id} className="card"><h3 className="pub-h"><Link href={`/paper/${encodeURIComponent(a.manuscript_id)}`}>{a.manuscript_title}</Link></h3><p className="small muted">{a.authors.join(", ")}{a.published_at ? ` · ${formatDay(a.published_at)}` : ""}{a.doi && <> · <Doi doi={a.doi} isTest={a.is_test} /></>}</p><p className="pub-plain">{a.abstract}</p></li>)}</ul>
        ) : <EmptyState k="edition" title="Nothing published yet" text="Articles appear here once the editors accept a paper and all its authors agree." />)}
        {tab === "rules" && <Rules {...p} />}
        {tab === "board" && <Board {...p} />}
      </TabPanel>
      <p className="notice" role="note">{j.statement}</p>
    </div>
  );
}

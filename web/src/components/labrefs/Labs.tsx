"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { labrefs, type Inquiry } from "@/lib/api/labrefs";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { BottomSheet, CardTitle, SectionHeading } from "@/components/kit";
import { PlainList, Said } from "@/components/paperrooms/parts";
import { useAct } from "@/components/paperrooms/useAct";

const labHref = (id: string) => `/references/labs/${encodeURIComponent(id)}`;

/** Find a lab to ask about, and what I asked so far. */
export function AskTab() {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => { const t = setTimeout(() => setQ(text.trim()), 300); return () => clearTimeout(t); }, [text]);
  const labs = useApi(() => labrefs.labs(q), [q]);
  const [adding, setAdding] = useState(false);
  return (
    <div className="stack pr-gap">
      <MyInquiries />
      <section className="stack" aria-labelledby="labs-h">
        <SectionHeading id="labs-h" glyph="study" action={<button type="button" className="btn btn-sm" onClick={() => setAdding(true)}>Add a lab</button>}>Labs</SectionHeading>
        <div className="field"><label htmlFor="lab-q">Find a lab</label><input id="lab-q" type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="Name or institution" maxLength={200} /></div>
        <Async state={labs} empty={(d) => d.length === 0}
          emptyState={<EmptyState compact k="seek" title={q ? "No lab by that name" : "No labs yet"} text="Add the lab, and people who worked there can sign up." actions={[{ label: "Add a lab", onClick: () => setAdding(true) }]} />}>
          {(rows) => (
            <PlainList label="Labs">
              {rows.map((l) => (
                <li key={l.id} className="card">
                  <CardTitle><Link href={labHref(l.id)}>{l.name}</Link></CardTitle>
                  <p className="small muted">{[l.institution || l.institution_domain, l.open_for_questions ? "Open for questions" : "Not enough people yet"].filter(Boolean).join(" · ")}</p>
                </li>
              ))}
            </PlainList>
          )}
        </Async>
      </section>
      <BottomSheet open={adding} onClose={() => setAdding(false)} title="Add a lab" description="One page per lab. If it exists already, you will go there."><AddLab /></BottomSheet>
    </div>
  );
}

function AddLab() {
  const router = useRouter();
  const act = useAct();
  return (
    <form className="stack" aria-label="Add a lab" onSubmit={(e) => {
      e.preventDefault();
      const fd = new FormData(e.currentTarget);
      const s = (k: string) => String(fd.get(k) ?? "").trim();
      void act.run(async () => {
        const lab = await labrefs.addLab({ name: s("name"), pi_orcid: s("orcid"), institution: s("institution"), institution_domain: s("domain") });
        router.push(labHref(lab.id));
      });
    }}>
      <div className="field"><label htmlFor="al-name">Lab name</label><input id="al-name" name="name" required maxLength={200} /></div>
      <div className="field"><label htmlFor="al-inst">Institution</label><input id="al-inst" name="institution" required maxLength={200} /></div>
      <div className="field"><label htmlFor="al-orcid">ORCID iD of the head of the lab</label><input id="al-orcid" name="orcid" required maxLength={64} placeholder="0000-0000-0000-0000" aria-describedby="al-oh" />
        <span id="al-oh" className="hint">Used to check who worked there. We never show it.</span></div>
      <div className="field"><label htmlFor="al-dom">Institution&rsquo;s website (optional)</label><input id="al-dom" name="domain" maxLength={200} placeholder="university.edu" /></div>
      <Said err={act.err} />
      <div><button className="btn btn-primary" disabled={act.busy}>{act.busy ? "Adding…" : "Add the lab"}</button></div>
    </form>
  );
}

function MyInquiries() {
  const state = useApi(() => labrefs.inquiries(), []);
  if (state.data?.length === 0) return null;
  return (
    <section className="stack" aria-labelledby="inq-h">
      <SectionHeading id="inq-h" glyph="question">What I asked</SectionHeading>
      <Async state={state} skeletonCount={1}>{(rows) => <PlainList label="Labs I asked about">{rows.map((i) => <InquiryCard key={i.id} i={i} reload={state.reload} />)}</PlainList>}</Async>
    </section>
  );
}

function InquiryCard({ i, reload }: { i: Inquiry; reload: () => void }) {
  const act = useAct();
  const open = i.status === "open";
  return (
    <li className="card stack">
      <div className="spread"><CardTitle>{i.lab_name}</CardTitle>{!open && <span className="tag">Ended</span>}</div>
      {i.threads.length === 0 ? <p className="muted">{open ? "Nobody has answered yet. Answers are passed on after a delay, to protect the people who give them." : "Nobody answered."}</p> : (
        <ul className="pr-people" aria-label={`People who answered about ${i.lab_name}`}>
          {i.threads.map((t) => <li key={t.id}><Link href={`/references/conversations/${encodeURIComponent(t.id)}`}>{t.name}</Link> <span className="small muted">{t.answered ? "answered" : "will answer"}{t.status === "closed" ? " · ended" : ""}</span></li>)}
        </ul>
      )}
      <p className="small muted">You appear as {i.your_name}{open ? ` · open until ${formatDay(`${i.ends_on}T12:00:00`)}` : ""}</p>
      {open && <div><ConfirmButton label="Stop asking" question="End this and all its conversations? You can ask about this lab again after 90 days." yesLabel="Stop asking" onConfirm={() => act.run(() => labrefs.closeInquiry(i.id)).then((yes) => { if (yes) reload(); })} /></div>}
      <Said err={act.err} />
    </li>
  );
}

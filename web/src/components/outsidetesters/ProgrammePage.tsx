"use client";
// One programme for its owner, a tester, the arbiter or a visitor: what happens now, then tabs with their own part.
import { useRouter } from "next/navigation";
import { useState } from "react";
import { outsideTesters, type ProgrammeDetail } from "@/lib/api/outsidetesters";
import { useApi } from "@/lib/useApi";
import { ConfirmButton } from "@/components/Confirm";
import { Async, PageHeader } from "@/components/ui";
import { BottomSheet, Tabs, TabPanel } from "@/components/kit";
import { Check, ErrorLine, NowCard, SendForm, useAct } from "@/components/trust/parts";
import css from "@/components/trust/trust.module.css";
import { WriteFinding } from "./FindingForms";
import { Findings } from "./Findings";
import { NameArbiter, SystemUpload, Testers } from "./OwnerParts";
import { PublicPart, Terms } from "./Overview";
import { PracticeNote, Room } from "./Room";
import { nowText, statusLine } from "./words";
import { ReportContent } from "@/components/ReportContent";

const HOME = "/outside-testers";
const BACK = { href: HOME, label: "Outside Testers" };

export function ProgrammePage({ id }: { id: string }) {
  const state = useApi(() => outsideTesters.get(id), [id]);
  if (!state.data) return <><PageHeader title="Programme" back={BACK} /><Async state={state} skeleton="card" skeletonCount={2}>{() => null}</Async></>;
  return <View p={state.data} onChange={state.setData} reload={state.reload} />;
}

type Props = { p: ProgrammeDetail; onChange: (p: ProgrammeDetail) => void; reload: () => void };
function View({ p, onChange, reload }: Props) {
  const can = (a: ProgrammeDetail["can"][number]) => p.can.includes(a);
  const member = p.your_role === "tester" && !["withdrawn"].includes(p.enrollment?.status ?? "");
  const tabs = [{ id: "about", label: "Overview" },
    ...(can("open_room") || (can("submit_finding") && p.status === "open") ? [{ id: "room", label: "Room" }] : []),
    ...(p.your_role === "owner" || member || can("arbitrate") ? [{ id: "findings", label: p.your_role === "arbiter" ? "Decide" : "Findings" }] : []),
    ...(can("vet") ? [{ id: "testers", label: "Testers" }] : [])];
  const [picked, setPicked] = useState("about");
  const tab = tabs.some((t) => t.id === picked) ? picked : "about";
  const [writing, setWriting] = useState(false);
  const [round, setRound] = useState(0);
  return (
    <>
      <PageHeader title={p.title} subtitle={[p.owner_group_name ?? "A group", p.model_label, statusLine(p)].join(" · ")} topBarTitle="Programme" showTitleOnPhone showSubtitleOnPhone back={BACK}
        actions={can("submit_finding") ? <button type="button" className={`btn btn-primary ${css.headAction}`} onClick={() => setWriting(true)}>Report a finding</button> : undefined} />
      {tabs.length > 1 && <Tabs label="Parts of this programme" base="ot" value={tab} onChange={setPicked} items={tabs} />}
      <TabPanel base="ot" id={tab}>
        {tab === "about" && <About p={p} onChange={onChange} reload={reload} go={setPicked} />}
        {tab === "room" && <Room programme={p} reload={reload} onWrite={() => setWriting(true)} />}
        {tab === "findings" && <Findings key={round} programme={p} reload={reload} />}
        {tab === "testers" && <Testers programme={p} />}
        <div className="row"><ReportContent surface="outsidetesters:programme" id={p.id} what="this programme" /></div>
      </TabPanel>
      <BottomSheet open={writing} onClose={() => setWriting(false)} title="Report a finding" size="full" width={640}>
        <WriteFinding programme={p} onSent={() => { setWriting(false); setRound((n) => n + 1); setPicked("findings"); }} />
      </BottomSheet>
    </>
  );
}

function About({ p, onChange, reload, go }: Props & { go: (tab: string) => void }) {
  const router = useRouter();
  const act = useAct();
  const can = (a: ProgrammeDetail["can"][number]) => p.can.includes(a);
  const now = nowText(p);
  const needsArbiter = can("replace_arbiter") && !["nominated", "accepted"].includes(p.arbiter_status);
  const needsSystem = can("set_target") && !p.target_ready && !needsArbiter;
  const [open, setOpen] = useState<null | "system" | "arbiter">(null);
  const answer = (yes: boolean) => async () => { if (await act.run(() => outsideTesters.answerNomination(p.id, yes), yes ? "You are the arbiter" : "You said no")) { if (yes) reload(); else router.push(HOME); } };
  return (
    <div className={css.sections}>
      <NowCard title={now.title}>
        <p>{now.text}</p>
        {p.enrollment?.note && <p className={css.text}>{p.enrollment.note}</p>}
        {p.room === "practice" && p.your_role !== "arbiter" && p.status !== "closed" && <PracticeNote />}
        {needsArbiter && <NameArbiter programme={p} onChange={onChange} />}
        {needsSystem && <SystemUpload programme={p} onChange={onChange} />}
        {can("answer_nomination") && <div className="row">
          <ConfirmButton label="Accept" question="Accept? You confirm that you have no tie to the owner." yesLabel="Accept" danger={false} className="btn-primary" onConfirm={answer(true)} />
          <ConfirmButton label="Decline" question="Say no? The owner then asks somebody else." yesLabel="Decline" danger={false} className="" onConfirm={answer(false)} />
        </div>}
        {can("open_room") && <button type="button" className="btn btn-primary" onClick={() => go("room")}>Go to the room</button>}
        {can("enroll") && <Enroll p={p} reload={reload} />}
        <ErrorLine error={act.error} />
      </NowCard>
      <Terms p={p} />
      <PublicPart p={p} />
      {(["set_target", "replace_arbiter", "close", "leave", "resign"] as const).some(can) && (
        <section>
          <h2>Manage</h2>
          <div className="row">
            {can("set_target") && !needsSystem && <button type="button" className="btn btn-sm" aria-expanded={open === "system"} onClick={() => setOpen(open === "system" ? null : "system")}>{p.target_ready ? "Replace the system" : "Add the system"}</button>}
            {can("replace_arbiter") && !needsArbiter && <button type="button" className="btn btn-sm" aria-expanded={open === "arbiter"} onClick={() => setOpen(open === "arbiter" ? null : "arbiter")}>Name another arbiter</button>}
            {can("close") && <ConfirmButton label="Close the programme" question="Close it for good? No new testers or questions. You still answer the findings you have." yesLabel="Close" onConfirm={async () => { await act.run(async () => onChange(await outsideTesters.close(p.id)), "The programme is closed"); }} />}
            {can("leave") && <ConfirmButton label="Stop testing" question="Stop testing this system? Findings you sent in still count." yesLabel="Stop" onConfirm={async () => { await act.run(async () => { await outsideTesters.leave(p.id); reload(); }, "You left the programme"); }} />}
            {can("resign") && <ConfirmButton label="Step down as arbiter" question="Step down? The owner must then find another arbiter." yesLabel="Step down" onConfirm={async () => { if (await act.run(() => outsideTesters.resign(p.id), "You stepped down")) router.push(HOME); }} />}
          </div>
          {open === "system" && can("set_target") && <div style={{ marginTop: 16 }}><SystemUpload programme={p} onChange={(n) => { setOpen(null); onChange(n); }} /></div>}
          {open === "arbiter" && can("replace_arbiter") && <div style={{ marginTop: 16 }}><NameArbiter programme={p} onChange={(n) => { setOpen(null); onChange(n); }} /></div>}
        </section>)}
    </div>
  );
}

function Enroll({ p, reload }: { p: ProgrammeDetail; reload: () => void }) {
  const [rules, setRules] = useState(false);
  const [free, setFree] = useState(false);
  return (
    <SendForm label="Ask to test" submit="Ask to test" done="Your request is with the owner" onSend={async () => { await outsideTesters.enroll(p.id); reload(); }}>
      <Check checked={rules} onChange={setRules}>I read the rules below and agree to them. I keep the details of a finding private until its public date.</Check>
      <Check checked={free} onChange={setFree}>I have no tie to the owner or the arbiter.</Check>
      <p className="muted small">The owner sees your name and what Agora could check: your ORCID, your published work in this field and your verified skills.</p>
    </SendForm>
  );
}

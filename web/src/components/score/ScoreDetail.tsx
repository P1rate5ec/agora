"use client";
import { score, type ScoreProposal, type ScoreSide } from "@/lib/api/score";
import { useApi } from "@/lib/useApi";
import { When } from "@/lib/format/When";
import { ConfirmButton } from "@/components/Confirm";
import { Async } from "@/components/ui";
import { ActionError, Deadline, Fingerprint, Steps, Turn, useAction } from "@/components/trustchecks/parts";
import { FileStep } from "./FileStep";
import { CopyPublicLink, Measured, SheetTable } from "./Sheet";
import { groupId, nameOf, otherSide, overText } from "./words";
import { ReportContent } from "@/components/ReportContent";

type Props = { p: ScoreProposal; onChange: (p: ScoreProposal) => void };
const STEP: Record<string, number> = { proposed: 0, open: 1, scored: 3 };

export function ScoreDetail({ p, onChange }: Props) {
  const active = p.status in STEP;
  const side: ScoreSide = p.your_side ?? "model";
  const { busy, error, act } = useAction();
  const stop = p.status === "proposed" && !p.approved_by_groups.includes(groupId(p, side)) ? "Decline" : "Stop this score";
  return (
    <div className="stack" style={{ gap: 16 }}>
      {active && <Steps items={["Agree", "Add files", "Run", "Sign"]} at={p.status === "open" && p.all_ready ? 2 : STEP[p.status]!} />}
      {p.status === "proposed" && <Agree p={p} onChange={onChange} side={side} />}
      {p.erasing && <Turn yours={false} title="The room is closed"><p>Nobody can add, run or sign anything any more. The files are not confirmed erased yet, so Agora keeps trying until they are.</p></Turn>}
      {p.status === "open" && !p.erasing && <Files p={p} onChange={onChange} side={side} />}
      {p.status === "scored" && !p.erasing && <Sign p={p} onChange={onChange} side={side} />}
      {p.released && p.sheet && <Signed p={p} onChange={onChange} />}
      {overText(p) && <Turn yours={false} title="This score is over"><p>{overText(p)}</p></Turn>}
      {!p.released && (
        <section className="card stack">
          <h2 className="kit-card-title">What was agreed</h2>
          <div><ReportContent surface="score:proposal" id={p.id} what="this proposal" /></div>
          <p><strong>{nameOf(p, "model")}</strong> brings the model, <strong>{nameOf(p, "data")}</strong> brings the data.</p>
          <Measured metrics={p.metrics} />
          <SheetTable fields={p.schema.fields} sheet={null} />
          <p className="small muted">All these numbers together can carry at most {p.max_bits} bits of information, about {Math.max(1, Math.ceil(p.max_bits / 8))} letters&apos; worth, even if a program tried to hide something in them. Once signed, {p.visibility === "public" ? "anyone with the link can see them." : "only the two groups see them."}</p>
          {p.price_minor > 0 && <p>Price: {new Intl.NumberFormat("en", { style: "currency", currency: p.currency }).format(p.price_minor / 100)}, paid by the model&apos;s side to the admin who approved for the data&apos;s group, as a person.</p>}
        </section>
      )}
      {active && (
        <div className="stack">
          <Deadline at={p.expires_at} />
          <ActionError error={error} />
          {p.can_act && !p.erasing && <div><ConfirmButton label={stop} question="End it for both groups? No numbers come out and the files are erased." yesLabel="Yes, end it" disabled={busy}
            onConfirm={async () => { await act(async () => onChange(await (p.status === "proposed" ? score.reject(p.id) : score.wipe(p.id))), "Ended"); }} /></div>}
        </div>
      )}
    </div>
  );
}

const adminsOnly = <p>Only an admin of your group can do this step.</p>;

function Agree({ p, onChange, side }: Props & { side: ScoreSide }) {
  const { busy, error, act } = useAction();
  const own = p.approved_by_groups.includes(groupId(p, side));
  const other = nameOf(p, otherSide(side));
  if (own) return <Turn yours={false} title={`Waiting for ${other}`}><p>Your group agreed. An admin of {other} still has to agree.</p></Turn>;
  const inside = p.asked_by_group === groupId(p, side);
  return (
    <Turn yours={p.your_turn} title={p.your_turn ? "Your turn: do you agree to this?" : "Your group has not agreed yet"}>
      <p>{inside ? `A member of your group suggested this. ${other} hears of it only after an admin of your group agrees.` : `${other} proposes this. After you agree, both groups can add their files.`}</p>
      {p.can_act ? <><ActionError error={error} /><div className="row"><button type="button" className="btn btn-primary" disabled={busy}
        onClick={() => void act(async () => onChange(await score.approve(p.id)), "Your group agreed")}>{busy ? "Saving…" : "Agree for our group"}</button></div></> : adminsOnly}
    </Turn>
  );
}

function Files({ p, onChange, side }: Props & { side: ScoreSide }) {
  const info = useApi(() => score.info(), []);
  const { busy, error, act } = useAction();
  const other = nameOf(p, otherSide(side));
  const run = () => act(async () => {
    try {
      onChange(await score.run(p.id));
    } catch (e) {
      // A run without a usable sheet still counts as a try: show the page as it is now.
      await score.get(p.id).then(onChange, () => undefined);
      throw e;
    }
  }, "The score is ready");
  const title = p.all_ready ? "Both groups are ready" : p.ready[side] ? `Waiting for ${other}` : "Your turn: add your files";
  return (
    <Turn yours={p.your_turn} title={p.can_act || p.ready[side] || p.all_ready ? title : "Your admins are adding files"}>
      {p.all_ready ? <p>Start the run when you are sure the files are right. It takes one of the few runs these two groups have.</p>
        : p.ready[side] ? <p>Your files are in. {other} is still adding theirs. You cannot see each other&apos;s files.</p>
          : <p>{side === "model" ? "Add the model and the program that works out the numbers." : "Add the data the model is tested on."} {p.ready[otherSide(side)] ? `${other} is ready.` : `${other} is adding theirs too.`}</p>}
      {p.attempts > 0 && <p className="notice">The last run gave no usable numbers. The program has to print exactly the agreed numbers, inside their limits. Nothing was released.</p>}
      {!p.can_act ? adminsOnly : (
        <>
          <ActionError error={error} />
          {p.all_ready && <div className="row"><ConfirmButton className="btn-primary" danger={false} label={busy ? "Running…" : "Run the score"} question="Run it now with these files?" yesLabel="Yes, run it" disabled={busy} onConfirm={async () => { await run(); }} /></div>}
          <Async state={info} skeleton="field">{(i) => !i.available ? <p className="notice">{i.text}</p>
            : p.ready[side] ? <details><summary className="small">Change our files</summary><div style={{ marginTop: 8 }}><FileStep p={p} info={i} onChange={onChange} /></div></details>
              : <FileStep p={p} info={i} onChange={onChange} />}</Async>
        </>
      )}
    </Turn>
  );
}

function Sign({ p, onChange, side }: Props & { side: ScoreSide }) {
  const { busy, error, act } = useAction();
  const other = nameOf(p, otherSide(side));
  const signed = p.signed_by_groups.includes(groupId(p, side));
  if (!p.can_act || !p.sheet_sha256) return <Turn yours={false} title="The numbers are waiting for both signatures"><p>An admin of each group signs. You see the numbers once both have signed.</p></Turn>;
  return (
    <Turn yours={p.your_turn} title={signed ? `You signed. Waiting for ${other}` : "Your turn: sign to open the numbers"}>
      <p>{signed ? "The numbers open for both groups as soon as they sign too." : `The program ran and gave only the agreed numbers, inside their limits. Nobody has seen them yet: they open for both groups at the same moment, once both have signed, so neither side can look first and then say no. After that ${p.visibility === "public" ? "anyone with the link" : "both groups"} can see them.`}</p>
      <Fingerprint value={p.sheet_sha256} label="Fingerprint of this sheet" />
      <ActionError error={error} />
      {!signed && <div className="row"><ConfirmButton className="btn-primary" danger={false} label={busy ? "Signing…" : "Sign for our group"} question="Sign without seeing the numbers? You cannot take it back." yesLabel="Yes, sign" disabled={busy}
        onConfirm={async () => { await act(async () => onChange(await score.sign(p.id, p.sheet_sha256!)), "Signed"); }} /></div>}
    </Turn>
  );
}

function Signed({ p, onChange }: Props) {
  const { busy, error, act } = useAction();
  return (
    <section className="card stack">
      <h2 className="kit-card-title">Signed score sheet</h2>
      <p>Signed by <strong>{nameOf(p, "model")}</strong> (model) and <strong>{nameOf(p, "data")}</strong> (data){p.released_at && <> on <When at={p.released_at} day /></>}.</p>
      <SheetTable fields={p.schema.fields} sheet={p.sheet} />
      <Measured metrics={p.metrics} />
      {p.sheet_sha256 && <Fingerprint value={p.sheet_sha256} label="Fingerprint of this sheet" />}
      <p className="small muted">A score says how this model did on this data, once. It does not prove how it does elsewhere. {p.visibility === "public" ? "Anyone with the link can see this sheet." : "Only the two groups can see this sheet."}</p>
      <ActionError error={error} />
      <div className="row">
        {p.visibility === "public" && <CopyPublicLink id={p.id} />}
        {p.status === "released" && p.can_act && !p.erasing && <ConfirmButton label="Erase the files now" question="Erase both groups' files and the room? The signed sheet stays." yesLabel="Yes, erase" disabled={busy}
          onConfirm={async () => { await act(async () => onChange(await score.wipe(p.id)), "The room is closed"); }} />}
        {p.status === "wiped" && <span className="tag">Both groups&apos; files were erased</span>}
      </div>
    </section>
  );
}

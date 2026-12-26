"use client";
import { useState } from "react";
import Link from "next/link";
import { signedSkills, type SkillVersion } from "@/lib/api/signedskills";
import { formatDay } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { BlockReport } from "@/components/BlockReport";
import { AskButton, ConfirmButton } from "@/components/Confirm";
import { Async, PageHeader } from "@/components/ui";
import { Select, toast } from "@/components/kit";
import { PublishSteps, runAllTests } from "./PublishSteps";
import { SignSheet } from "./SignSheet";
import { SkillFindings, SkillTests, SkillTrust } from "./SkillTrust";
import { Problem, SkillFacts, SkillStatus, skillHref, useAction, useMyKey } from "./shared";
import { ReportContent } from "@/components/ReportContent";

/** Everything else a tool note holds, as "name: value" lines: a reader sees all the text that was signed. */
function otherText(tool: Record<string, unknown>): string[] {
  const walk = (x: unknown, at: string): string[] => {
    if (Array.isArray(x)) return x.flatMap((v) => walk(v, at));
    if (x && typeof x === "object") return Object.entries(x).flatMap(([k, v]) => walk(v, at ? `${at}, ${k}` : k));
    return [`${at}: ${x === true ? "yes" : x === false ? "no" : String(x ?? "none")}`];
  };
  return Object.entries(tool).filter(([k]) => k !== "name" && k !== "description").flatMap(([k, v]) => walk(v, k));
}

function InstallPanel({ v, onInstalled }: { v: SkillVersion; onInstalled: () => void }) {
  const places = useApi(() => signedSkills.places(), []);
  const installs = useApi(() => signedSkills.installs(), []);
  const [pick, setPick] = useState("");
  const { busy, err, run } = useAction();
  return (
    <section className="card stack" aria-labelledby="inst-h">
      <h2 id="inst-h">Use it</h2>
      <Async state={places} skeleton="line" skeletonCount={1}>
        {(d) => {
          const here = (installs.data ?? []).filter((i) => i.version_id === v.version_id);
          const key = (p: { kind: string; id: string }) => `${p.kind}:${p.id}`;
          const free = d.filter((p) => !here.some((i) => key(i.target) === key(p)));
          const place = free.find((p) => key(p) === pick) ?? free[0];
          return (
            <>
              {here.length > 0 && <p style={{ margin: 0 }}>In use in {here.map((i) => i.target.name).join(", ")}. <Link href="/signed-skills?tab=installed">Manage</Link></p>}
              {place ? (
                <form className="stack" aria-label="Install this skill" onSubmit={(e) => { e.preventDefault(); void run(async () => {
                  await signedSkills.install(v.version_id, place); toast(`${v.name} is now used in ${place.name}`); installs.reload(); onInstalled();
                }); }}>
                  <div className="field"><label htmlFor="inst-place">Where</label>
                    <Select id="inst-place" value={key(place)} onChange={setPick} options={free.map((p) => ({ value: key(p), label: p.kind === "agent" ? `${p.name}, your assistant` : p.name }))} /></div>
                  <Problem err={err} />
                  <div><button className="btn btn-primary" disabled={busy}>{busy ? "Installing…" : "Install"}</button></div>
                </form>
              ) : here.length === 0 && <p style={{ margin: 0 }}>You can install skills in groups you run and on your own assistant. You have neither yet. <Link href="/groups/explore">Find or start a group</Link></p>}
              <p className="small muted" style={{ margin: 0 }}>It gives the assistant no new permissions. You are told when a new version is out or this one is withdrawn.</p>
            </>
          );
        }}
      </Async>
    </section>
  );
}

function AuthorTools({ v, onChange, reload }: { v: SkillVersion; onChange: (v: SkillVersion) => void; reload: () => void }) {
  const { busy, err, run } = useAction();
  return (
    <section className="card stack" aria-labelledby="own-h">
      <h2 id="own-h">Your skill</h2>
      {v.status === "published" && <p style={{ margin: 0 }}>In use in {v.installs} {v.installs === 1 ? "place" : "places"}. The text is fixed; to change something, make a new version.</p>}
      <Problem err={err} />
      <div className="row">
        <Link className="btn btn-sm btn-primary" href={`/signed-skills/new?from=${encodeURIComponent(v.version_id)}`}>New version</Link>
        {v.status === "published" && <>
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => void run(async () => { const n = await runAllTests(v.version_id, true, onChange); onChange(n); toast("Tests finished"); })}>{busy ? "Running the tests…" : "Run the tests again"}</button>
          <AskButton danger label="Withdraw this version" prompt="Why? People who use it will read this." submitLabel="Withdraw for good" onSubmit={(why) => run(async () => {
            await signedSkills.withdraw(v.version_id, why); toast("Withdrawn"); reload();
          })} />
        </>}
      </div>
    </section>
  );
}

function Body({ v, onChange, reload }: { v: SkillVersion; onChange: (v: SkillVersion) => void; reload: () => void }) {
  const key = useMyKey();
  const [endorsing, setEndorsing] = useState(false);
  const { err, run } = useAction();
  const newer = v.latest_version_id && v.latest_version_id !== v.version_id ? v.versions.find((x) => x.version_id === v.latest_version_id && x.version > v.version) : undefined;
  const live = v.status === "published";
  return (
    <>
      <PageHeader title={v.name} subtitle={v.description || undefined} back={{ href: "/signed-skills", label: "Skills" }} showTitleOnPhone showSubtitleOnPhone />
      <div className="row" style={{ marginBottom: 16 }}><SkillStatus s={v} /><SkillFacts s={v} link /></div>
      {v.withdrawn && <p role="alert" className="alert alert-error">{v.withdrawn.why}{v.withdrawn.reason && ` Reason: ${v.withdrawn.reason}`}</p>}
      {live && !v.verification.ok && <p role="alert" className="alert alert-error">{v.verification.why} It cannot be installed right now.</p>}
      {newer && <p className="notice"><Link href={skillHref(newer.version_id)}>Version {newer.version}</Link> is newer.{newer.changes && ` What changed: ${newer.changes}`}</p>}
      {v.mine && v.status === "draft" && <PublishSteps v={v} k={key.data} onChange={onChange} />}
      {live && v.verification.ok && <InstallPanel v={v} onInstalled={reload} />}
      {v.content && (
        <section className="card stack" aria-labelledby="text-h">
          <h2 id="text-h">What it tells the assistant</h2>
          <div><ReportContent surface="signedskills:version" id={v.version_id} what="this skill" /></div>
          <p style={{ margin: 0, whiteSpace: "pre-wrap", overflowWrap: "anywhere", maxWidth: "68ch", lineHeight: 1.6 }}>{v.content.instructions}</p>
          {v.content.tools.length > 0 && <div><h3>Written for these tools</h3><ul>{v.content.tools.map((t, i) => <li key={i}>{t.name}{t.description && `: ${t.description}`}{otherText(t).map((x, n) => <span key={n} className="small muted" style={{ display: "block", overflowWrap: "anywhere" }}>{x}</span>)}</li>)}</ul></div>}
        </section>
      )}
      {v.signers.length > 0 && <SkillTrust v={v} />}
      <SkillFindings v={v} />
      <SkillTests v={v} />
      {live && !v.mine && (v.endorsed_by_me || key.data?.me.expert.verified) && (
        <section className="card stack" aria-labelledby="end-h">
          <h2 id="end-h">Your endorsement</h2>
          <Problem err={err} />
          {v.endorsed_by_me ? <>
            <p style={{ margin: 0 }}>You endorsed this version.</p>
            <div><ConfirmButton label="Take it back" yesLabel="Take it back" question="Remove your endorsement?" onConfirm={() => run(async () => { await signedSkills.unendorse(v.version_id); reload(); })} /></div>
          </> : <>
            <p style={{ margin: 0 }}>You are a verified expert. If you have read this skill and would use it, you can put your name next to it.</p>
            <div><button type="button" className="btn btn-sm" onClick={() => setEndorsing(true)}>Endorse this version</button></div>
          </>}
          <SignSheet v={v} k={key.data} role="endorse" open={endorsing} onClose={() => setEndorsing(false)} onSigned={(n) => { setEndorsing(false); onChange(n); toast("Endorsed"); }} />
        </section>
      )}
      {v.mine && v.status !== "draft" && <AuthorTools v={v} onChange={onChange} reload={reload} />}
      {v.versions.length > 1 && (
        <section className="card stack" aria-labelledby="ver-h">
          <h2 id="ver-h">Versions</h2>
          <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0, gap: 8 }}>
            {v.versions.map((x) => (
              <li key={x.version_id}>
                {x.version_id === v.version_id ? <strong>Version {x.version}, this one</strong> : <Link href={skillHref(x.version_id)}>Version {x.version}</Link>}
                <span className="small muted"> {x.status === "draft" ? "draft" : x.status === "revoked" ? "withdrawn" : x.published_at && formatDay(x.published_at)}{x.changes && `: ${x.changes}`}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {!v.mine && <div style={{ marginTop: 16 }}><BlockReport targetId={v.author.id} userId={v.author.id} name={v.author.name} /></div>}
    </>
  );
}

export function SkillDetail({ id }: { id: string }) {
  const state = useApi(() => signedSkills.get(id), [id]);
  if (state.error) return (
    <>
      <PageHeader title="Skill" back={{ href: "/signed-skills", label: "Skills" }} />
      <Async state={state}>{() => null}</Async>
    </>
  );
  return <Async state={state} skeleton="post" skeletonCount={1}>{(v) => <Body v={v} onChange={state.setData} reload={state.reload} />}</Async>;
}

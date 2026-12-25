"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { refusalCode, signedSkills, type SkillVersion } from "@/lib/api/signedskills";
import { ConfirmButton } from "@/components/Confirm";
import { Glyph } from "@/components/Glyph";
import { toast } from "@/components/kit";
import { SignSheet } from "./SignSheet";
import { Problem, useAction, type KeyState } from "./shared";

/** Run a skill's tests to the end (the server works in short stretches). */
export async function runAllTests(id: string, consent: boolean, onProgress: (v: SkillVersion) => void): Promise<SkillVersion> {
  let v = await signedSkills.test(id, consent);
  const run = (x: SkillVersion) => (x.status === "published" ? x.recheck_results ?? x.test_results : x.test_results);
  for (let i = 0; i < 40 && run(v) && !run(v)!.complete; i++) {
    onProgress(v);
    v = await signedSkills.test(id, consent);
  }
  return v;
}

function Step({ done, title, children }: { done: boolean; title: string; children?: React.ReactNode }) {
  return (
    <li className="stack" style={{ gap: 8 }}>
      <div className="row"><Glyph k={done ? "verify" : "empty"} size="sm" label={done ? "Done" : "Not done yet"} /><strong>{title}</strong></div>
      {children}
    </li>
  );
}

/** The author's way from draft to published: text check, tests, signature. */
export function PublishSteps({ v, k, onChange }: { v: SkillVersion; k: KeyState | undefined; onChange: (v: SkillVersion) => void }) {
  const router = useRouter();
  const { busy, err, run } = useAction();
  const [ask, setAsk] = useState(false);
  const [signing, setSigning] = useState(false);
  const left = new Set(v.blockers.map((b) => b.code));
  const tested = !left.has("tests"), signed = !left.has("sign");
  const t = v.test_results;
  const failed = t?.complete ? t.cases.filter((c) => !c.passed).length : 0;
  const test = (consent: boolean) => run(async () => {
    setAsk(false);
    try {
      const n = await runAllTests(v.version_id, consent, onChange);
      onChange(n);
      if (n.status === "published") toast("Published");
    } catch (e) {
      if (refusalCode(e) === "ai_consent_needed") setAsk(true); else throw e;
    }
  });
  const other = v.blockers.find((b) => b.code === "signing_key_missing");
  return (
    <section className="card stack" aria-labelledby="pub-h">
      <h2 id="pub-h">Before others can use it</h2>
      <ol className="stack" style={{ listStyle: "none", padding: 0, margin: 0, gap: 20 }}>
        <Step done={!left.has("scan")} title={left.has("scan") ? "Change the wording found below" : "The text passed the automatic check"} />
        <Step done={tested} title={tested ? "All tests passed" : "Run the tests"}>
          {!tested && t && !t.complete && <p role="status" style={{ margin: 0 }}>{t.cases.length} of {t.total} done{busy ? "…" : ""}</p>}
          {failed > 0 && !busy && <p style={{ margin: 0 }}>{failed} of {t!.total} did not pass. See the tests below, then change the skill or the test.</p>}
          {!tested && !ask && <div><button type="button" className="btn btn-sm btn-primary" disabled={busy} onClick={() => void test(false)}>{busy ? "Running the tests…" : t?.complete ? "Run the tests again" : t ? "Go on with the tests" : "Run the tests"}</button></div>}
          {ask && (
            <div className="alert stack" role="group" aria-label="Send the draft to the AI company">
              <p style={{ margin: 0 }}>Your draft is not public yet. The tests send its text to the AI company Agora uses, which may keep it for a while.</p>
              <div className="row"><button type="button" className="btn btn-sm btn-primary" onClick={() => void test(true)}>Agree and run the tests</button><button type="button" className="btn btn-sm btn-ghost" onClick={() => setAsk(false)}>Not now</button></div>
            </div>
          )}
        </Step>
        <Step done={signed} title={signed ? "You signed it" : "Sign it"}>
          {!signed && <>
            <p style={{ margin: 0 }}>Signing publishes it: every member can read it, with your name on it.</p>
            <div><button type="button" className="btn btn-sm btn-primary" disabled={busy || !tested || left.has("scan")} onClick={() => setSigning(true)}>Sign and publish</button></div>
          </>}
        </Step>
      </ol>
      {other && <div className="alert stack"><p style={{ margin: 0 }}>{other.text}</p>
        {v.blockers.length === 1 && <div><button type="button" className="btn btn-sm" disabled={busy} onClick={() => void run(async () => onChange(await signedSkills.publish(v.version_id)))}>Try to publish again</button></div>}</div>}
      <Problem err={err} />
      <div className="row">
        <Link className="btn btn-sm" href={`/signed-skills/new?edit=${encodeURIComponent(v.version_id)}`}>Edit</Link>
        <ConfirmButton label="Delete draft" yesLabel="Delete" question="Delete this draft? Nobody else has seen it." onConfirm={() => run(async () => {
          await signedSkills.remove(v.version_id); toast("Draft deleted"); router.push("/signed-skills?tab=mine");
        })} />
      </div>
      <SignSheet v={v} k={k} role="author" open={signing} onClose={() => setSigning(false)} onSigned={(n) => {
        setSigning(false); onChange(n); toast(n.status === "published" ? "Published" : "Signed");
      }} />
    </section>
  );
}

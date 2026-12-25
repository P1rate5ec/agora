"use client";
import { useState } from "react";
import { signedSkills, type SkillVersion, type TestRun } from "@/lib/api/signedskills";
import { readableKeyId } from "@/lib/signedskills/canonical";
import { checkSkill, type Check } from "@/lib/signedskills/check";
import { formatDay } from "@/lib/format";
import { Glyph } from "@/components/Glyph";
import { Problem, useAction } from "./shared";

const ROLE = { author: "wrote and signed it", endorse: "read it and endorsed it", agora: "ran the tests and signed the result" } as const;

/** Who signed the version, in words, and a check of all signatures done by this browser. */
export function SkillTrust({ v }: { v: SkillVersion }) {
  const { busy, err, run } = useAction();
  const [checks, setChecks] = useState<{ for: SkillVersion; list: Check[] } | null>(null);
  const list = checks?.for === v ? checks.list : null;
  const bad = list?.some((c) => !c.ok);
  return (
    <section className="card stack" aria-labelledby="trust-h">
      <h2 id="trust-h">Who stands behind it</h2>
      <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {v.signers.map((s) => (
          <li key={`${s.kind}${s.signer_id}`} className="row" style={{ flexWrap: "nowrap", alignItems: "flex-start" }}><Glyph k={s.kind === "agora" ? "verify" : "person"} size="sm" /><span><strong>{s.name}</strong> {ROLE[s.kind]} <span className="small muted">{formatDay(s.signed_at)}</span></span></li>
        ))}
      </ul>
      <p className="small muted" style={{ margin: 0 }}>A signature ties a name to this exact text. If one letter changes, it no longer fits. It does not mean the text is free of mistakes.</p>
      {v.content && <div><button type="button" className="btn btn-sm" disabled={busy} onClick={() => void run(async () => {
        // The withdrawn list may be unavailable; checkSkill then says so instead of passing.
        const [agora, gone] = await Promise.all([signedSkills.agoraKey(), signedSkills.revocations().catch(() => null)]);
        setChecks({ for: v, list: checkSkill(v, agora, gone) });
      })}>{busy ? "Checking…" : "Check the signatures myself"}</button></div>}
      <Problem err={err} />
      {list && (
        <div className={`alert${bad ? " alert-error" : ""} stack`} role="status">
          <strong>{bad ? "Something does not fit. Do not use this skill." : "Everything fits."}</strong>
          <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0, gap: 6 }}>
            {list.map((c, i) => <li key={i} className="row" style={{ flexWrap: "nowrap", alignItems: "flex-start" }}><Glyph k={c.ok ? "verify" : "mistake"} size="sm" label={c.ok ? "Fits" : "Does not fit"} /><span style={{ flex: 1 }}>{c.text}</span></li>)}
          </ul>
          <span className="small muted">Checked by your browser just now, with the key Agora publishes.</span>
        </div>
      )}
      <details><summary>Technical details</summary>
        <dl className="kv" style={{ marginTop: 12 }}>
          <div><dt>Text fingerprint</dt><dd><code style={{ overflowWrap: "anywhere" }}>{v.sha256}</code></dd></div>
          {v.signers.map((s) => <div key={`${s.kind}${s.signer_id}`}><dt>Key of {s.name}</dt><dd><code>{readableKeyId(s.key_id)}</code></dd></div>)}
        </dl>
        <p className="small muted">SHA-256 over the text, Ed25519 signatures.</p>
      </details>
    </section>
  );
}

function rules(t: { expect: { contains?: string[]; not_contains?: string[]; regex?: string; max_chars?: number } }): string {
  const q = (xs: string[]) => xs.map((x) => `“${x}”`).join(", ");
  const e = t.expect;
  return [e.contains && `must contain ${q(e.contains)}`, e.not_contains && `must not contain ${q(e.not_contains)}`, e.regex && `must match the pattern ${e.regex}`, e.max_chars && `at most ${e.max_chars} characters`].filter(Boolean).join("; ");
}

/** The tests: what is asked, what a good answer needs, and how it went. */
export function SkillTests({ v }: { v: SkillVersion }) {
  if (!v.content) return null;
  const of = (run: TestRun | null, name: string) => run?.cases.find((c) => c.name === name);
  const again = v.recheck_results;
  return (
    <section className="card stack" aria-labelledby="tests-h">
      <h2 id="tests-h">Tests</h2>
      {v.test_results?.complete && <p style={{ margin: 0 }}>{v.test_results.passed} of {v.test_results.total} passed{v.tests.runs > 1 ? `, on run ${v.tests.runs}` : ""}.</p>}
      {again?.complete && <p style={{ margin: 0 }}>Checked again since: {again.passed} of {again.total} passed.</p>}
      <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0, gap: 16 }}>
        {v.content.tests.map((t) => {
          const r = of(v.test_results, t.name);
          return (
            <li key={t.name} className="stack" style={{ gap: 4 }}>
              <div className="row"><Glyph k={r ? (r.passed ? "verify" : "mistake") : "empty"} size="sm" /><strong>{t.name}</strong><span className="small muted">{r ? (r.passed ? "passed" : "did not pass") : "not run yet"}</span></div>
              <span style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{t.input}</span>
              <span className="small muted" style={{ overflowWrap: "anywhere" }}>The answer {rules(t)}.</span>
              {r && !r.passed && <span className="small alert-error-text">{r.failures.join("; ")}</span>}
              {r?.output && <details><summary className="small">What the assistant answered (AI)</summary><p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{r.output}</p></details>}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** What the automatic text check found, and permissions the skill's tool notes mention. */
export function SkillFindings({ v }: { v: SkillVersion }) {
  const { findings, requested_scopes: asks } = v.scan;
  if (!findings.length && !asks?.length) return null;
  return (
    <section className="card stack" aria-labelledby="find-h">
      <h2 id="find-h">Automatic text check</h2>
      <ul className="stack" style={{ margin: 0, paddingLeft: 18, gap: 6 }}>
        {findings.map((f, i) => <li key={i}>{f.where[0]!.toUpperCase() + f.where.slice(1)}: {f.why}.{f.severity === "high" && <strong> This has to change.</strong>}</li>)}
        {asks?.length > 0 && <li>Its tool notes mention permissions ({asks.join(", ")}). They are not granted.</li>}
      </ul>
      <p className="small muted" style={{ margin: 0 }}>The check looks for known tricks. It does not find everything.</p>
    </section>
  );
}

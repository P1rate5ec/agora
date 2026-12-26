"use client";
import { useState, type FormEvent } from "react";
import { PageHeader, Async } from "@/components/ui";
import { formatAbsolute } from "@/lib/format";
import { useApi } from "@/lib/useApi";
import { assists, problem, type Proof } from "./api";
import { Words } from "./parts";

function sealedText(p: Proof): string {
  try {
    const body = JSON.parse(p.canonical) as { text?: unknown };
    return typeof body.text === "string" ? body.text : "";
  } catch {
    return "";
  }
}

export function VerifyAssist({ id }: { id: string }) {
  const proof = useApi(() => assists.verify(id), [id]);
  const [copy, setCopy] = useState("");
  const [result, setResult] = useState<string | null>(null);

  async function check(ev: FormEvent) {
    ev.preventDefault();
    if (!copy.trim()) return setResult("Paste the text you want to check.");
    try {
      const { matches } = await assists.check(id, copy);
      setResult(matches ? "Same: your copy is word for word the sealed text." : "Different: your copy is not the sealed text.");
    } catch (x) {
      setResult(problem(x));
    }
  }

  const missing = proof.error && /not found/i.test(proof.error);
  return (
    <>
      <PageHeader title="Check a thank-you" subtitle="Has it been altered since it was sealed?" back={{ href: "/assists", label: "Assists" }} />
      {missing ? <p role="alert" className="alert">This thank-you is not available. It may have been hidden or withdrawn, or the link is wrong.</p> : (
        <Async state={proof}>
          {(p) => (
            <div className="stack">
              <section className="card stack" aria-label="Result">
                <h2 style={{ margin: 0 }}>{p.ok ? "Unaltered" : "Does not match its seal"}</h2>
                <p style={{ margin: 0 }}>
                  {p.ok ? "What Agora shows is the text that was sealed." : "Do not rely on this text. Please report it to support."}
                </p>
                <p className="small muted" style={{ margin: 0 }}>
                  From {p.giver_name} to {p.receiver_name}.{" "}
                  {p.sealed_at ? `Sealed ${formatAbsolute(p.sealed_at)}.` : "No time stamp is available for this one; only the fingerprint was checked."}
                </p>
                <Words text={sealedText(p)} />
                <details className="small muted"><summary>Technical details</summary><p style={{ margin: 0, overflowWrap: "anywhere" }}>Fingerprint (SHA-256): {p.sha256}</p></details>
                <p className="small muted" style={{ margin: 0 }}>{p.statement}</p>
              </section>
              <form className="card stack" onSubmit={check} aria-label="Compare a copy">
                <div className="field">
                  <label htmlFor="as-copy">Compare a copy you were sent</label>
                  <textarea id="as-copy" rows={4} value={copy} onChange={(ev) => { setCopy(ev.target.value); setResult(null); }} />
                </div>
                <div><button className="btn btn-sm">Compare</button></div>
                <p role="status" style={{ margin: 0 }}>{result}</p>
              </form>
            </div>
          )}
        </Async>
      )}
    </>
  );
}

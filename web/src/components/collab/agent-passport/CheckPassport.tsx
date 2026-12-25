"use client";
import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { ApiError } from "@/lib/api/http";
import { agentIdInLink, passport, type Checked, type Passport } from "@/lib/api/passport";
import { formatAbsolute } from "@/lib/format";
import { errorText, PassportFacts, Problem } from "./parts";

const MAX_FILE = 200_000;
const CHANGED: Record<string, string> = { name: "its name", owner: "its owner's name", permissions: "what it may do", tests_passed: "its passed tests",
  tests_failed: "its failed tests", reports_upheld: "reports upheld against it" };
interface Result { checked: Checked; doc: Passport | null; live: boolean }

/** Check what somebody pasted: a passport link (read fresh from Agora) or a signed copy. Throws a message for the member. */
export async function checkInput(raw: string): Promise<Result> {
  const text = raw.trim();
  if (!text) throw new Error("Paste a passport link or a signed copy first.");
  const id = agentIdInLink(text);
  if (id === "elsewhere") throw new Error("Do not trust this link: it does not lead to Agora.");
  if (id) {
    let doc: Passport;
    try {
      doc = await passport.get(id);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) throw new Error("There is no passport at this link. It may have been withdrawn, or the link is wrong.");
      throw e;
    }
    return { checked: await passport.check(doc as unknown as Record<string, unknown>), doc, live: true };
  }
  let doc: unknown;
  try {
    doc = JSON.parse(text);
  } catch {
    throw new Error("This is not a passport link or a signed copy. Paste all of it, from the first { to the last }.");
  }
  if (!doc || typeof doc !== "object" || Array.isArray(doc)) throw new Error("This is not an Agora passport.");
  const checked = await passport.check(doc as Record<string, unknown>);
  return { checked, doc: checked.signature_ok ? (doc as Passport) : null, live: false };
}

export function CheckPassport() {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const verdict = useRef<HTMLHeadingElement>(null);
  useEffect(() => { if (result) verdict.current?.focus(); }, [result]);

  async function check(value: string) {
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      setResult(await checkInput(value));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  async function upload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";  // the same file can be chosen again
    if (!file) return;
    setResult(null);
    if (file.size > MAX_FILE) return setError("This file is too big to be a passport.");
    const content = await file.text();
    setText(content);
    await check(content);
  }
  return (
    <div className="stack">
      <form className="card stack" aria-label="Check a passport" noValidate onSubmit={(e: FormEvent) => { e.preventDefault(); void check(text); }}>
        <p>Did someone show you an agent&rsquo;s passport? Check that it is real and still counts.</p>
        <div className="field"><label htmlFor="cp-text">Passport link or signed copy</label>
          <textarea id="cp-text" rows={4} value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} autoCapitalize="none" /></div>
        <div className="field"><label htmlFor="cp-file">Or choose the file you were sent</label>
          <input id="cp-file" type="file" accept=".json,application/json" disabled={busy} onChange={upload} /></div>
        <div><button className="btn btn-primary" disabled={busy}>{busy ? "Checking…" : "Check"}</button></div>
        <Problem text={error} />
      </form>
      {result && <Outcome r={result} headingRef={verdict} />}
    </div>
  );
}

function Outcome({ r, headingRef }: { r: Result; headingRef: React.RefObject<HTMLHeadingElement | null> }) {
  const { checked: c, doc } = r;
  const changed = c.changed.map((k) => CHANGED[k] ?? k);
  return (
    <section className="card stack" aria-labelledby="cp-verdict">
      <div className={`alert ${c.valid ? "" : "alert-error"}`}>
        <h2 id="cp-verdict" ref={headingRef} tabIndex={-1} style={{ fontSize: 20 }}>{c.valid ? "Real, and it still counts" : c.signature_ok ? "Real, but it no longer counts" : "Do not trust this"}</h2>
        <p>{c.message}</p>
      </div>
      {c.test_key && <p className="notice" role="note">Test server: this passport is signed with a throw-away key and proves nothing outside this server.</p>}
      {changed.length > 0 && <p className="alert alert-warning">Since this copy was made, this has changed: {changed.join(", ")}. Ask for the link to see the current passport.</p>}
      {c.card && <p className="small muted">{r.live ? "Read from Agora just now." : `This copy was made ${formatAbsolute(c.card.issued_at)} and counts until ${formatAbsolute(c.card.valid_until)}.`}</p>}
      {doc && <PassportFacts doc={doc} />}
      {c.valid && <p className="small muted">A real passport shows who answers for the agent and what Agora recorded. It is not a promise that the agent does good work.</p>}
    </section>
  );
}

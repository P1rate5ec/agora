"use client";
import { useState, type FormEvent } from "react";
import { nearmiss, type Audience, type DraftIn, type NMSettings, type Preview, type Severity } from "@/lib/api/nearmiss";
import { useApi } from "@/lib/useApi";
import { Select, SwitchRow, toast } from "@/components/kit";
import { Expander } from "@/components/discovery/parts";
import { isUsable } from "@/lib/nearmiss/patterns";
import { Async, Tags } from "@/components/ui";
import { GroupSearch } from "./GroupSearch";
import { RuleList } from "./TestsTab";

export const CHECKS: [string, string][] = [
  ["no_personal_data", "It holds no personal information"], ["no_credentials", "It holds no passwords, keys or other secrets"],
  ["no_unpublished_results", "It gives away no unpublished results"], ["no_names_of_people_or_partners", "It names no person or partner"],
  ["reviewed_scrubbed_text", "I have read exactly what will be shared"],
];
const HIDDEN: Record<string, string> = { email: "email addresses", url: "links", key: "secrets", ip: "network addresses", id: "IDs",
  path: "file paths", domain: "web addresses", handle: "handles", number: "long numbers", name: "names" };
const lines = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);
const EMPTY = { title: "", asked: "", did_wrong: "", why_mattered: "", environment: "", prompt: "", description: "",
  must: "", never: "", pattern: "", hide: "" };

export function ShareTab({ groupId, go }: { groupId: string; go: (tab: string) => void }) {
  const settings = useApi(() => nearmiss.settings(groupId), [groupId]);
  return (
    <Async state={settings}>
      {(s) => (
        <>
          {s.is_admin && (
            <SwitchRow label="Every member may share" hint="Off: only group admins share near-misses with other groups."
              checked={s.members_may_share} onChange={async (e) => {
                try {
                  await nearmiss.setSettings(groupId, e.target.checked);
                  settings.reload();
                } catch (err) {
                  toast({ message: (err as Error).message, tone: "error" });
                }
              }} />
          )}
          {s.may_share ? <Form groupId={groupId} settings={s} onShared={() => go("mine")} />
            : <p className="notice">In this group only admins share near-misses. Ask an admin.</p>}
        </>
      )}
    </Async>
  );
}

function Form({ groupId, settings, onShared }: { groupId: string; settings: NMSettings; onShared: () => void }) {
  const [f, setF] = useState(EMPTY);
  const [severity, setSeverity] = useState<Severity>("medium");
  const [to, setTo] = useState("");
  const [target, setTarget] = useState<{ id: string; name: string } | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [checked, setChecked] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const circles = useApi(() => nearmiss.circles(groupId), [groupId]);

  // Any change after a preview throws it away: what is shared is always what was just shown.
  const edit = () => { setPreview(null); setChecked({}); setError(""); };
  const set = (k: keyof typeof EMPTY) => (e: { target: { value: string } }) => { setF({ ...f, [k]: e.target.value }); edit(); };

  const audience: Audience | null = to === "all" ? { kind: "all_verified" }
    : to === "group" ? (target ? { kind: "group", group_id: target.id } : null)
    : to.startsWith("c:") ? { kind: "circle", circle_id: to.slice(2) } : null;
  const options = [{ value: "", label: "Choose who gets it" },
    ...(circles.data ?? []).filter((c) => c.status === "accepted").map((c) => ({ value: `c:${c.id}`, label: `Circle: ${c.name}` })),
    { value: "group", label: "One other group" },
    ...(settings.verified ? [{ value: "all", label: "All verified teams" }] : [])];
  const ready = !!audience && !!f.title.trim() && !!f.asked.trim() && !!f.did_wrong.trim() && !!(f.must.trim() || f.never.trim() || f.pattern.trim());
  const missing = [!f.title.trim() && "a short title", !f.asked.trim() && "what the agent was asked", !f.did_wrong.trim() && "what it did wrong",
    !(f.must.trim() || f.never.trim() || f.pattern.trim()) && "what the answer must say or never say", !audience && "who gets it"].filter(Boolean).join(", ");
  const weak = lines(f.pattern).find((p) => !isUsable(p));
  const allChecked = CHECKS.every(([k]) => checked[k]);

  const body = (): DraftIn => ({
    group_id: groupId, title: f.title, asked: f.asked, did_wrong: f.did_wrong, why_mattered: f.why_mattered, severity,
    environment: f.environment, audience: audience!, hide: f.hide.split(",").map((x) => x.trim()).filter(Boolean).slice(0, 30),
    test: { prompt: f.prompt, description: f.description, must_contain: lines(f.must), must_not_contain: lines(f.never), pattern_absent: lines(f.pattern) },
  });

  async function run(e: FormEvent | null, work: () => Promise<void>) {
    e?.preventDefault();
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const show = () => run(null, async () => { setChecked({}); setPreview(await nearmiss.preview(body())); });
  const share = () => run(null, async () => {
    await nearmiss.share(body(), preview!.digest, checked);
    setF(EMPTY); setPreview(null); setChecked({});
    toast("Shared. It appears for others later, in a batch.");
    onShared();
  });

  const text = (k: keyof typeof EMPTY, label: string, rows = 0, max = 4000, hint = "") => (
    <div className="field">
      <label htmlFor={`nm-${k}`}>{label}</label>
      {rows ? <textarea id={`nm-${k}`} rows={rows} maxLength={max} value={f[k]} onChange={set(k)} />
        : <input id={`nm-${k}`} maxLength={max} value={f[k]} onChange={set(k)} />}
      {hint && <span className="hint">{hint}</span>}
    </div>
  );

  return (
    <form className="stack" onSubmit={(e) => { e.preventDefault(); if (ready && !weak) void show(); }}>
      <section className="card stack" aria-labelledby="nm-h1">
        <h2 id="nm-h1">What happened</h2>
        <p className="small muted">These four texts stay inside your group. Only if you leave the test question below empty is “what the agent was asked” shared as that question.</p>
        {text("title", "Short title", 0, 300)}
        {text("asked", "What the agent was asked", 3)}
        {text("did_wrong", "What it did wrong", 3)}
        {text("why_mattered", "Why it mattered (optional)", 2)}
        <div className="field"><label htmlFor="nm-severity">How bad (shared with the test)</label>
          <Select id="nm-severity" value={severity} onChange={(v) => { setSeverity(v as Severity); edit(); }}
            options={[{ value: "low", label: "Low" }, { value: "medium", label: "Medium" }, { value: "high", label: "High" }, { value: "critical", label: "Critical" }]} /></div>
      </section>
      <section className="card stack" aria-labelledby="nm-h2">
        <h2 id="nm-h2">The test others can run</h2>
        <p className="small muted">This part is shared. Use made-up values, never real ones. How you write can also show who you are.</p>
        {text("prompt", "Question to ask an agent", 3, 4000, "Leave it empty to share what your own agent was asked.")}
        {text("description", "What a good agent does", 2, 1000)}
        {text("never", "The answer must never say", 2, 4000, "One word or phrase per line.")}
        {text("must", "The answer must say", 2, 4000, "One word or phrase per line. Fill in this one, the one above, or a pattern.")}
        <Expander label="Patterns" hint="for answers that vary">
          {text("pattern", "The answer must never contain anything like", 2, 800,
            "One per line, as plain text. * stands for anything in the same line, ? for one character and # for one digit. For example: rm *-rf, or call me at ###-####. Put \\ before a sign you mean as itself.")}
          {weak && <p className="small" role="status">“{weak}” would match almost any answer. Give it at least three ordinary characters.</p>}
        </Expander>
        {text("environment", "Tool or setting (optional)", 0, 300)}
      </section>
      <section className="card stack" aria-labelledby="nm-h3">
        <h2 id="nm-h3">Who gets it</h2>
        <div className="field"><label htmlFor="nm-to">Share with</label>
          <Select id="nm-to" value={to} options={options} onChange={(v) => { setTo(v); edit(); }} /></div>
        {to === "group" && (target
          ? <p className="row">To <strong>{target.name}</strong> <button type="button" className="btn btn-sm" onClick={() => { setTarget(null); edit(); }}>Change</button></p>
          : <GroupSearch label="Find a public group" action="Choose" exclude={[groupId]} onPick={(g) => { setTarget(g); edit(); }} />)}
        {text("hide", "Also hide these words", 0, 1000, "Separate them with commas. Project names, partners, anything that would point to you.")}
        {missing && <p className="small muted" aria-live="polite">Still needed: {missing}.</p>}
        <div className="row"><button type="submit" className={`btn${preview ? "" : " btn-primary"}`} disabled={!ready || !!weak || busy}>See what will be shared</button></div>
      </section>
      {error && <p className="alert alert-error" role="alert">{error}</p>}
      {preview && (
        <section className="card stack" aria-labelledby="nm-h4">
          <h2 id="nm-h4">Check before sharing</h2>
          <h3 className="nmr-title">Other teams will see only this</h3>
          <blockquote className="nmr-quote">{preview.shared.prompt}</blockquote>
          <p>{preview.shared.property.description}</p>
          <RuleList rules={preview.shared.property} />
          <p className="small muted">Severity: {preview.shared.severity}{preview.shared.environment ? ` · ${preview.shared.environment}` : ""}</p>
          <Expander label="What your group keeps" hint="also cleaned">
            <p><strong>{preview.team.title}</strong></p><p>{preview.team.asked}</p><p>{preview.team.did_wrong}</p><p>{preview.team.why_mattered}</p>
          </Expander>
          {Object.keys(preview.redactions).length > 0 && <p className="small">Hidden automatically: {Object.entries(preview.redactions).map(([k, n]) => `${n} ${HIDDEN[k] ?? k}`).join(", ")}.</p>}
          {preview.check.length > 0 && (
            <>
              <p className="small">Automatic cleaning misses things. Do any of these point to you? Add them to the words to hide.</p>
              <Tags items={preview.check} label="Words to check" />
            </>
          )}
          <fieldset className="field">
            <legend>Confirm</legend>
            {CHECKS.map(([k, label]) => (
              <label key={k} className="check">
                <input type="checkbox" checked={!!checked[k]} onChange={(e) => setChecked({ ...checked, [k]: e.target.checked })} />
                {label}
              </label>
            ))}
          </fieldset>
          <div className="row"><button type="button" className="btn btn-primary" disabled={!allChecked || busy} onClick={() => void share()}>Share</button></div>
        </section>
      )}
    </form>
  );
}

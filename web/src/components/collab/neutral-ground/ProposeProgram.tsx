"use client";
import { useEffect, useState, type FormEvent } from "react";
import { IconButton, SegmentedControl, Select } from "@/components/kit";
import { ng, type Room, type Run } from "./client";
import { Problem, useAction } from "./parts";
import { my, other, seconds } from "./words";

const SAFE = /^[A-Za-z0-9._-]{1,128}$/;
const LIMITS = [60, 300, 600, 1800, 3600, 14400];

/** A first program for people who have never written one here: how many entries two tables have in common. */
export function exampleProgram(room: Room): string {
  const mine = my(room), files = (room.my_manifest ?? []).filter((f) => f.group_id === mine?.group_id && f.in_room);
  const path = (slot: string, name: string | undefined) => `/in/${slot}/${name ?? "FILE-NAME.csv"}`;
  const first = path(mine?.slot ?? "a", files[0]?.name), second = path(other(room)?.slot ?? "b", room.other_names?.[0]);
  return `import csv

FIRST = "${first}"
SECOND = "${second}"
COLUMN = "id"  # the column to compare


def values(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return {row[COLUMN].strip() for row in csv.DictReader(f) if row[COLUMN].strip()}


shared = len(values(FIRST) & values(SECOND))
with open("/out/result.txt", "w") as out:
    # A very small number could point to single people, so it is not given exactly.
    out.write(f"In both files: {shared if shared >= 5 else 'fewer than 5'}\\n")
`;
}

export function ProposeProgram({ room, from, onDone, onClose, poll }: { room: Room; from?: Run; onDone: () => void; onClose: () => void; poll: () => void }) {
  const [summary, setSummary] = useState(from?.summary ?? "");
  const [mode, setMode] = useState(from && !from.program ? "command" : "program");
  const [program, setProgram] = useState(from?.program ?? "");
  const [command, setCommand] = useState(from && !from.program ? from.command.join("\n") : "");
  const [outputs, setOutputs] = useState<string[]>(from?.output_files?.length ? from.output_files : ["result.txt"]);
  const limits = [...new Set([...LIMITS.filter((s) => s <= room.limits.max_timeout_s), room.limits.timeout_s, from?.timeout_s ?? 0])].filter(Boolean).sort((a, b) => a - b);
  const [limit, setLimit] = useState(String(from?.timeout_s ?? room.limits.timeout_s));
  const { busy, error, setError, act } = useAction();
  const mine = my(room), them = other(room);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(poll, 4000);
    return () => clearInterval(t);
  }, [busy, poll]);

  function submit(e: FormEvent) {
    e.preventDefault();
    const names = outputs.map((o) => o.trim()).filter(Boolean);
    const parts = command.split("\n").map((l) => l.trim()).filter(Boolean);
    if (!summary.trim()) return setError("Say in one sentence what the program does.");
    if (mode === "program" ? !program.trim() : !parts.length) return setError(mode === "program" ? "Write or paste the program." : "Write the command.");
    if (!names.length) return setError("Name at least one result file.");
    const bad = names.find((n) => !SAFE.test(n) || /^\.+$/.test(n));
    if (bad) return setError(`“${bad}” cannot be a file name here. Use letters, digits, dot, dash and underscore.`);
    const args = from?.program && mode === "program" ? from.command.slice(2) : [];
    void act("propose", async () => {
      await ng.proposeRun(room.session_id, { summary: summary.trim(), timeout_s: Number(limit), output_files: names,
        ...(mode === "program" ? { program, ...(args.length ? { args } : {}) } : { command: parts }) });
      onDone();
    });
  }
  return (
    <form className="stack" onSubmit={submit} aria-labelledby="ng-newprog" noValidate style={{ borderTop: "1px solid var(--line-1)", paddingTop: 16 }}>
      <h3 id="ng-newprog" style={{ margin: 0 }}>{from ? "Propose it again" : "Propose a program"}</h3>
      <div className="field"><label htmlFor="ng-sum">What does it do?</label>
        <input id="ng-sum" value={summary} maxLength={500} onChange={(e) => setSummary(e.target.value)} placeholder="Counts how many sample ids are in both files" /></div>
      <SegmentedControl label="Kind of program" value={mode} onChange={setMode} options={[{ value: "program", label: "Python program" }, { value: "command", label: "Command" }]} />
      <dl className="small" style={{ margin: 0 }}>
        <div><dt style={{ display: "inline" }}>Your files are in </dt><dd style={{ display: "inline", margin: 0 }}><code>/in/{mine?.slot}/</code></dd></div>
        <div><dt style={{ display: "inline" }}>Files from {them?.name ?? "the other group"} are in </dt><dd style={{ display: "inline", margin: 0 }}><code>/in/{them?.slot}/</code></dd></div>
        <div><dt style={{ display: "inline" }}>Write results to </dt><dd style={{ display: "inline", margin: 0 }}><code>/out/</code></dd></div>
      </dl>
      {mode === "program" ? (
        <>
          <div className="field"><label htmlFor="ng-code">The program (Python)</label>
            <textarea id="ng-code" rows={14} maxLength={60000} spellCheck={false} autoCapitalize="off" autoCorrect="off" value={program} onChange={(e) => setProgram(e.target.value)}
              style={{ fontFamily: "var(--font-mono, monospace)", fontSize: 13, whiteSpace: "pre", overflowX: "auto" }} aria-describedby="ng-code-h" />
            <p className="hint" id="ng-code-h">Only what comes with Python itself is installed. The other group reads every line. What the program prints is not kept.</p>
          </div>
          <div className="row">
            {!program.trim() && <button type="button" className="btn btn-sm" onClick={() => { setProgram(exampleProgram(room)); setOutputs(["result.txt"]); if (!summary) setSummary("Counts how many entries of one column are in both files"); }}>Start from an example</button>}
            <label className="btn btn-sm" style={{ cursor: "pointer" }}>Load from a file
              <input type="file" accept=".py,text/x-python,text/plain" className="sr-only" onChange={async (e) => {
                const f = e.target.files?.[0];
                if (!f) return;
                if (f.size > 60_000) setError("A program may be 60 KB of text."); else setProgram(await new Response(f).text());
              }} />
            </label>
          </div>
        </>
      ) : (
        <div className="field"><label htmlFor="ng-cmd">The command, one part per line</label>
          <textarea id="ng-cmd" rows={4} spellCheck={false} autoCapitalize="off" value={command} onChange={(e) => setCommand(e.target.value)} aria-describedby="ng-cmd-h"
            style={{ fontFamily: "var(--font-mono, monospace)", fontSize: 13 }} placeholder={`python\n/in/${mine?.slot ?? "a"}/compare.py`} />
          <p className="hint" id="ng-cmd-h">For a script that a group brought as a file. The other group sees the command, not the script inside a file, so a Python program above is easier to approve.</p>
        </div>
      )}
      <fieldset className="field" style={{ border: 0, padding: 0, margin: 0 }}>
        <legend style={{ padding: 0, marginBottom: 6 }}>Result files it writes</legend>
        {outputs.map((o, i) => (
          <div key={i} className="row" style={{ flexWrap: "nowrap" }}>
            <input aria-label={`Result file ${i + 1}`} value={o} style={{ flex: 1, minWidth: 0 }} onChange={(e) => setOutputs(outputs.map((x, j) => (j === i ? e.target.value : x)))} />
            {outputs.length > 1 && <IconButton label={`Remove result file ${i + 1}`} icon="×" onClick={() => setOutputs(outputs.filter((_, j) => j !== i))} />}
          </div>
        ))}
        {outputs.length < Math.min(10, room.limits.max_output_files) && <div><button type="button" className="btn btn-sm" onClick={() => setOutputs([...outputs, ""])}>Add a result file</button></div>}
        <p className="hint">If the program writes any other file, nothing is kept.</p>
      </fieldset>
      <div className="field"><label htmlFor="ng-limit">Time limit</label>
        <Select id="ng-limit" value={limit} onChange={setLimit} options={limits.map((s) => ({ value: String(s), label: s >= 7200 ? `${Math.round(s / 3600)} hours` : seconds(s * 1000) }))} /></div>
      <Problem text={error} />
      <div className="row">
        <button type="submit" className="btn btn-primary" disabled={busy !== null}>{busy ? "Working…" : room.run_approval ? "Send for approval" : "Run it now"}</button>
        <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
      </div>
      <p className="small muted">{room.run_approval ? "Sending it counts as your group’s approval. It runs when the other group approves too." : "This room was agreed without approvals, so the program starts at once."}</p>
    </form>
  );
}

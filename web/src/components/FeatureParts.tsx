"use client";
// Parts of the registry-driven feature screens (FeatureScreen.tsx): the request form behind "create" buttons and item
// actions, the item action button, and the read-only view of an answer (an audit trail, a report, a one-time value).
import { useState, type FormEvent } from "react";
import type { Field, ItemAction } from "@/lib/features";
import { buildBody, fillBody, fillPath, tools, type Item } from "@/lib/api/tools";
import { http } from "@/lib/api/http";
import { account } from "@/lib/api";
import { chosenFile, collectValues, FieldInput, isRendered } from "./FormFields";

type Vars = Record<string, string | undefined>;

export function fmt(v: unknown): string {
  if (v === null || v === undefined || v === "") return "";
  if (Array.isArray(v)) return v.map(fmt).join(", ");
  if (typeof v === "object") {
    const entries = Object.entries(v as Record<string, unknown>);
    return entries.length ? entries.map(([k, x]) => `${k.replace(/_/g, " ")}: ${fmt(x)}`).join("; ") : "none";
  }
  if (typeof v === "boolean") return v ? "yes" : "no";
  return String(v);
}

/** `{item_<key>}` values for paths and bodies: the text and number fields of an item. */
export function itemVars(item: Item): Vars {
  const out: Vars = {};
  for (const [k, v] of Object.entries(item)) if (typeof v === "string" || typeof v === "number") out[`item_${k}`] = String(v);
  return out;
}

export function actionVisible(a: ItemAction, item: Item): boolean {
  return !a.showIf || a.showIf.values.includes((item[a.showIf.key] ?? null) as string | boolean | null);
}

const label = (k: string) => k.replace(/_/g, " ");
const isPlain = (v: unknown) => v === null || typeof v !== "object";

/** Read-only view of an API answer: a record as label/value rows, a list as one block per entry. Long text keeps
 * its line breaks; nothing is rendered as HTML. */
export function DataView({ data, depth = 0 }: { data: unknown; depth?: number }) {
  if (data === null || data === undefined || data === "") return <p className="muted small">Nothing here yet.</p>;
  if (isPlain(data)) return <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", margin: 0 }}>{fmt(data)}</p>;
  if (Array.isArray(data)) {
    if (data.length === 0) return <p className="muted small">Nothing here yet.</p>;
    if (data.every(isPlain)) return <p style={{ margin: 0, overflowWrap: "anywhere" }}>{data.map(fmt).join(", ")}</p>;
    return (
      <ul className="stack" style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {data.map((x, i) => <li key={i} style={{ borderTop: i ? "1px dotted var(--line-2, var(--border))" : undefined, paddingTop: i ? 8 : 0 }}><DataView data={x} depth={depth + 1} /></li>)}
      </ul>
    );
  }
  const entries = Object.entries(data as Record<string, unknown>);
  if (entries.length === 0) return <p className="muted small">Nothing here yet.</p>;
  return (
    <dl className="kv">
      {entries.map(([k, v]) => (
        <div key={k}>
          <dt>{label(k)}</dt>
          <dd style={{ overflowWrap: "anywhere" }}>
            {isPlain(v) ? <span style={{ whiteSpace: "pre-wrap" }}>{fmt(v) || "none"}</span>
              : depth >= 2 ? fmt(v)
              : <DataView data={v} depth={depth + 1} />}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function resultText(out: unknown): string {
  if (out && typeof out === "object") {
    const o = out as Record<string, unknown>;
    const text = o.answer ?? o.text ?? o.status;
    if (text) return fmt(text);
  }
  return "";
}

/** Fields marked `inPath` fill the path; the rest make the body. */
export function splitPathFields(fields: Field[], values: Record<string, unknown>): { pathVars: Vars; bodyFields: Field[] } {
  const pathVars: Vars = {};
  for (const f of fields) if (f.inPath && values[f.name] !== undefined) pathVars[f.name] = String(values[f.name]);
  return { pathVars, bodyFields: fields.filter((f) => !f.inPath && f.type !== "upload" && f.type !== "upload-raw") };
}

/** Query string for a GET form: only the values that were filled in. */
function withQuery(path: string, body: Record<string, unknown>): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(body)) if (v !== undefined && v !== null) qs.set(k, Array.isArray(v) ? v.join(",") : String(v));
  const s = qs.toString();
  return s ? `${path}${path.includes("?") ? "&" : "?"}${s}` : path;
}

/**
 * A form built from registry fields that sends one request. `saved`: the result joins a list on screen, so "Saved."
 * is enough; otherwise the answer's status or text is shown. `show`: the whole answer stays on screen (a one-time
 * token, a report). `onCancel` adds a Cancel button (item actions).
 */
export function RequestForm({ label: title, method, path, fields, vars, base, onDone, saved = false, show = false, danger = false, onCancel }: {
  label: string; method: string; path: string; fields: Field[]; vars: Vars; base?: Record<string, unknown>;
  onDone: () => void; saved?: boolean; show?: boolean; danger?: boolean; onCancel?: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [answer, setAnswer] = useState<unknown>(undefined);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    setBusy(true);
    setMsg(null);
    try {
      const { values, note } = await collectValues(fields, form);
      const needsMe = fields.some((f) => f.type === "admin-key" || JSON.stringify(f.fixed ?? "").includes("{me}"));
      const me = needsMe ? (await account.me()).user_id : undefined;
      const { pathVars, bodyFields } = splitPathFields(fields, values);
      const body = { ...(base ? (fillBody(base, vars) as Record<string, unknown>) : {}), ...buildBody(bodyFields, values, { ...vars, me }) };
      const url = fillPath(path, { ...vars, ...pathVars });
      const file = fields.find((f) => f.type === "upload" || f.type === "upload-raw");
      let out: unknown;
      if (file) {
        const chosen = chosenFile(form, file.name);
        if (!chosen) throw new Error(`${file.label}: choose a file`);
        if (file.type === "upload-raw") {
          out = await http.upload<unknown>(withQuery(url, body), new Blob([chosen], { type: "application/octet-stream" }));
        } else {
          const fd = new FormData();
          fd.append(file.name, chosen, (chosen as File).name || "file");
          out = await http.upload<unknown>(url, fd);
        }
      } else {
        out = method === "GET" ? await tools.get(withQuery(url, body))
          : await tools.send(method, url, method === "DELETE" && Object.keys(body).length === 0 ? undefined : body);
      }
      setMsg({ ok: true, text: [saved ? "Saved." : `Done. ${show ? "" : resultText(out)}`.trim(), note].filter(Boolean).join(" ") });
      if (show) setAnswer(out ?? null);
      form.reset();
      onDone();
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? plain(err.message) : "Something went wrong. Try again." });
    } finally {
      setBusy(false);
    }
  }
  const id = (n: string) => `${path}-${n}`.replace(/[^\w-]/g, "_");
  return (
    <form onSubmit={submit} className="stack" aria-label={title}>
      {fields.filter(isRendered).map((f) => (
        f.type === "checkbox" ? (
          <label key={f.name} className="check"><input type="checkbox" name={f.name} defaultChecked={f.initial !== "off"} /> {f.label}</label>
        ) : (
          <div key={f.name} className="field">
            <label htmlFor={id(f.name)}>{f.label}{f.required ? " *" : ""}</label>
            <FieldInput f={f} id={id(f.name)} describedBy={f.hint ? `${id(f.name)}-hint` : undefined} />
            {f.hint && <span id={`${id(f.name)}-hint`} className="hint">{f.hint}</span>}
          </div>
        )
      ))}
      <div className="row">
        <button type="submit" className={`btn ${danger ? "btn-danger" : "btn-primary"}`} disabled={busy}>{busy ? "Working…" : title}</button>
        {onCancel && <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>}
        {msg && <span role={msg.ok ? "status" : "alert"} className={msg.ok ? "small" : "small alert-error"}>{msg.text}</span>}
      </div>
      {answer !== undefined && <div role="region" aria-label={`${title}: answer`}><DataView data={answer} /></div>}
    </form>
  );
}

/** Words for the two answers every feature route can give that are not about the member's input. */
export function plain(message: string): string {
  if (message === "feature not enabled") return "This feature is not enabled on this server yet.";
  if (/^Missing (pid|ppid|id|group_id)$/.test(message)) return "Choose an item first.";
  const m = /^Missing (\w+)$/.exec(message);
  if (m) return `Fill in: ${m[1]!.replace(/_/g, " ")}.`;
  return message;
}

/** An item action. Prompts, forms and "are you sure" run inline (no browser pop-ups, which block the page and look
 * foreign). `show` keeps the answer under the buttons until it is closed. */
export function ActionButton({ a, id, item, vars, onDone }: { a: ItemAction; id: string; item: Item; vars: Vars; onDone: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [shown, setShown] = useState<unknown>(undefined);
  if (!actionVisible(a, item)) return null;
  const v = { ...vars, ...itemVars(item), id };
  async function run() {
    let body = a.body ? (fillBody(a.body, v) as Record<string, unknown>) : undefined;
    if (a.prompt) body = { ...body, [a.prompt.key]: answer };
    setBusy(true);
    try {
      const out = await tools.send(a.method ?? "POST", fillPath(a.path, v), body);
      setErr(null);
      setAsking(false);
      setAnswer("");
      if (a.openUrl) {
        const url = (out as Record<string, unknown> | undefined)?.[a.openUrl];
        if (typeof url === "string" && /^https:\/\//.test(url)) window.open(url, "_blank", "noopener,noreferrer");
        else throw new Error("No live session link yet");
      }
      if (a.show) setShown(out ?? null);
      // A read changes nothing: reloading the list would only close what was just opened.
      if ((a.method ?? "POST") !== "GET") onDone();
    } catch (e) {
      setErr(e instanceof Error ? plain(e.message) : "That did not work. Try again.");
    } finally {
      setBusy(false);
    }
  }
  if (shown !== undefined) {
    return (
      <div className="stack" role="region" aria-label={a.label} style={{ flexBasis: "100%" }}>
        <DataView data={shown} />
        <div><button type="button" className="btn btn-sm btn-ghost" onClick={() => setShown(undefined)}>Close {a.label.toLowerCase()}</button></div>
      </div>
    );
  }
  if (asking && a.fields) {
    return (
      <div style={{ flexBasis: "100%" }}>
        <RequestForm label={a.label} method={a.method ?? "POST"} path={a.path} fields={a.fields} vars={v} base={a.body} danger={a.danger} show={a.show}
          onCancel={() => setAsking(false)} onDone={() => { if ((a.method ?? "POST") !== "GET") onDone(); }} />
      </div>
    );
  }
  if (asking) {
    return (
      <form className="inline-ask" onSubmit={(e) => { e.preventDefault(); void run(); }} aria-label={a.label}>
        {a.prompt ? (
          <input aria-label={a.prompt.label} placeholder={a.prompt.label} value={answer} onChange={(e) => setAnswer(e.target.value)} autoFocus />
        ) : <span className="small">{a.label}?</span>}
        <button type="submit" className={`btn btn-sm${a.danger ? " btn-danger" : " btn-primary"}`} disabled={busy}>{busy ? "Working…" : a.danger ? `Yes, ${a.label.toLowerCase()}` : a.label}</button>
        <button type="button" className="btn btn-sm btn-ghost" onClick={() => { setAsking(false); setErr(null); }}>Cancel</button>
        {err && <span role="alert" className="small alert-error">{err}</span>}
      </form>
    );
  }
  return (
    <>
      <button type="button" className={`btn btn-sm${a.danger ? " btn-danger" : ""}`} disabled={busy}
        onClick={() => (a.prompt || a.danger || a.fields ? setAsking(true) : void run())}>{a.label}</button>
      {err && <span role="alert" className="small alert-error">{err}</span>}
    </>
  );
}

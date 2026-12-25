/**
 * Look at a chosen file on the seller's own device: what it is, how large the table is, and whether it keeps the claims
 * of the listing. The rules are those of the server's fixed script (services/agora/modules/lookthenpay/check_job.py), so
 * a seller finds out before a buyer pays. Nothing here is sent anywhere, and the real check still runs on the server.
 */
import type { Claim } from "@/lib/api/lookthenpay";

export const MAX_LOOK = 80 * 1024 * 1024;
const MAX_JSON = 32 * 1024 * 1024;
const MAX_ROW = 8 * 1024 * 1024;
const MAX_COLUMNS = 10_000;
const MISSING = new Set(["", "na", "n/a", "nan", "null", "none", "#n/a", "-"]);
const NUMBER = /^[+-]?(\d{1,40}(\.\d{0,40})?|\.\d{1,40})([eE][+-]?\d{1,3})?$/;
const DAY = /^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])([T ][0-9:.+Zz-]{4,32})?$/;
const MAGIC: [number[], string][] = [[[0x50, 0x4b, 3, 4], "zip"], [[0x1f, 0x8b], "gzip"], [[0x50, 0x41, 0x52, 0x31], "parquet"], [[0x25, 0x50, 0x44, 0x46, 0x2d], "pdf"],
  [[0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a], "png"], [[0xff, 0xd8, 0xff], "jpeg"], [[0x89, 0x48, 0x44, 0x46, 0x0d, 0x0a, 0x1a, 0x0a], "hdf5"],
  [[...new TextEncoder().encode("SQLite format 3"), 0], "sqlite"]];

export interface Look {
  /** csv, tsv, json, jsonl, or a known binary type; null when it could not be read. */
  format: string | null;
  /** Set for tables only. */
  rows?: number;
  columns?: string[];
  /** Every row has as many cells as the header. */
  even?: boolean;
  metrics?: Record<string, unknown>;
  /** Runs over every row, header left out. */
  each?: (row: (cells: string[]) => void) => void;
}

const missing = (s: string) => MISSING.has(s.trim().toLowerCase());
export function asNumber(s: string): number | null {
  const t = s.trim();
  if (!NUMBER.test(t)) return null;
  const f = Number(t);
  return Number.isFinite(f) ? f : null;
}

/** RFC 4180 rows, strict about quotes like the server; blank lines are skipped. Throws on anything unreadable. */
export function eachRow(text: string, sep: string, row: (cells: string[]) => void): void {
  let cells: string[] = [];
  let i = 0;
  const end = text.length;
  let from = 0;
  while (i <= end) {
    let cell = "";
    if (text[i] === '"') {
      i += 1;
      for (;;) {
        const q = text.indexOf('"', i);
        if (q < 0) throw new Error("a quote is never closed");
        cell += text.slice(i, q);
        if (text[q + 1] !== '"') { i = q + 1; break; }
        cell += '"';
        i = q + 2;
      }
      const c = text[i];
      if (i < end && c !== sep && c !== "\n" && c !== "\r") throw new Error("text after a closing quote");
    } else {
      let j = i;
      while (j < end && text[j] !== sep && text[j] !== "\n" && text[j] !== "\r") j += 1;
      cell = text.slice(i, j);
      i = j;
    }
    if (cell.includes("\0")) throw new Error("not text");
    const atEnd = i >= end;
    const newline = !atEnd && text[i] !== sep;
    cells.push(cell);
    if (i - from > MAX_ROW || cells.length > MAX_COLUMNS) throw new Error("a row is too large");
    if (atEnd || newline) {
      if (cells.length > 1 || cells[0] !== "") row(cells);
      cells = [];
      if (atEnd) return;
      i += text[i] === "\r" && text[i + 1] === "\n" ? 2 : 1;
      from = i;
      if (i >= end) return;
    } else i += 1;
  }
}

function table(text: string): Look {
  const first = /^[^\r\n]*/.exec(text)?.[0] ?? "";
  const sep = first.split("\t").length > first.split(",").length ? "\t" : ",";
  let columns: string[] | null = null;
  let rows = 0;
  let even = true;
  eachRow(text, sep, (cells) => {
    if (!columns) { columns = cells.map((c) => c.trim()); return; }
    rows += 1;
    if (cells.length !== columns.length) even = false;
  });
  if (!columns) throw new Error("no header");
  const found: string[] = columns;
  return {
    format: sep === "\t" ? "tsv" : "csv", rows, columns: found, even,
    each: (row) => { let head = true; eachRow(text, sep, (cells) => { if (head) head = false; else row(cells); }); },
  };
}

const asText = (v: unknown): string => (v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));

function objects(list: unknown[], format: string): Look {
  const columns = Object.keys((list[0] ?? {}) as object);
  const even = list.every((o) => { const k = Object.keys(o as object); return k.length === columns.length && k.every((x) => columns.includes(x)); });
  return { format, rows: list.length, columns, even, each: (row) => { for (const o of list) row(columns.map((c) => asText((o as Record<string, unknown>)[c]))); } };
}
/** JSON where a name appears twice in one object: programs disagree about which value counts, so the server refuses it. */
export function twice(text: string): boolean {
  const open: (Set<string> | null)[] = [];
  let key = false; // the next string is a name
  for (let i = 0; i < text.length; i += 1) {
    const c = text[i];
    if (c === '"') {
      const from = i;
      for (i += 1; text[i] !== '"'; i += 1) { if (i >= text.length) return false; if (text[i] === "\\") i += 1; }
      const names = open[open.length - 1];
      if (!key || !names) continue;
      const name = JSON.parse(text.slice(from, i + 1)) as string;
      if (names.has(name)) return true;
      names.add(name);
      key = false;
    } else if (c === "{") { open.push(new Set()); key = true; }
    else if (c === "[") { open.push(null); key = false; }
    else if (c === "}" || c === "]") { open.pop(); key = false; }
    else if (c === ",") key = !!open[open.length - 1];
  }
  return false;
}
const isObject = (v: unknown) => typeof v === "object" && v !== null && !Array.isArray(v);

function json(text: string): Look {
  const obj: unknown = JSON.parse(text);
  if (typeof obj !== "object" || obj === null) throw new Error("not a table");
  if (twice(text)) return { format: null };
  const rows = Array.isArray(obj) ? obj : (obj as { rows?: unknown }).rows ?? [];
  const metrics = (obj as { metrics?: unknown }).metrics;
  const look: Look = Array.isArray(rows) ? (rows.every(isObject) && rows.length ? objects(rows, "json") : { format: "json", rows: rows.length }) : { format: "json" };
  return isObject(metrics) ? { ...look, metrics: metrics as Record<string, unknown> } : look;
}
function jsonLines(text: string): Look {
  const rows = text.split("\n").filter((l) => l.trim()).map((l) => { const o = JSON.parse(l) as unknown; if (twice(l)) throw new Error("a name twice"); return o; });
  if (!rows.length || !rows.every(isObject)) throw new Error("not rows");
  return objects(rows, "jsonl");
}

/** What the file is. Never throws: an unreadable file has `format: null`. */
export function lookAt(bytes: Uint8Array): Look {
  const known = MAGIC.find(([magic]) => magic.every((b, i) => bytes[i] === b));
  if (known) return { format: known[1] };
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return { format: null };
  }
  const start = text.trimStart()[0];
  const readers = [...(start === "[" || start === "{") && bytes.length <= MAX_JSON ? [json] : [], ...(start === "{" ? [jsonLines] : []), table];
  for (const read of readers) {
    try {
      return read(text);
    } catch { /* the next kind of file */ }
  }
  return { format: null };
}

/** Does the file keep this claim? null: it cannot be told on this device. */
export function keeps(claim: Claim, look: Look, sha256: string): boolean | null {
  const p = claim.params;
  const isTable = look.rows !== undefined && look.rows > 0 && !!look.columns && !!look.each;
  const cells = (names: string[] | undefined, good: (s: string) => boolean): boolean => {
    if (!isTable) return false;
    // two columns of the same name: nobody could say which one is meant
    if (names?.some((c) => look.columns!.filter((x) => x === c).length !== 1)) return false;
    const at = names?.map((c) => look.columns!.indexOf(c));
    let fine = true;
    look.each!((row) => { if (fine) fine = (at ? at.map((i) => row[i] ?? "") : row).every(good); });
    return fine;
  };
  switch (claim.kind) {
    case "row_count_at_least": return (look.rows ?? -1) >= (p.min ?? 0);
    case "row_count_at_most": return look.rows !== undefined && look.rows <= (p.max ?? 0);
    case "columns_include": return (p.columns ?? []).every((c) => look.columns?.includes(c));
    case "rows_complete": return isTable && !!look.even;
    case "no_missing_values": return cells(p.columns, (s) => !missing(s));
    case "column_range": return cells([p.column ?? ""], (s) => {
      if (missing(s)) return true;
      const v = asNumber(s);
      return v !== null && v >= (p.min ?? -Infinity) && v <= (p.max ?? Infinity);
    });
    case "column_type": return cells([p.column ?? ""], (s) => {
      if (missing(s)) return true;
      if (p.type === "date") return DAY.test(s.trim());
      const v = asNumber(s);
      return v !== null && (p.type !== "integer" || Number.isInteger(v));
    });
    case "allowed_values": { const set = new Set(p.values ?? []); return cells([p.column ?? ""], (s) => missing(s) || set.has(s.trim())); }
    case "unique_values": { const seen = new Set<string>(); return cells([p.column ?? ""], (s) => { const t = s.trim(); if (seen.has(t)) return false; seen.add(t); return true; }); }
    case "no_formulas": {
      const plain = (s: string) => !(s !== "" && "=+-@\t\r".includes(s[0]!) && asNumber(s) === null && !missing(s));
      return cells(undefined, plain) && look.columns!.every(plain);
    }
    case "format_is": return look.format === p.format;
    case "sha256_equals": return p.sha256 === sha256;
    case "metric_at_least": case "metric_at_most": {
      const v = look.metrics?.[p.metric ?? ""];
      return typeof v === "number" && (claim.kind === "metric_at_least" ? v >= (p.min ?? 0) : v <= (p.max ?? 0));
    }
  }
}

/** Claims this file keeps, offered as one-tap suggestions (without ids). */
export function suggest(look: Look): Omit<Claim, "id">[] {
  const out: Omit<Claim, "id">[] = [];
  if (look.rows) out.push({ kind: "row_count_at_least", params: { min: look.rows } });
  if (look.columns?.length && look.columns.length <= 50) out.push({ kind: "columns_include", params: { columns: look.columns } });
  if (look.format) out.push({ kind: "format_is", params: { format: look.format } });
  for (const kind of ["no_missing_values", "rows_complete", "no_formulas"] as const) {
    if (look.each && keeps({ id: "x", kind, params: {} }, look, "")) out.push({ kind, params: {} });
  }
  for (const [metric, v] of Object.entries(look.metrics ?? {}).slice(0, 3)) if (typeof v === "number") out.push({ kind: "metric_at_least", params: { metric, min: v } });
  return out;
}

export async function readFile(file: Blob): Promise<Uint8Array> {
  return new Uint8Array(typeof file.arrayBuffer === "function" ? await file.arrayBuffer() : await new Response(file).arrayBuffer());
}

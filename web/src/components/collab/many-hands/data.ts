// The data fields of a study: the builder's rows, typed values, the same checks the server makes, and CSV.
import type { DataSchema, FieldSpec, FieldType, Row, RowError, Value } from "./api";

export const TYPE_LABELS: Record<FieldType, string> = {
  number: "Number", integer: "Whole number", string: "Text", boolean: "Yes or no", enum: "One of a list",
};
export const MAX_FIELDS = 100;
export const MAX_ROWS = 10_000;
const MAX_ERRORS = 100;

export interface FieldDraft { key: number; name: string; type: FieldType; required: boolean; help: string; min: string; max: string; maxLength: string; choices: string }

let seq = 0;
export const blankField = (over: Partial<FieldDraft> = {}): FieldDraft =>
  ({ key: ++seq, name: "", type: "number", required: true, help: "", min: "", max: "", maxLength: "", choices: "", ...over });

/** The fields in the order the proposer wrote them. */
export function fieldList(schema: DataSchema | undefined): [string, FieldSpec][] {
  const fields = schema?.fields ?? {};
  const names = [...new Set([...(schema?.order ?? []).filter((n) => Object.hasOwn(fields, n)), ...Object.keys(fields)])];
  return names.map((n) => [n, fields[n]!]);
}

export function draftsFrom(schema: DataSchema | undefined): FieldDraft[] {
  const out = fieldList(schema).map(([name, f]) => blankField({
    name, type: f.type, required: f.required ?? true, help: f.help ?? "", min: f.min?.toString() ?? "", max: f.max?.toString() ?? "",
    maxLength: f.max_length?.toString() ?? "", choices: (f.values ?? []).join("\n"),
  }));
  return out.length ? out : [blankField()];
}

const choicesOf = (s: string) => s.split("\n").map((x) => x.trim()).filter(Boolean);

/** The data format to send, or what to fix first. */
export function schemaFrom(drafts: FieldDraft[], maxRows: string): { schema: DataSchema; problem: string | null } {
  const fields: Record<string, FieldSpec> = {};
  const seen = new Set<string>();
  const fail = (problem: string) => ({ schema: { fields }, problem });
  for (const [i, d] of drafts.entries()) {
    const name = d.name.trim();
    if (!name) return fail(`Field ${i + 1} needs a name.`);
    if (seen.has(name.toLowerCase())) return fail(`Two fields are called "${name}".`);
    seen.add(name.toLowerCase());
    const f: FieldSpec = { type: d.type, required: d.required };
    if (d.help.trim()) f.help = d.help.trim();
    if (d.type === "number" || d.type === "integer") {
      for (const k of ["min", "max"] as const) {
        if (!d[k].trim()) continue;
        const n = Number(d[k]);
        if (!Number.isFinite(n)) return fail(`"${name}": the ${k === "min" ? "lowest" : "highest"} value must be a number.`);
        f[k] = n;
      }
      if (f.min !== undefined && f.max !== undefined && f.min > f.max) return fail(`"${name}": the lowest value is above the highest.`);
    }
    if (d.type === "string" && d.maxLength.trim()) f.max_length = Number(d.maxLength);
    if (d.type === "enum") {
      f.values = [...new Set(choicesOf(d.choices))];
      if (!f.values.length) return fail(`"${name}": list the choices, one per line.`);
    }
    fields[name] = f;
  }
  const schema: DataSchema = { fields };
  if (maxRows.trim()) schema.max_rows = Number(maxRows);
  return { schema, problem: null };
}

export function limitsOf(f: FieldSpec): string {
  if (f.type === "enum") return (f.values ?? []).join(", ");
  if (f.type === "string") return `up to ${f.max_length ?? 2000} characters`;
  if (f.type === "boolean") return "yes or no";
  if (f.min !== undefined && f.max !== undefined) return `${f.min} to ${f.max}`;
  if (f.min !== undefined) return `${f.min} or more`;
  if (f.max !== undefined) return `${f.max} or less`;
  return "any";
}

const NUMBER = /^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$/;
const YES = ["yes", "true", "1"];
const NO = ["no", "false", "0"];

/** One typed cell: the value to send, or why it is wrong. An empty cell is left out. */
export function readCell(f: FieldSpec, raw: string): { value?: Value; problem?: string } {
  const s = raw.trim();
  if (!s) return f.required ?? true ? { problem: "missing" } : {};
  if (f.type === "number" || f.type === "integer") {
    const n = Number(s);
    if (!NUMBER.test(s) || !Number.isFinite(n) || Math.abs(n) > 1e15) return { problem: `"${s.slice(0, 30)}" is not a number` };
    if (f.type === "integer" && !Number.isInteger(n)) return { problem: "expected a whole number" };
    if (f.min !== undefined && n < f.min) return { problem: `below the minimum of ${f.min}` };
    if (f.max !== undefined && n > f.max) return { problem: `above the maximum of ${f.max}` };
    return { value: n };
  }
  if (f.type === "boolean") {
    const low = s.toLowerCase();
    if (YES.includes(low)) return { value: true };
    return NO.includes(low) ? { value: false } : { problem: "expected yes or no" };
  }
  if (f.type === "enum") return (f.values ?? []).includes(s) ? { value: s } : { problem: `must be one of: ${(f.values ?? []).join(", ")}` };
  const max = f.max_length ?? 2000;
  return s.length > max ? { problem: `longer than ${max} characters` } : { value: s };
}

export type Cells = Record<string, string>;

export function readRows(schema: DataSchema, cells: Cells[]): { rows: Row[]; errors: RowError[] } {
  const rows: Row[] = [];
  const errors: RowError[] = [];
  const max = schema.max_rows ?? MAX_ROWS;
  if (!cells.length) return { rows, errors: [{ row: null, field: null, message: "add at least one row of data" }] };
  if (cells.length > max) return { rows, errors: [{ row: null, field: null, message: `too many rows (max ${max})` }] };
  cells.forEach((c, i) => {
    const row: Row = {};
    for (const [name, f] of fieldList(schema)) {
      const { value, problem } = readCell(f, c[name] ?? "");
      if (problem && errors.length < MAX_ERRORS) errors.push({ row: i + 1, field: name, message: problem });
      if (value !== undefined) row[name] = value;
    }
    rows.push(row);
  });
  return { rows, errors };
}

/** Comma, semicolon or tab separated text (a paste from a spreadsheet), with quoted cells. */
export function parseTable(text: string): string[][] {
  const src = text.replace(/^\uFEFF/, "");
  const first = src.split(/\r?\n/, 1)[0] ?? "";
  const sep = first.includes("\t") ? "\t" : first.split(";").length > first.split(",").length ? ";" : ",";
  const out: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < src.length; i++) {
    const c = src[i]!;
    if (quoted) {
      if (c === '"' && src[i + 1] === '"') { cell += '"'; i++; }
      else if (c === '"') quoted = false;
      else cell += c;
    } else if (c === '"' && cell === "") quoted = true;
    else if (c === sep) { row.push(cell); cell = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && src[i + 1] === "\n") i++;
      out.push([...row, cell]);
      row = [];
      cell = "";
    } else cell += c;
  }
  if (cell !== "" || row.length) out.push([...row, cell]);
  return out.filter((r) => r.some((x) => x.trim()));
}

/** CSV with a header line of field names (any order, any letter case). */
export function cellsFromCsv(schema: DataSchema, text: string): { cells: Cells[]; problem: string | null } {
  const [header, ...body] = parseTable(text);
  if (!header || !body.length) return { cells: [], problem: "Put the field names on the first line and at least one row under it." };
  const byLower = new Map(fieldList(schema).map(([n]) => n).map((n) => [n.toLowerCase(), n]));
  const names: string[] = [];
  for (const h of header) {
    const name = byLower.get(h.trim().toLowerCase());
    if (!name) return { cells: [], problem: `The column "${h.trim().slice(0, 40)}" is not a field of this study.` };
    if (names.includes(name)) return { cells: [], problem: `The column "${name}" appears twice.` };
    names.push(name);
  }
  const missing = fieldList(schema).filter(([n, f]) => (f.required ?? true) && !names.includes(n)).map(([n]) => n);
  if (missing.length) return { cells: [], problem: `Missing column: ${missing.join(", ")}.` };
  const long = body.findIndex((r) => r.slice(names.length).some((x) => x.trim()));
  if (long >= 0) return { cells: [], problem: `Row ${long + 1} has more cells than there are columns.` };
  return { cells: body.map((r) => Object.fromEntries(names.map((n, i) => [n, r[i] ?? ""]))), problem: null };
}

const quote = (s: string) => (/[",;\t\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s);
export const csvHeader = (schema: DataSchema) => fieldList(schema).map(([n]) => quote(n)).join(",") + "\n";
export const errorText = (e: RowError) => `${e.row ? `Row ${e.row}: ` : ""}${e.field ? `${e.field}: ` : ""}${e.message}`;

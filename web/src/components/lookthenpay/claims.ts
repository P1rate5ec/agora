/** Claims in plain words: the same sentences as services/agora/modules/lookthenpay/claims.py `describe`. */
import type { Claim, ClaimKind } from "@/lib/api/lookthenpay";

export const FORMAT_WORDS: Record<string, string> = {
  csv: "CSV table", tsv: "TSV table", json: "JSON", jsonl: "JSON Lines", parquet: "Parquet", zip: "ZIP archive", gzip: "GZIP file", pdf: "PDF",
  png: "PNG picture", jpeg: "JPEG picture", hdf5: "HDF5 file", sqlite: "SQLite database",
};
export const TYPE_WORDS: Record<string, string> = { number: "a number", integer: "a whole number", date: "a date (YYYY-MM-DD)" };

const n = (v: number) => (Number.isInteger(v) ? v.toLocaleString("en-US") : String(v));
function quoted(names: string[]): string {
  return names.slice(0, 8).map((x) => `“${x}”`).join(", ") + (names.length > 8 ? ` and ${names.length - 8} more` : "");
}

export function describeClaim(a: Pick<Claim, "kind" | "params">): string {
  const p = a.params;
  switch (a.kind) {
    case "row_count_at_least": return `Has at least ${n(p.min ?? 0)} rows`;
    case "row_count_at_most": return `Has at most ${n(p.max ?? 0)} rows`;
    case "columns_include": return `Contains the columns ${quoted(p.columns ?? [])}`;
    case "rows_complete": return "Every row has every column";
    case "no_missing_values": return p.columns?.length ? `No missing values in ${quoted(p.columns)}` : "No missing values anywhere";
    case "column_range": {
      const span = p.min !== undefined && p.max !== undefined ? `between ${n(p.min)} and ${n(p.max)}` : p.min !== undefined ? `${n(p.min)} or higher` : `${n(p.max ?? 0)} or lower`;
      return `Every value in “${p.column}” is ${span}`;
    }
    case "column_type": return `Every value in “${p.column}” is ${TYPE_WORDS[p.type ?? ""] ?? p.type}`;
    case "allowed_values": return `“${p.column}” holds only ${quoted(p.values ?? [])}`;
    case "unique_values": return `No repeated values in “${p.column}”`;
    case "no_formulas": return "No spreadsheet formulas in the cells";
    case "format_is": return `The file is a ${FORMAT_WORDS[p.format ?? ""] ?? p.format}${["csv", "tsv", "json", "jsonl"].includes(p.format ?? "") ? "" : ", judged by its first bytes only"}`;
    case "sha256_equals": return `The file's checksum is ${(p.sha256 ?? "").slice(0, 12)}…`;
    case "metric_at_least": return `The result “${p.metric}” in the file is at least ${n(p.min ?? 0)}`;
    case "metric_at_most": return `The result “${p.metric}” in the file is at most ${n(p.max ?? 0)}`;
  }
}

/** A sentence that says what a kind of claim is for, under the picker. */
export const CLAIM_HELP: Record<ClaimKind, string> = {
  row_count_at_least: "The header is not counted.",
  row_count_at_most: "The header is not counted.",
  columns_include: "The names must match the header exactly.",
  rows_complete: "No row is shorter or longer than the header.",
  no_missing_values: "Empty cells, NA, NaN, null, none and “-” count as missing. Leave the columns empty to cover the whole table.",
  column_range: "Fill in the lowest value, the highest value, or both. Empty cells are not looked at.",
  column_type: "Empty cells are not looked at.",
  allowed_values: "One value per line. Empty cells are not looked at.",
  unique_values: "Useful for ids. Two empty cells count as a repeat.",
  no_formulas: "Nothing in the table can run when it is opened in a spreadsheet program.",
  format_is: "Read from the content of the file, not from its name. Tables and JSON are read in full; of other kinds only the first bytes are looked at.",
  sha256_equals: "",
  metric_at_least: "For JSON files with a “metrics” part, for example {\"metrics\": {\"accuracy\": 0.93}}.",
  metric_at_most: "For JSON files with a “metrics” part, for example {\"metrics\": {\"error\": 0.07}}.",
};
/** Kinds a seller picks from. The checksum is always proven when the file is handed over, so it is not offered. */
export const OFFERED: ClaimKind[] = ["row_count_at_least", "row_count_at_most", "columns_include", "no_missing_values", "rows_complete",
  "column_range", "column_type", "allowed_values", "unique_values", "no_formulas", "format_is", "metric_at_least", "metric_at_most"];

/** A free claim id for a new claim ("a1", "a2"...). */
export function freeId(claims: Claim[]): string {
  let i = claims.length + 1;
  while (claims.some((c) => c.id === `a${i}`)) i += 1;
  return `a${i}`;
}

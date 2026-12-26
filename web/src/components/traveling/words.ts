import type { ColumnType, Manifest, PackageRow, PackageStatus } from "@/lib/api/traveling";

export const STATUS: Record<PackageStatus, string> = {
  submitted: "Waiting for review", approved: "Approved", ran: "Result to check", released: "Result released", result_rejected: "Result not released",
  rejected: "Declined", withdrawn: "Withdrawn", closed: "Closed by the data's group", expired: "Ran out of time",
};
export const OVER: Partial<Record<PackageStatus, string>> = {
  rejected: "The data's group said no. The code was deleted and never ran.",
  result_rejected: "The data's group decided not to release the result. The rows and the code were deleted.",
  withdrawn: "The sender took it back. The code and anything not released were deleted.",
  closed: "The data's group closed it. The code and anything not released were deleted.",
  expired: "It took too long. The code and anything not released were deleted.",
};
export const HISTORY: Record<string, string> = {
  submitted: "sent the request", archive_uploaded: "added the code", approved: "approved the code", rejected: "declined it", ran: "ran the code",
  result_released: "released the result", result_rejected: "did not release the result", withdrawn: "took it back", closed: "closed it", expired: "closed it: time ran out",
};
export const TYPES: { value: ColumnType; label: string; help: string }[] = [
  { value: "count", label: "Count of records", help: "How many records are behind the row. Small groups are hidden with it." },
  { value: "category", label: "Label", help: "A short label such as a region or an age band." },
  { value: "float", label: "Number with decimals", help: "Such as an average or a score." },
  { value: "int", label: "Whole number", help: "Any other whole number." },
  { value: "bool", label: "Yes or no", help: "" },
  { value: "text", label: "Free text", help: "Can carry anything, so the data's group may well refuse it." },
];
export const typeLabel = (t: ColumnType) => TYPES.find((x) => x.value === t)?.label ?? t;
export const LANGUAGE: Record<string, string> = { python: "Python", r: "R", julia: "Julia" };
export const groupName = (p: PackageRow) => p.owner_group_name ?? "the data's group";
/** Who is on the other side, seen from the viewer. */
export const otherName = (p: PackageRow) => (p.viewer_role === "requester" ? groupName(p) : p.requester_name);
/** "Mean score" as the name the code has to print. */
export const machineName = (t: string) => t.normalize("NFKD").replace(/[^A-Za-z0-9]+/g, "_").replace(/^[^A-Za-z]+/, "").slice(0, 64).replace(/_+$/, "").toLowerCase();
export const sampleOutput = (m: Manifest) => JSON.stringify({
  columns: m.output_schema.columns.map((c) => c.name),
  rows: [m.output_schema.columns.map((c) => (c.type === "category" ? c.values?.[0] ?? "north" : c.type === "text" ? "text" : c.type === "bool" ? true : c.type === "float" ? 3.2 : 41))],
});

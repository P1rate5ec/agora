/** Where a notification of the evidence tools (Seals, Contribution ledger, IP registry, Clean Title) leads. */
export function evidenceLink(kind: string, data: Record<string, unknown>): string | null {
  const id = (k: string) => (typeof data[k] === "string" && data[k] ? encodeURIComponent(data[k]) : null);
  const [module] = kind.split(".");
  if (module === "seal") return id("seal_id") ? `/seals/${id("seal_id")}` : "/seals";
  if (module === "ledger") return id("agreement_id") ? `/ledger/agreements/${id("agreement_id")}` : id("group_id") ? `/ledger?group=${id("group_id")}` : "/ledger";
  if (kind === "ipregistry.title_removed") return "/ip-registry";  // the page may be closed to someone who left it
  if (module === "ipregistry") return id("title_id") ? `/ip-registry/titles/${id("title_id")}` : id("record_id") ? `/ip-registry/records/${id("record_id")}` : "/ip-registry";
  if (module === "cleantitle") return id("report_id") ? `/clean-title/${id("report_id")}` : "/clean-title";
  return null;
}

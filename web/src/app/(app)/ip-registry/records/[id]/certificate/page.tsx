"use client";
import { useParams } from "next/navigation";
import { Certificate } from "@/components/ipregistry/Certificate";
import { licenceName } from "@/components/ipregistry/words";
import { Async, PageHeader } from "@/components/ui";
import { ITEM_LABEL, ipregistry } from "@/lib/api/ipregistry";
import s from "@/components/evidence/evidence.module.css";
import { formatAbsolute } from "@/lib/format";
import { useApi } from "@/lib/useApi";

const SAID = { confirmed: "confirmed", waiting: "asked, no answer yet", named: "named by the owner, no account" } as const;

export default function RecordCertificatePage() {
  const { id } = useParams<{ id: string }>();
  const state = useApi(() => ipregistry.exportRecord(id), [id]);
  return (
    <>
      <div className={s.noPrint}><PageHeader title="Page to print" back={{ href: `/ip-registry/records/${encodeURIComponent(id)}`, label: "Record" }} /></div>
      <Async state={state}>{({ record: r }) => <Certificate d={{ heading: "Record of a file and its time", title: r.title, statement: r.statement, peopleTitle: "Who worked on it",
        rows: [["Kind", ITEM_LABEL[r.kind]], ["Registered by", r.owner_name], ["Registered", formatAbsolute(r.created_at)], ["Terms", r.license === "custom" ? r.license_text || "Own terms" : licenceName(r.license)], ...(r.description ? [["Description", r.description] as [string, string]] : [])],
        people: r.contributors.map((c) => `${c.display_name}${c.roles.length ? `: ${c.roles.join(", ")}` : ""} (${SAID[c.state]})`), versions: r.versions ?? [] }} />}</Async>
    </>
  );
}

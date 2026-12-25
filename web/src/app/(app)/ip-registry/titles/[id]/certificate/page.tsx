"use client";
import { useParams } from "next/navigation";
import { Certificate } from "@/components/ipregistry/Certificate";
import { percent } from "@/components/ipregistry/fields";
import { licenceName } from "@/components/ipregistry/words";
import { Async, PageHeader } from "@/components/ui";
import { ITEM_LABEL, titles } from "@/lib/api/ipregistry";
import s from "@/components/evidence/evidence.module.css";
import { formatAbsolute } from "@/lib/format";
import { useApi } from "@/lib/useApi";

const SAID = { confirmed: "confirmed", waiting: "asked, no answer yet", named: "named only, confirmed nothing here" } as const;

export default function TitleCertificatePage() {
  const { id } = useParams<{ id: string }>();
  const state = useApi(() => titles.get(id), [id]);
  return (
    <>
      <div className={s.noPrint}><PageHeader title="Page to print" back={{ href: `/ip-registry/titles/${encodeURIComponent(id)}`, label: "Title" }} /></div>
      <Async state={state}>{(t) => <Certificate d={{ heading: "Claims recorded on Agora", title: t.title, statement: t.statement, peopleTitle: "Claimed shares",
        rows: [["Kind", ITEM_LABEL[t.item_kind]], ["Status", { asserted: "Claimed, not confirmed by everyone", confirmed: "Confirmed by everyone listed with an account", disputed: "Disputed" }[t.status]], ["Made by", t.created_by_name], ["Made", formatAbsolute(t.created_at)],
          ["Terms", t.terms ? t.terms.licence_name : "None"], ...(t.ownership_basis ? [["Reason given", t.ownership_basis] as [string, string]] : [])],
        people: t.owners.map((o) => `${percent(o.share_bps)}% ${o.display_name || o.name} (${SAID[o.state]})`),
        sections: [{ title: "Built from", lines: t.derived_from.map((e) => (e.parent ? `${e.parent.title} (on Agora)` : `${e.external?.name || e.external?.url}: ${licenceName(e.licence)}`)) }], versions: t.versions }} />}</Async>
    </>
  );
}

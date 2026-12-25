"use client";
import { useParams } from "next/navigation";
import { AgreementView } from "@/components/ledger/AgreementView";
import { Async, PageHeader } from "@/components/ui";
import { ledger } from "@/lib/api/ledger";
import { useApi } from "@/lib/useApi";

export default function AgreementPage() {
  const { id } = useParams<{ id: string }>();
  const a = useApi(() => ledger.agreement(id), [id]);
  const t = useApi(() => ledger.template(), [], { key: ["ledger", "template"] });
  return (
    <>
      <PageHeader title={a.data?.title ?? "Agreement"} back={{ href: "/ledger", label: "Contribution ledger" }} />
      <Async state={{ data: a.data && t.data ? { a: a.data, t: t.data } : undefined, error: a.error ?? t.error, loading: a.loading || t.loading, reload: () => { a.reload(); t.reload(); } }}>
        {(x) => <AgreementView a={x.a} t={x.t} onChange={a.setData} />}
      </Async>
    </>
  );
}

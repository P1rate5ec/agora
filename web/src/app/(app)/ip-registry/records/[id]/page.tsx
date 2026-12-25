"use client";
import { useParams } from "next/navigation";
import { RecordDetail } from "@/components/ipregistry/RecordDetail";
import { Async, PageHeader } from "@/components/ui";
import { ipregistry } from "@/lib/api/ipregistry";
import { useApi } from "@/lib/useApi";

export default function RecordPage() {
  const { id } = useParams<{ id: string }>();
  const r = useApi(() => ipregistry.record(id), [id]);
  const settings = useApi(() => ipregistry.settings(), [], { key: ["ip", "settings"] });
  return (
    <>
      <PageHeader title={r.data?.title ?? "Record"} back={{ href: "/ip-registry", label: "IP registry" }} />
      <Async state={{ data: r.data && settings.data ? { r: r.data, s: settings.data } : undefined, error: r.error ?? settings.error, loading: r.loading || settings.loading, reload: () => { r.reload(); settings.reload(); } }}>
        {(x) => <RecordDetail r={x.r} settings={x.s} onChange={r.setData} />}
      </Async>
    </>
  );
}

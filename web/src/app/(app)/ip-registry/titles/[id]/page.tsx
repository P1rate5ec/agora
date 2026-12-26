"use client";
import { useParams } from "next/navigation";
import { TitleDetail } from "@/components/ipregistry/TitleDetail";
import { Async, PageHeader } from "@/components/ui";
import { account } from "@/lib/api/account";
import { ipregistry, titles } from "@/lib/api/ipregistry";
import { useApi } from "@/lib/useApi";

export default function TitlePage() {
  const { id } = useParams<{ id: string }>();
  const t = useApi(() => titles.get(id), [id]);
  const rest = useApi(async () => { const [settings, me] = await Promise.all([ipregistry.settings(), account.me()]); return { settings, me }; }, []);
  return (
    <>
      <PageHeader title={t.data?.title ?? "Title"} back={{ href: "/ip-registry", label: "IP registry" }} />
      <Async state={{ data: t.data && rest.data ? { t: t.data, ...rest.data } : undefined, error: t.error ?? rest.error, loading: t.loading || rest.loading, reload: () => { t.reload(); rest.reload(); } }}>
        {(x) => <TitleDetail t={x.t} settings={x.settings} meId={x.me.user_id} reload={t.reload} />}
      </Async>
    </>
  );
}

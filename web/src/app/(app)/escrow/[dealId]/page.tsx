"use client";
import { useParams, useRouter } from "next/navigation";
import { escrow } from "@/lib/api/escrow";
import { useApi } from "@/lib/useApi";
import { DealCard } from "@/components/escrow/DealCard";
import { PageHeader } from "@/components/ui";
import { Skeleton, ErrorState } from "@/components/kit";

const BACK = { href: "/escrow", label: "Deals" };

export default function DealPage() {
  const { dealId } = useParams<{ dealId: string }>();
  const router = useRouter();
  const deal = useApi(() => escrow.get(dealId), [dealId]);
  return (
    <>
      {deal.error ? <><PageHeader title="Deal" back={BACK} /><ErrorState message={deal.error === "deal not found" ? "There is no such deal, or it is not yours to see." : deal.error} onRetry={deal.reload} /></>
        : !deal.data ? <><PageHeader title="Deal" back={BACK} /><Skeleton variant="card" count={2} label="Loading deal" /></>
        : <DealCard deal={deal.data} onChange={deal.setData} onGone={() => router.push("/escrow")} />}
    </>
  );
}

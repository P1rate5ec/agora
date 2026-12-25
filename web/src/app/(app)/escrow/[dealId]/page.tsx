"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { escrow } from "@/lib/api/escrow";
import { useApi } from "@/lib/useApi";
import { DealCard } from "@/components/escrow/DealCard";
import { PreviewTag } from "@/components/FeatureScreen";
import { Skeleton, ErrorState } from "@/components/kit";

export default function DealPage() {
  const { dealId } = useParams<{ dealId: string }>();
  const router = useRouter();
  const deal = useApi(() => escrow.get(dealId), [dealId]);
  return (
    <>
      <div className="spread esc-back"><Link href="/escrow">← All deals</Link><PreviewTag /></div>
      {deal.error ? <><h1>Deal</h1><ErrorState message={deal.error === "deal not found" ? "There is no such deal, or it is not yours to see." : deal.error} onRetry={deal.reload} /></>
        : !deal.data ? <Skeleton variant="card" count={2} label="Loading deal" />
        : <DealCard deal={deal.data} onChange={deal.setData} onGone={() => router.push("/escrow")} />}
    </>
  );
}

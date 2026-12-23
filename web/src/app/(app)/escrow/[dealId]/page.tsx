"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { escrow } from "@/lib/api/escrow";
import { useApi } from "@/lib/useApi";
import { DealCard } from "@/components/escrow/DealCard";
import { ItemSections, PreviewTag } from "@/components/FeatureScreen";
import { ITEM_PAGES } from "@/lib/features-more";
import { Skeleton, ErrorState } from "@/components/kit";

export default function DealPage() {
  const { dealId } = useParams<{ dealId: string }>();
  const deal = useApi(() => escrow.get(dealId), [dealId]);
  return (
    <>
      <div className="spread" style={{ marginBottom: 16 }}><Link href="/escrow">← All deals</Link><PreviewTag /></div>
      {deal.error ? <ErrorState message={deal.error} onRetry={deal.reload} />
        : deal.loading || !deal.data ? <Skeleton variant="card" count={2} label="Loading deal" />
        : (
          <>
            <DealCard deal={deal.data} onChange={deal.setData} />
            <details style={{ marginTop: 24 }}>
              <summary>Arbiter, group vote, history and evidence</summary>
              <div style={{ marginTop: 12 }}><ItemSections sections={ITEM_PAGES["escrow-deal"]!} id={dealId} label="More for this deal" /></div>
            </details>
          </>
        )}
    </>
  );
}

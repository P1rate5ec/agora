"use client";
import { Suspense } from "react";
import Link from "next/link";
import { PreviewTag } from "@/components/FeatureScreen";
import { Skeleton } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { Market } from "@/components/lookthenpay/Market";

export default function LookThenPayPage() {
  return (
    <>
      <PageHeader title="Look Then Pay" subtitle="Buy data and models whose claims are checked before the seller is paid."
        actions={<><PreviewTag /><Link className="btn btn-primary btn-sm" href="/look-then-pay/new">List a file</Link></>} />
      <Suspense fallback={<Skeleton variant="card" count={2} />}><Market /></Suspense>
    </>
  );
}

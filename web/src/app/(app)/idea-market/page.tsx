"use client";
import { Suspense } from "react";
import Link from "next/link";
import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { Skeleton } from "@/components/kit";
import { IdeaMarketTabs } from "@/components/ideamarket/Market";

export default function IdeaMarketPage() {
  return (
    <>
      <PageHeader title="Idea Market" subtitle="Post an idea, find builders. Only the teaser is public."
        actions={<><PreviewTag /><Link className="btn btn-primary btn-sm" href="/idea-market/new">Post an idea</Link></>} />
      <Suspense fallback={<Skeleton variant="card" count={2} />}><IdeaMarketTabs /></Suspense>
    </>
  );
}

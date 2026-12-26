"use client";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Skeleton, toast } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { PostRequest } from "@/components/missingpiece/PostRequest";

/** /missing-piece/new?title=...: other screens can link here with a first line filled in. */
export default function NewMissingPiecePage() {
  return <Suspense fallback={<Skeleton variant="field" count={4} />}><New /></Suspense>;
}

function New() {
  const router = useRouter();
  const title = useSearchParams().get("title") ?? "";
  return (
    <div className="mp">
      <PageHeader title="Post a missing piece" topBarTitle="New request" back={{ href: "/missing-piece?tab=mine", label: "Missing Piece" }}
        subtitle="Describe one thing you are stuck on. We ask the people who may know." />
      <PostRequest initialTitle={title} onCancel={() => router.push("/missing-piece?tab=mine")}
        onDone={(r) => {
          toast({ message: r.asked ? `Posted. We asked ${r.asked} ${r.asked === 1 ? "person" : "people"}.` : "Posted. We are looking for the right people.", tone: "success" });
          router.push(`/missing-piece/${encodeURIComponent(r.id)}`);
        }} />
    </div>
  );
}

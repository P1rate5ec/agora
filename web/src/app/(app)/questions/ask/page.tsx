"use client";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { groups } from "@/lib/api";
import { invalidate } from "@/lib/queryCache";
import { useQuery } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { Skeleton, toast } from "@/components/kit";
import { AskForm } from "@/components/questions/AskForm";

/** /questions/ask?c=<community>: ask a new question, on a focused page of its own. */
export default function AskPage() {
  return (
    <Suspense fallback={<Skeleton variant="field" count={4} />}>
      <Ask />
    </Suspense>
  );
}

function Ask() {
  const router = useRouter();
  const c = useSearchParams().get("c") ?? "";
  const mine = useQuery(["groups", "mine"], () => groups.mine());
  const options = (mine.data ?? []).map((g) => ({ id: g.id, name: g.name }));
  const back = c ? `/questions?c=${encodeURIComponent(c)}` : "/questions";
  return (
    <div className="q-ask-page">
      <Link href={back} className="q-back small">← Questions</Link>
      <PageHeader title="Ask a question" topBarTitle="Ask" subtitle="Open-ended is welcome. Members answer, vote and discuss in threads." />
      <AskForm defaultCommunity={c} groups={options} onCancel={() => router.push(back)}
        onSaved={(q) => { invalidate(["questions"]); toast({ message: "Posted.", tone: "success" }); router.push(`/questions/${encodeURIComponent(q.id)}`); }} />
    </div>
  );
}

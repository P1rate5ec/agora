"use client";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { groups } from "@/lib/api";
import { invalidate } from "@/lib/queryCache";
import { useQuery } from "@/lib/useApi";
import { PageHeader } from "@/components/ui";
import { AskForm } from "@/components/questions/AskForm";

/** /questions/ask?c=<community>: ask a new question. */
export default function AskPage() {
  return (
    <Suspense fallback={<p className="muted">Loading…</p>}>
      <Ask />
    </Suspense>
  );
}

function Ask() {
  const router = useRouter();
  const c = useSearchParams().get("c") ?? "";
  const mine = useQuery(["groups", "mine"], () => groups.mine());
  const options = (mine.data ?? []).map((g) => ({ id: g.id, name: g.name }));
  return (
    <div className="stack narrow">
      <Link href="/questions" className="small">← Questions</Link>
      <PageHeader title="Ask a question" subtitle="Open-ended is welcome. Members answer, vote and discuss in threads." />
      <AskForm defaultCommunity={c} groups={options} onSaved={(q) => { invalidate(["questions"]); router.push(`/questions/${encodeURIComponent(q.id)}`); }} />
    </div>
  );
}

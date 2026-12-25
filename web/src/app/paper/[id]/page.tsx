import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { envConfig } from "@/lib/config";
import type { PublicPaper } from "@/lib/api/publishing";
import { PublicPaperView } from "@/components/publishing/PublicPaperView";
import { MOCK_PAPER } from "@/components/publishing/mockPaper";
import "@/styles/publishing.css";

/** PUBLIC page of a posted paper: server-rendered, no sign-in. The DOIs of reviews (#review-...) and journal articles
 * (#article-...) lead here, so this address must keep working (services: publishing/doi.py `paper_url`). Kept only
 * briefly: a withdrawal, a new version or a journal article has to show soon. */
export const revalidate = 30;

async function load(id: string): Promise<PublicPaper | null> {
  const cfg = envConfig({ NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL, NEXT_PUBLIC_API_MOCK: process.env.NEXT_PUBLIC_API_MOCK });
  if (cfg.mock) return id === MOCK_PAPER.id ? MOCK_PAPER : null;
  const res = await fetch(`${cfg.apiUrl}/v1/publishing/public/papers/${encodeURIComponent(id)}`, { next: { revalidate: 30 } });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error("The paper could not be loaded.");  // never cache an outage as "not found"
  return (await res.json()) as PublicPaper;
}

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }): Promise<Metadata> {
  const p = await load((await params).id).catch(() => null);
  if (!p) return { title: "Paper not found · Agora", robots: { index: false } };
  return { title: `${p.withdrawn ? "Withdrawn: " : ""}${p.title} · Agora`, description: p.abstract.slice(0, 200), robots: { index: !p.is_test, follow: true } };
}

export default async function PaperPage({ params }: { params: Promise<{ id: string }> }) {
  const p = await load((await params).id);
  if (!p) notFound();
  return (
    <main className="pub-public">
      <p className="small muted"><Link href="/">Agora</Link> · Paper</p>
      <PublicPaperView p={p} />
    </main>
  );
}

"use client";
import { useParams } from "next/navigation";
import { score, type PublicScore, type ScoreProposal } from "@/lib/api/score";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { ScoreDetail } from "@/components/score/ScoreDetail";
import { PublicSheet } from "@/components/score/Sheet";

type Loaded = { own: ScoreProposal; open?: undefined } | { own?: undefined; open: PublicScore };

/** Somebody from neither group who has the link of a public score sees its signed sheet instead. */
async function load(id: string): Promise<Loaded> {
  try {
    return { own: await score.get(id) };
  } catch (e) {
    if (!(e instanceof ApiError) || e.status !== 404) throw e;
    return { open: await score.publicSheet(id) };
  }
}

export default function ScoreDetailPage() {
  const { id } = useParams<{ id: string }>();
  const s = useApi(() => load(id), [id]);
  return (
    <>
      <PageHeader title={s.data?.own?.title ?? s.data?.open?.title ?? "Score"} topBarTitle="Score" showTitleOnPhone back={{ href: "/score", label: "Score" }} actions={<PreviewTag />} />
      <Async state={s}>{(d) => (d.own ? <ScoreDetail p={d.own} onChange={(own) => s.setData({ own })} /> : <PublicSheet p={d.open!} />)}</Async>
    </>
  );
}

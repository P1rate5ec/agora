"use client";
import { useParams } from "next/navigation";
import { referee } from "@/lib/api/referee";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { RefereeDetail } from "@/components/referee/RefereeDetail";
import { otherName } from "@/components/referee/words";

export default function RefereeCheckPage() {
  const { id } = useParams<{ id: string }>();
  const s = useApi(() => referee.get(id), [id]);
  return (
    <>
      <PageHeader title={s.data ? `Check with ${otherName(s.data)}` : "Referee check"} topBarTitle="Referee check" showTitleOnPhone
        back={{ href: "/forgetful-referee", label: "Forgetful Referee" }} actions={<PreviewTag />} />
      <Async state={s}>{(d) => <RefereeDetail s={d} onChange={s.setData} />}</Async>
    </>
  );
}

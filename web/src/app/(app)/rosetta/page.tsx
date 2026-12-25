import { PageHeader } from "@/components/ui";
import { PreviewTag } from "@/components/FeatureScreen";
import { RosettaReport } from "@/components/rosetta/RosettaReport";

export default function RosettaPage() {
  return (
    <>
      <PageHeader title="Blind Spot Report" actions={<PreviewTag />} showSubtitleOnPhone
        subtitle="Places where another field may already have solved a problem like yours, under another name." />
      <RosettaReport />
    </>
  );
}

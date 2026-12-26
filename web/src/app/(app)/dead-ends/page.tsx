import { PageHeader } from "@/components/ui";
import { DeadEnds } from "@/components/deadends/DeadEnds";

export default function DeadEndsPage() {
  return (
    <>
      <PageHeader title="Dead ends" subtitle="Things that did not work, so nobody has to find out twice." />
      <DeadEnds />
    </>
  );
}

import { PageHeader } from "@/components/ui";
import { BotsHome } from "@/components/bots/BotsHome";

export default function BotsPage() {
  return (
    <>
      <PageHeader title="Bots" subtitle="Bots are always labelled. See what each one can read before adding it to a group." />
      <BotsHome />
    </>
  );
}

"use client";
import { useRouter } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { Page } from "@/components/kit";
import { NewProgramme } from "@/components/outsidetesters/NewProgramme";

export default function NewProgrammePage() {
  const router = useRouter();
  return (
    <Page width="form">
      <PageHeader title="New programme" back={{ href: "/outside-testers", label: "Outside Testers" }} />
      <NewProgramme onCreated={(p) => router.push(`/outside-testers/${encodeURIComponent(p.id)}`)} />
    </Page>
  );
}

"use client";
import { useRouter } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { IdeaForm } from "@/components/ideamarket/IdeaForm";

export default function NewIdeaPage() {
  const router = useRouter();
  return (
    <>
      <PageHeader title="New idea" subtitle="A sealed text, a teaser, and the terms you start with. Private until you post it." back={{ href: "/idea-market", label: "Idea Market" }} />
      <IdeaForm onDone={(i) => router.replace(`/idea-market/${encodeURIComponent(i.id)}`)} />
    </>
  );
}

"use client";
import { useRouter } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { IdeaForm } from "@/components/ideamarket/IdeaForm";

export default function NewIdeaPage() {
  const router = useRouter();
  return (
    <>
      <PageHeader title="Post an idea" subtitle="A public teaser, a sealed text, and the terms you start with." back={{ href: "/idea-market", label: "Idea Market" }} />
      <IdeaForm onDone={(i) => router.replace(`/idea-market/${encodeURIComponent(i.id)}`)} />
    </>
  );
}

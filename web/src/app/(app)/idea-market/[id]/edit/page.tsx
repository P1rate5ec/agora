"use client";
import { useParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { EditIdea } from "@/components/ideamarket/IdeaForm";

export default function EditIdeaPage() {
  const { id } = useParams<{ id: string }>();
  return (
    <>
      <PageHeader title="Edit idea" back={{ href: `/idea-market/${encodeURIComponent(id)}`, label: "Idea" }} />
      <EditIdea id={id} />
    </>
  );
}

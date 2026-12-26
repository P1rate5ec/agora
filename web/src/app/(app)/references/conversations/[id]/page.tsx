"use client";
import { useParams } from "next/navigation";
import { ConversationPage } from "@/components/labrefs/ConversationPage";

export default function ReferenceConversationPage() {
  const { id } = useParams<{ id: string }>();
  return <ConversationPage id={id} />;
}

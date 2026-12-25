"use client";
import "@/styles/outsideear.css";
import { useParams } from "next/navigation";
import { OutsideEarConversation } from "@/components/outsideear/Conversation";

export default function OutsideEarConversationPage() {
  const { id } = useParams<{ id: string }>();
  return <OutsideEarConversation id={id} />;
}

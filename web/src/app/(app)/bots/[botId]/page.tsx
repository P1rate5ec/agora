"use client";
import { useParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { BotDetail } from "@/components/bots/BotDetail";

export default function BotPage() {
  const { botId } = useParams<{ botId: string }>();
  return (
    <>
      <PageHeader title="Bot" back={{ href: "/bots", label: "Bots" }} />
      <BotDetail botId={botId} />
    </>
  );
}

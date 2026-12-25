"use client";
import { useParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { RoomView } from "@/components/agents/Rooms";

export default function RoomPage() {
  const { roomId } = useParams<{ roomId: string }>();
  return (
    <>
      <PageHeader title="AI study room" back={{ href: "/agents/rooms", label: "Study rooms" }} />
      <RoomView roomId={roomId} />
    </>
  );
}

"use client";
import { useParams } from "next/navigation";
import { RoomPage } from "@/components/paperrooms/RoomPage";

export default function PaperRoomPage() {
  const { id } = useParams<{ id: string }>();
  return <RoomPage id={id} />;
}

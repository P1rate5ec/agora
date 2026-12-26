"use client";
import { useParams } from "next/navigation";
import { ReadingMapPage } from "@/components/paperrooms/ReadingMapPage";

export default function GroupMapPage() {
  const { groupId } = useParams<{ groupId: string }>();
  return <ReadingMapPage groupId={groupId} />;
}

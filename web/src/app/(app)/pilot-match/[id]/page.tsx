"use client";
import { useParams } from "next/navigation";
import { MakerPilotDetail } from "@/components/pilotmatch/MakerPilot";

export default function PilotPage() {
  const { id } = useParams<{ id: string }>();
  return <MakerPilotDetail id={id} />;
}

"use client";
import { useParams } from "next/navigation";
import { InviteDetail } from "@/components/pilotmatch/LabInvite";

export default function PilotInvitePage() {
  const { id } = useParams<{ id: string }>();
  return <InviteDetail id={id} />;
}

"use client";
import { useParams } from "next/navigation";
import { ClubPage } from "@/components/paperrooms/ClubPage";

export default function JournalClubPage() {
  const { id } = useParams<{ id: string }>();
  return <ClubPage id={id} />;
}

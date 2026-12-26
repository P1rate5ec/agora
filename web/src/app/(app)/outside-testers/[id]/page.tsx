"use client";
import { useParams } from "next/navigation";
import { Page } from "@/components/kit";
import { ProgrammePage } from "@/components/outsidetesters/ProgrammePage";

export default function OutsideTestersProgrammePage() {
  const { id } = useParams<{ id: string }>();
  return <Page width="form"><ProgrammePage key={id} id={id} /></Page>;
}

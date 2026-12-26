"use client";
import { useParams, useSearchParams } from "next/navigation";
import { Page } from "@/components/kit";
import { StudyPage } from "@/components/blindvalidation/StudyDetail";

export default function BlindValidationStudyPage() {
  const { id } = useParams<{ id: string }>();
  const published = useSearchParams().get("view") === "published";
  return <Page width="form"><StudyPage key={`${id}${published}`} id={id} published={published} /></Page>;
}

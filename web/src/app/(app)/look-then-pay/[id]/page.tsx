"use client";
import { useParams } from "next/navigation";
import { ListingView } from "@/components/lookthenpay/ListingView";

export default function ListingPage() {
  const { id } = useParams<{ id: string }>();
  return <ListingView id={id} />;
}

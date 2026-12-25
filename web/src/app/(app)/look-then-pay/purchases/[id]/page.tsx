"use client";
import { useParams } from "next/navigation";
import { PurchaseView } from "@/components/lookthenpay/PurchaseView";

export default function PurchasePage() {
  const { id } = useParams<{ id: string }>();
  return <PurchaseView id={id} />;
}

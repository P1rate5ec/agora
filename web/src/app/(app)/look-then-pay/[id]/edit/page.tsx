"use client";
import { useParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { ListingForm } from "@/components/lookthenpay/ListingForm";

export default function EditListingPage() {
  const { id } = useParams<{ id: string }>();
  return (
    <>
      <PageHeader title="Edit listing" back={{ href: `/look-then-pay/${encodeURIComponent(id)}`, label: "Listing" }} />
      <ListingForm id={id} />
    </>
  );
}

"use client";
import { PageHeader } from "@/components/ui";
import { ListingForm } from "@/components/lookthenpay/ListingForm";

export default function NewListingPage() {
  return (
    <>
      <PageHeader title="List a file" subtitle="Say what is in it, promise what a machine can check, set a price." back={{ href: "/look-then-pay?tab=selling", label: "Selling" }} />
      <ListingForm />
    </>
  );
}

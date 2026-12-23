"use client";
import { PageHeader } from "@/components/ui";
import { Operations } from "@/components/staff/Operations";

/** /operations: staff repairs for the launch core (accounts, deliveries, safety, alarms, staff access). */
export default function OperationsPage() {
  return (
    <>
      <PageHeader title="Operations" subtitle="Repairs and safety controls. Staff only; every action here is logged." />
      <Operations />
    </>
  );
}

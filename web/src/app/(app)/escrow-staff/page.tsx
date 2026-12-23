"use client";
import { PageHeader } from "@/components/ui";
import { EscrowStaff } from "@/components/staff/EscrowStaff";

/** /escrow-staff: held payments, disputes and stopped payouts. Shown only while escrow is switched on (lib/release). */
export default function EscrowStaffPage() {
  return (
    <>
      <PageHeader title="Escrow decisions" topBarTitle="Escrow" subtitle="Decisions about members' money. Staff only; every decision is logged." />
      <EscrowStaff />
    </>
  );
}

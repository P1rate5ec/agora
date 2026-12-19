"use client";
import { PageHeader } from "@/components/ui";
import { WaitlistStaff } from "@/components/staff/WaitlistStaff";

/** /waitlist-staff: how the waitlist is doing (counts only), the export of confirmed addresses and erasure on
 * request. Admins only; the API refuses everyone else and audits every call. */
export default function WaitlistStaffPage() {
  return (
    <>
      <PageHeader title="Waitlist" subtitle="Counts, export and erasure. Admins only; every action here is logged." />
      <WaitlistStaff />
    </>
  );
}

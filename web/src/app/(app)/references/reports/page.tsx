"use client";
import { PageHeader } from "@/components/ui";
import { StaffReports } from "@/components/labrefs/StaffReports";

export default function ReferenceReportsPage() {
  return (
    <>
      <PageHeader title="Reported conversations" subtitle="For staff. Reading one is recorded, and nobody's identity is shown." back={{ href: "/references", label: "References" }} />
      <StaffReports />
    </>
  );
}

"use client";
// Staff: what needs doing today, on one screen (services/agora/modules/staffaudit/today.py).
import { PageHeader } from "@/components/ui";
import { Today } from "@/components/staff/Today";

export default function StaffTodayPage() {
  return (
    <>
      <PageHeader title="Today" subtitle="Everything that waits for staff, oldest first. Start at the top; when this page is clear, you are done." />
      <Today />
    </>
  );
}

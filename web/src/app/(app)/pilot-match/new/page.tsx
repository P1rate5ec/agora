"use client";
import { useRouter } from "next/navigation";
import { toast } from "@/components/kit";
import { PageHeader } from "@/components/ui";
import { PilotForm } from "@/components/pilotmatch/PilotForm";
import "@/components/missingpiece/missingpiece.css";

export default function NewPilotPage() {
  const router = useRouter();
  return (
    <div className="mp">
      <PageHeader title="Offer a tool" back={{ href: "/pilot-match?tab=tools", label: "Pilot Match" }} subtitle="Say what it does, what a lab gets and where its data stays." />
      <PilotForm onCancel={() => router.push("/pilot-match?tab=tools")}
        onDone={(p) => { toast({ message: "Draft saved.", tone: "success" }); router.push(`/pilot-match/${encodeURIComponent(p.id)}`); }} />
    </div>
  );
}

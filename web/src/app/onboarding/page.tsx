"use client";
import { useRouter } from "next/navigation";
import { Onboarding } from "@/components/Onboarding";
import { AgoraMark } from "@/components/AgoraMark";
import { MOTTO } from "@/components/ui";

export default function OnboardingPage() {
  const router = useRouter();
  return (
    <main className="centered onboarding-page">
      <div className="onboarding-head">
        <span className="brand"><AgoraMark size={26} title="" className="mark" /><span className="word">Agora</span></span>
        <span className="motto-sm muted" lang="ja">{MOTTO}</span>
      </div>
      <Onboarding onDone={() => router.replace("/discover")} />
    </main>
  );
}

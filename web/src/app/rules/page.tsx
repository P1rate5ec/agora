import type { Metadata } from "next";
import { RULES } from "@/content/legal/rules";
import { LegalDocument } from "@/components/help/LegalDocument";
import { SafetyContact } from "@/components/help/SafetyContact";
import { PublicPage } from "@/components/help/PublicPage";

export const metadata: Metadata = { title: "Community rules (draft)", robots: { index: false, follow: true } };

export default function Page() {
  return (
    <PublicPage label="Community rules">
      <LegalDocument doc={RULES} />
      <SafetyContact />
    </PublicPage>
  );
}

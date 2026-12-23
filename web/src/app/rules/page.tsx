import type { Metadata } from "next";
import { RULES } from "@/content/legal/rules";
import { LegalDocument } from "@/components/help/LegalDocument";
import { SafetyContact } from "@/components/help/SafetyContact";
import { PublicPage } from "@/components/help/PublicPage";
import { publicMetadata } from "@/lib/seo";

export function generateMetadata(): Metadata {
  return publicMetadata({ path: "/rules", title: "Community rules (draft)", description: "How members treat each other on Agora, and what happens when someone does not." });
}

export default function Page() {
  return (
    <PublicPage label="Community rules">
      <LegalDocument doc={RULES} />
      <SafetyContact />
    </PublicPage>
  );
}

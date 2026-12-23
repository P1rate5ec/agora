import type { Metadata } from "next";
import { TERMS } from "@/content/legal/terms";
import { LegalDocument } from "@/components/help/LegalDocument";
import { PublicPage } from "@/components/help/PublicPage";
import { publicMetadata } from "@/lib/seo";

export function generateMetadata(): Metadata {
  return publicMetadata({ path: "/terms", title: "Terms of Service (draft)", description: "The terms for using Agora." });
}

export default function Page() {
  return (
    <PublicPage label="Terms">
      <LegalDocument doc={TERMS} />
    </PublicPage>
  );
}

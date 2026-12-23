import type { Metadata } from "next";
import { PRIVACY } from "@/content/legal/privacy";
import { LegalDocument } from "@/components/help/LegalDocument";
import { PublicPage } from "@/components/help/PublicPage";
import { publicMetadata } from "@/lib/seo";

export function generateMetadata(): Metadata {
  return publicMetadata({ path: "/privacy", title: "Privacy policy (draft)", description: "What Agora collects, why, who can see it, how long it is kept, and how to get it or delete it." });
}

export default function Page() {
  return (
    <PublicPage label="Privacy">
      <LegalDocument doc={PRIVACY} />
    </PublicPage>
  );
}

import type { Metadata } from "next";
import { PublicPage } from "@/components/help/PublicPage";
import { publicMetadata } from "@/lib/seo";
import { WhatsNewList } from "@/components/help/Released";

export function generateMetadata(): Metadata {
  return publicMetadata({ path: "/help/whats-new", title: "What's new", description: "Recent changes to Agora." });
}

export default function WhatsNewPage() {
  return (
    <PublicPage label="What's new" back={{ href: "/help", label: "Help centre" }}>
      <h1>What’s new</h1>
      <p className="lead">Recent changes to Agora, newest first.</p>
      <WhatsNewList />
    </PublicPage>
  );
}

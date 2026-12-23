import type { Metadata } from "next";
import Link from "next/link";
import { HelpSearch } from "@/components/help/HelpSearch";
import { PublicPage } from "@/components/help/PublicPage";
import { publicMetadata } from "@/lib/seo";

export function generateMetadata(): Metadata {
  return publicMetadata({ path: "/help", title: "Help centre", description: "Answers about using Agora: your profile, matching, groups, safety, privacy and your account." });
}

export default function HelpPage() {
  return (
    <PublicPage label="Help centre">
      <h1>How can we help?</h1>
      <p className="lead">Short answers about using Agora. Can’t find it? <Link href="/contact">Contact us</Link>.</p>
      <HelpSearch />
      <p className="small"><Link href="/help/whats-new">What’s new on Agora</Link> · <Link href="/status">Status</Link></p>
    </PublicPage>
  );
}

import type { Metadata } from "next";
import { LandingGate } from "@/components/waitlist/LandingGate";
import { publicMetadata, SITE_DESCRIPTION, SITE_TITLE } from "@/lib/seo";

export function generateMetadata(): Metadata {
  return publicMetadata({ path: "/", title: SITE_TITLE, description: SITE_DESCRIPTION, home: true });
}

/** `/`: the public landing page (what Agora is, and the waitlist), complete in the server's HTML. */
export default function Index() {
  return <LandingGate />;
}

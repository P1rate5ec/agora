import type { Metadata } from "next";
import { PublicPage } from "@/components/help/PublicPage";
import { InviteLanding } from "@/components/entry/InviteLanding";

// The link carries its code in the #fragment; no-referrer keeps even the page path out of other sites' logs.
export const metadata: Metadata = { title: "Your invite", robots: { index: false, follow: false }, referrer: "no-referrer" };

export default function Page() {
  return (
    <PublicPage label="Invite">
      <InviteLanding />
    </PublicPage>
  );
}

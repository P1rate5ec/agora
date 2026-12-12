"use client";
import { AvatarBuilder } from "@/components/avatar/AvatarBuilder";
import { PageHeader } from "@/components/ui";

export default function AvatarPage() {
  return (
    <>
      <PageHeader title="Your avatar" back={{ href: "/profile", label: "Profile" }}
        subtitle="Build an avatar or upload your own picture. It shows next to your name across Agora." />
      <AvatarBuilder />
    </>
  );
}

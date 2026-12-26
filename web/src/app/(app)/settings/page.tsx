"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { Skeleton } from "@/components/kit";
import { SettingsIndex } from "@/components/settings/SettingsNav";
import { legacyTarget } from "@/components/settings/sections";
import { useT } from "@/lib/i18n";

const DESKTOP = "(min-width: 861px)";

/** /settings: the section index on phones. Old one-page links (/settings#security, /settings?feed=linked) go to the
 * section that holds them; on desktop, where the rail lists the sections, it opens the first one. */
export default function SettingsPage() {
  const t = useT();
  const router = useRouter();
  const [leaving, setLeaving] = useState(false);
  useEffect(() => {
    const legacy = legacyTarget(window.location.search, window.location.hash);
    const desktop = typeof window.matchMedia === "function" && window.matchMedia(DESKTOP).matches;
    const to = legacy ?? (desktop ? "/settings/account" : null);
    if (!to) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- one-time redirect decision after mount
    setLeaving(true);
    router.replace(to);
  }, [router]);
  return (
    <>
      <PageHeader title={t("settings.title")} />
      {leaving ? <Skeleton variant="field" count={4} /> : <SettingsIndex />}
    </>
  );
}

"use client";
import { useEffect, useState } from "react";
import { notFound, useParams } from "next/navigation";
import { PageHeader } from "@/components/ui";
import { SettingsSectionBody } from "@/components/settings/SettingsSection";
import { SECTIONS, isSectionId } from "@/components/settings/sections";
import { useT } from "@/lib/i18n";

const PHONE = "(max-width: 860px)";

/** On phones the section has a ‹ Settings back button (to the index); on desktop the rail does that job. */
function useNarrow(): boolean {
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia(PHONE);
    const on = () => setNarrow(mq.matches);
    on();
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, []);
  return narrow;
}

/** After a redirect from an old anchor (/settings#ai-h), bring that card into view once it has loaded. */
function useHashTarget(): void {
  useEffect(() => {
    const id = decodeURIComponent(window.location.hash.slice(1));
    if (!id) return;
    let n = 0;
    const tick = window.setInterval(() => {
      const el = document.getElementById(id);
      if (el || ++n > 30) window.clearInterval(tick);
      el?.scrollIntoView({ block: "start" });
    }, 100);
    return () => window.clearInterval(tick);
  }, []);
}

export default function SettingsSectionPage() {
  const t = useT();
  const { section } = useParams<{ section: string }>();
  const narrow = useNarrow();
  useHashTarget();
  if (!isSectionId(section)) notFound();
  const def = SECTIONS.find((s) => s.id === section)!;
  return (
    <>
      <PageHeader title={t(def.label)} subtitle={t(def.summary)}
        back={narrow ? { href: "/settings", label: t("settings.title") } : undefined} />
      <div className="st-cards">
        <SettingsSectionBody id={def.id} />
      </div>
    </>
  );
}

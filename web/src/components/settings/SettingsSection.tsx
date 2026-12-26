"use client";
import { lazy, Suspense, useState } from "react";
import { matching, notifications, profile } from "@/lib/api";
import { useApi, useQuery } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { FeedLinkCard } from "@/components/FeedLink";
import { FeedSettingsSection } from "@/components/feed/FeedSettings";
import { Glyph } from "@/components/Glyph";
import { ThemeToggle } from "@/components/ThemeToggle";
import { ReputationSettingsSection } from "@/components/Reputation";
import { AccessibilitySection } from "@/components/a11y/AccessibilitySection";
import { LanguageSection } from "@/components/a11y/LanguageSection";
import { SecuritySection } from "@/components/security/SecuritySection";
import { SafetySection } from "@/components/safety/SafetySection";
import { NotificationExtrasSection } from "@/components/notifications/NotificationControls";
import { NewFitCard } from "@/components/notifications/NewFitCard";
import { PrivacyCheckup } from "@/components/privacy/PrivacyCheckup";
import { OverlapCard } from "@/components/privacy/OverlapCard";
import { RecognitionCard } from "@/components/privacy/RecognitionCard";
import { ErrorReportsCard } from "@/components/privacy/ErrorReportsCard";
import { DataControlsSection } from "@/components/privacy/DataControls";
import { FeedbackCard } from "@/components/help/FeedbackCard";
import { SupportTicketsSection } from "@/components/help/SupportTicketsSection";
import { UnverifiedImportCard } from "@/components/UnverifiedImport";
import { WhenEnabled } from "@/components/WhenEnabled";
import { useFeatures } from "@/lib/useFeatures";
import { isEnabled } from "@/lib/release";
import { useT } from "@/lib/i18n";
import { useStaffRole } from "../staff/staffKit";
import { AiSettingsCard, NotifSection, PrivacySection } from "./SettingsForms";
import { RowList, SettingsRow } from "./Rows";
import type { SectionId } from "./sections";
import { Skeleton } from "@/components/kit";

// Rarely opened and heavy: vault recovery (key backup) and the code-block look (with its live preview) load on demand.
const VaultRecoverySection = lazy(() => import("@/components/vault/KeyBackup").then((m) => ({ default: m.VaultRecoverySection })));
const CodePrefsSection = lazy(() => import("@/components/CodePrefs").then((m) => ({ default: m.CodePrefsSection })));
const later = <Skeleton variant="field" count={2} />;

/** The OAuth return of "Connect your feed" lands on /settings?feed=linked|error(&reason=). */
function useFeedResult(): { feed: string; reason?: string } | null {
  const [result] = useState(() => {
    if (typeof window === "undefined") return null;
    const q = new URLSearchParams(window.location.search);
    const feed = q.get("feed");
    return feed ? { feed, reason: q.get("reason") ?? undefined } : null;
  });
  return result;
}

function Account() {
  const result = useFeedResult();
  return (
    <>
      <SecuritySection />
      <FeedLinkCard result={result} />
      <WhenEnabled module="vault"><Suspense fallback={later}><VaultRecoverySection /></Suspense></WhenEnabled>
    </>
  );
}

function Privacy() {
  const p = useApi(() => profile.me());
  return (
    <>
      <PrivacyCheckup />
      <Async state={p} skeleton="field" skeletonCount={4}>{(prof) => <PrivacySection initial={prof} />}</Async>
      <OverlapCard />
      <RecognitionCard />
      <ErrorReportsCard />
      <WhenEnabled module="reputation"><ReputationSettingsSection /></WhenEnabled>
    </>
  );
}

function Notifications() {
  const prefs = useApi(() => notifications.prefs());
  const features = useFeatures();
  const { staff } = useStaffRole();
  const newFit = useQuery(["matching", "new-fit"], () => matching.newFit());
  return (
    <>
      <Async state={prefs} skeleton="row" skeletonCount={5}>
        {(s) => <NotifSection initial={s} enabled={(m) => isEnabled(features.data, m)} newFit={newFit.data?.enabled === true} staff={staff} />}
      </Async>
      <NewFitCard state={newFit} />
      <NotificationExtrasSection />
    </>
  );
}

function Appearance() {
  const t = useT();
  return (
    <>
      <section className="card stack" aria-labelledby="theme-h">
        <h2 id="theme-h" className="gh"><Glyph k="colour" />{t("settings.theme.title")}</h2>
        <p className="small muted">{t("settings.theme.intro")}</p>
        <ThemeToggle variant="buttons" />
      </section>
      <LanguageSection />
      <AccessibilitySection />
      <Suspense fallback={later}><CodePrefsSection /></Suspense>
    </>
  );
}

function Help() {
  const t = useT();
  const [sent, setSent] = useState(0); // feedback just sent: load the list of requests again
  return (
    <>
      <RowList label={t("settings.sec.help")}>
        <SettingsRow href="/help" glyph="help" title={t("settings.help.centre")} summary={t("settings.help.centre.sum")} />
        <SettingsRow href="/contact" glyph="send" title={t("settings.help.contact")} summary={t("settings.help.contact.sum")} />
        <SettingsRow href="/status" glyph="verify" title={t("settings.help.status")} summary={t("settings.help.status.sum")} />
      </RowList>
      <FeedbackCard onSent={() => setSent((n) => n + 1)} />
      <SupportTicketsSection key={sent} />
    </>
  );
}

/** The cards of one settings section. Every card keeps its own id, so old #anchors still land on it. */
export function SettingsSectionBody({ id }: { id: SectionId }) {
  switch (id) {
    case "account": return <Account />;
    case "papers": return <UnverifiedImportCard />;
    case "privacy": return <Privacy />;
    case "feed": return <><FeedSettingsSection /><WhenEnabled module="agents"><AiSettingsCard /></WhenEnabled></>;
    case "notifications": return <Notifications />;
    case "appearance": return <Appearance />;
    case "safety": return <SafetySection />;
    case "data": return <DataControlsSection />;
    case "help": return <Help />;
  }
}

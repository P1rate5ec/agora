"use client";
import { useState, type ReactNode } from "react";
import Link from "next/link";
import { notifications, profile } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Async, PageHeader } from "@/components/ui";
import { FeedLinkCard } from "@/components/FeedLink";
import { FeedSettingsSection } from "@/components/feed/FeedSettings";
import { CodePrefsSection } from "@/components/CodePrefs";
import { Glyph } from "@/components/Glyph";
import { ACTION_GLYPHS } from "@/lib/glyphs";
import { ThemeToggle } from "@/components/ThemeToggle";
import { ReputationSettingsSection } from "@/components/Reputation";
import { AccessibilitySection } from "@/components/a11y/AccessibilitySection";
import { LanguageSection } from "@/components/a11y/LanguageSection";
import { SecuritySection } from "@/components/security/SecuritySection";
import { VaultRecoverySection } from "@/components/vault/KeyBackup";
import { SafetySection } from "@/components/safety/SafetySection";
import { NotificationExtrasSection } from "@/components/notifications/NotificationControls";
import { PrivacyCheckup } from "@/components/privacy/PrivacyCheckup";
import { DataControlsSection } from "@/components/privacy/DataControls";
import { SupportTicketsSection } from "@/components/help/SupportTicketsSection";
import { WhenEnabled } from "@/components/WhenEnabled";
import { SettingsNav, type SettingsGroup } from "@/components/settings/SettingsNav";
import { AiSettingsCard, NotifSection, PrivacySection } from "@/components/settings/SettingsForms";
import { useFeatures } from "@/lib/useFeatures";
import { isEnabled } from "@/lib/release";
import { useT } from "@/lib/i18n";
import "@/styles/profile.css";

const GROUPS: SettingsGroup[] = [
  { id: "set-account", label: "Account", glyph: ACTION_GLYPHS["settings.account"]! },
  { id: "set-privacy", label: "Privacy", glyph: ACTION_GLYPHS["settings.privacy"]! },
  { id: "set-feed", label: "Feed and AI", glyph: ACTION_GLYPHS["settings.feed"]! },
  { id: "set-notifications", label: "Notifications", glyph: ACTION_GLYPHS["settings.notifications"]! },
  { id: "set-appearance", label: "Appearance", glyph: ACTION_GLYPHS["settings.appearance"]! },
  { id: "set-safety", label: "Safety", glyph: ACTION_GLYPHS["settings.safety"]! },
  { id: "set-data", label: "Your data", glyph: ACTION_GLYPHS["settings.data"]! },
  { id: "set-help", label: "Help", glyph: ACTION_GLYPHS["settings.help"]! },
];

function Group({ id, children, intro, cardTitled = false }: { id: string; children: ReactNode; intro?: string; cardTitled?: boolean }) {
  const g = GROUPS.find((x) => x.id === id)!;
  return (
    // The group label is visual (each card has its own heading); the region is named "<label> settings". `cardTitled`:
    // the group's first card already carries the same title (Notifications, Your data), so the label is not repeated
    // above it (two "Notifications" titles in a row read as a duplicate heading).
    <section id={id} className="st-group" aria-label={`${g.label} settings`} tabIndex={-1}>
      {!cardTitled && <p className="st-group-h" aria-hidden="true"><Glyph k={g.glyph} size="sm" />{g.label}</p>}
      {intro && <p className="small muted st-group-intro">{intro}</p>}
      <div className="st-cards">{children}</div>
    </section>
  );
}

/**
 * Settings, in groups (redesign 3.5): a rail on desktop / a strip on phones jumps between them and follows the
 * scroll. Each card is a self-contained section component with its own id, so old #anchors (#security, #privacy,
 * #ai-h, #data, ...) still land on it.
 */
export default function SettingsPage() {
  const t = useT();
  const [result] = useState(() => {
    if (typeof window === "undefined") return null;
    const q = new URLSearchParams(window.location.search);
    const feed = q.get("feed");
    return feed ? { feed, reason: q.get("reason") ?? undefined } : null;
  });
  const p = useApi(() => profile.me());
  const prefs = useApi(() => notifications.prefs());
  const features = useFeatures();
  return (
    <>
      <PageHeader title={t("settings.title")} />
      <div className="st-layout">
        <SettingsNav groups={GROUPS} />
        <div className="st-body">
          <Group id="set-account" intro="How you sign in, your connected feed and your keys.">
            <FeedLinkCard result={result} />
            <SecuritySection />
            <WhenEnabled module="vault"><VaultRecoverySection /></WhenEnabled>
          </Group>
          <Group id="set-privacy" intro="Who sees each part of your profile, and what Agora may use.">
            <PrivacyCheckup />
            <Async state={p} skeleton="field" skeletonCount={4}>{(prof) => <PrivacySection initial={prof} />}</Async>
            <WhenEnabled module="reputation"><ReputationSettingsSection /></WhenEnabled>
          </Group>
          <Group id="set-feed">
            <FeedSettingsSection />
            <WhenEnabled module="agents"><AiSettingsCard /></WhenEnabled>
          </Group>
          <Group id="set-notifications" cardTitled>
            <Async state={prefs} skeleton="field" skeletonCount={4}>{(s) => <NotifSection initial={s} enabled={(m) => isEnabled(features.data, m)} />}</Async>
            <NotificationExtrasSection />
          </Group>
          <Group id="set-appearance" intro="Stored on this device only.">
            <section className="card stack" aria-labelledby="theme-h">
              <h2 id="theme-h" className="gh"><Glyph k="colour" />Theme</h2>
              <p className="small muted">Dusk is Agora&apos;s own dark theme; Sumi is ink on black. System follows your device.</p>
              <ThemeToggle variant="buttons" />
            </section>
            <LanguageSection />
            <AccessibilitySection />
            <CodePrefsSection />
          </Group>
          <Group id="set-safety" intro="People you blocked, muted or restricted, and filtered requests.">
            <SafetySection />
            <section className="card st-links" aria-label="Account status">
              <Link href="/account-status" className="st-link"><Glyph k="judge" /><span><strong>Account status</strong>
                <span className="small muted">Moderator decisions about your account, and what happened to your reports.</span></span><span aria-hidden="true">→</span></Link>
            </section>
          </Group>
          <Group id="set-data" cardTitled intro="Download everything, or delete your account. Deleting asks you to confirm again.">
            <DataControlsSection />
          </Group>
          <Group id="set-help">
            <SupportTicketsSection />
            <section className="card st-links" aria-label="Help links">
              <Link href="/help" className="st-link"><Glyph k="help" /><span><strong>Help centre</strong><span className="small muted">Short answers about using Agora.</span></span><span aria-hidden="true">→</span></Link>
              <Link href="/contact" className="st-link"><Glyph k="send" /><span><strong>Contact us</strong><span className="small muted">Write to the people who run Agora.</span></span><span aria-hidden="true">→</span></Link>
              <Link href="/status" className="st-link"><Glyph k="verify" /><span><strong>Status</strong><span className="small muted">Is everything working right now?</span></span><span aria-hidden="true">→</span></Link>
            </section>
          </Group>
        </div>
      </div>
    </>
  );
}

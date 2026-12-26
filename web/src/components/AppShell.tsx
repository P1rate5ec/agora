"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/lib/auth/AuthProvider";
import { MAIN_NAV, visibleToolNav } from "@/lib/nav";
import { featureBySlug, probePath } from "@/lib/features";
import { tools } from "@/lib/api/tools";
import { account, notifications } from "@/lib/api";
import { AccountMenu } from "./AccountMenu";
import { sectionFor } from "./ui";
import { useApi } from "@/lib/useApi";
import { useChatUnread } from "@/lib/useChatUnread";
import { OnboardingReminder } from "./OnboardingReminder";
import { TermsNotice } from "./TermsNotice";
import { isMock } from "@/lib/api/http";
import { saveReturnTo } from "@/lib/auth/returnTo";
import { useT, type T } from "@/lib/i18n";
import { Shortcuts } from "./a11y/Shortcuts";
import { SearchBox, FOCUS_SEARCH_EVENT } from "./search/SearchBox";
import { BottomNav, MobileBar } from "./MobileNav";
import { ShellSidebar, isCurrent, navLabel } from "./ShellSidebar";
import { PageFade } from "./kit/PageFade";
import { ToolIntroProvider } from "./tools/ToolIntro";
import { useRememberTools } from "@/lib/newTools";
import { HiddenTools } from "@/lib/hiddenTools";
import { RouteSkeleton } from "./kit/RouteSkeleton";
import { Toaster } from "./kit/Toast";
import { TopBarTitleProvider, useTopBarBackValue } from "./kit/topBar";
import { useFocusTrap } from "./kit/useFocusTrap";
import { useDragDismiss } from "./kit/useDragDismiss";
import { ErrorState } from "./kit/States";
import { NotAvailable } from "./NotAvailable";
import { FeedReconnectPrompt } from "./FeedLink";
import { useFeatures } from "@/lib/useFeatures";
import { isEnabled, moduleForPath } from "@/lib/release";
import { isEditorRoute, isFillRoute, widthFor } from "@/lib/layout";

/** Phone top-bar title of a screen outside the navigation (else the app name). */
function otherTitle(t: T, pathname: string): string {
  if (isCurrent(pathname, "/search")) return t("nav./search");
  if (isCurrent(pathname, "/join")) return "Join a group";
  return "Agora";
}

/** The app shell. Its chrome (top bar, sidebar or drawer, bottom nav or rail) renders on the very first paint, before
 * the session is known, with a route-shaped skeleton in the content area (S17): nothing jumps when data arrives. */
export function AppShell({ children }: { children: React.ReactNode }) {
  const { session, ready, signOut } = useAuth();
  const t = useT();
  const router = useRouter();
  const pathname = usePathname() ?? "";
  // Below 860px the sidebar is a slide-in drawer (audit Kimi M7); on wider screens it is always shown and this is inert.
  // The drawer is open for the page it was opened on, so navigating closes it.
  const [drawerOn, setDrawerOn] = useState<string | null>(null);
  const drawer = drawerOn === pathname;
  const setDrawer = useCallback((open: boolean) => setDrawerOn(open ? pathname : null), [pathname]);
  const menuBtn = useRef<HTMLButtonElement>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLElement>(null);
  const closeDrawer = useCallback(() => setDrawer(false), [setDrawer]);
  // Open drawer: focus starts on its close button, Tab stays inside, Escape closes, focus returns to the menu button.
  useFocusTrap(drawerRef, drawer, { onEscape: closeDrawer, initial: closeBtn });
  // Swipe left on the open drawer to close it (it follows the finger until released).
  const swipe = useDragDismiss({ direction: "left", onDismiss: closeDrawer, disabled: !drawer, threshold: 64 });
  const me = useApi(() => (session ? account.me() : Promise.resolve(undefined)), [session?.userId]);
  const unread = useApi(() => (session ? notifications.unreadCount().catch(() => 0) : Promise.resolve(0)), [session?.userId, pathname]);
  const chatUnread = useChatUnread(session?.userId, pathname);

  // What this member may use (GET /v1/features): navigation and the route guard below are built from it.
  const features = useFeatures();
  const toolNav = visibleToolNav(features.data);

  // Flagged features answer 404 "feature not enabled" when their AGORA_FLAG_* is off: hide their nav items too.
  const hidden = useApi(async () => {
    if (!session || !features.data) return null;
    const flagged = toolNav.flatMap((g) => g.items).filter((n) => n.flagged);
    const res = await Promise.all(flagged.map(async (n) => {
      const f = featureBySlug(n.href.slice(1));
      const list = f && probePath(f);
      return list && !(await tools.enabled(list)) ? n.href : null;
    }));
    return res.filter((x): x is string => x !== null);
  }, [session?.userId, features.data]);

  useEffect(() => {
    if (ready && !session) {
      saveReturnTo(window.location.pathname + window.location.search);
      router.replace("/signin");
    }
  }, [ready, session, router]);

  useEffect(() => {
    const m = me.data;
    if (!m) return;
    if (m.age_confirmed && m.onboarded) return;
    // Keep where the member was going (an invite link, a profile): the age check and onboarding return there.
    if (window.location.pathname !== "/home") saveReturnTo(window.location.pathname + window.location.search);
    router.replace(m.age_confirmed ? "/onboarding" : "/signin?step=age");
  }, [me.data, router]);

  const booting = !ready || !session;
  const isStaff = me.data?.roles.some((r) => r === "moderator" || r === "admin") ?? false;
  const section = sectionFor(pathname);
  useRememberTools(features.data);
  // Route guard: a non-core screen opened directly (bookmark, typed URL) shows "not available yet" unless the
  // member may use its module. While the feature list loads, nothing of that screen is rendered (fail closed).
  const pageModule = moduleForPath(pathname);
  const routeAllowed = !pageModule || isEnabled(features.data, pageModule);
  const sectionHref = MAIN_NAV.find((n) => n.label === section?.label)?.href;
  const myName = me.data?.display_name ?? session?.userId ?? "";
  const accountMenu = session
    ? <AccountMenu name={myName} userId={session.userId} pathname={pathname} onSignOut={signOut} isStaff={isStaff} features={features.data} />
    : <span className="acct-btn acct-boot" aria-hidden="true"><span className="kit-avatar kit-avatar-sm"><span className="avatar avatar-loading" /></span></span>;
  const skeleton = <RouteSkeleton pathname={pathname} label={t("shell.loading")} />;
  const content = booting ? skeleton
    : routeAllowed ? children : pageModule && !features.data && !features.error ? skeleton
    : pageModule && !features.data ? <ErrorState message={t("shell.featuresFailed")} onRetry={features.reload} /> : <NotAvailable />;

  return (
    <TopBarTitleProvider>
    <div className={drawer ? "shell drawer-open" : "shell"} data-booting={booting || undefined} data-editor={isEditorRoute(pathname) || undefined}
      data-fill={isFillRoute(pathname) || undefined}>
      {/* In a landmark so axe's "region" rule holds (the search link leaves the page when the top bar has no box). */}
      <nav aria-label={t("shell.skipNav")} className="skip-nav">
        <a href="#content" className="skip-link">{t("shell.skip")}</a>
        <Link href="/search" className="skip-link" onClick={(e) => {
          const box = document.querySelector<HTMLInputElement>(".topbar .search-box input");
          if (box && box.offsetParent) { e.preventDefault(); window.dispatchEvent(new Event(FOCUS_SEARCH_EVENT)); }
        }}>{t("shell.skipSearch")}</Link>
      </nav>
      {session && <Shortcuts />}
      <MobileBar title={sectionHref ? navLabel(t, sectionHref, section?.label ?? "") : section?.label ?? otherTitle(t, pathname)}
        open={drawer} onMenu={() => setDrawer(!drawer)} menuRef={menuBtn} account={accountMenu} onSearch={pathname.startsWith("/search")} />
      {drawer && <div className="drawer-backdrop" aria-hidden="true" onClick={closeDrawer} />}
      <ShellSidebar pathname={pathname} features={features.data} isStaff={isStaff} hidden={hidden.data ?? []} myName={myName}
        userId={session?.userId ?? null} unread={unread.data ?? 0} chatUnread={chatUnread} onClose={closeDrawer} onSignOut={signOut}
        closeRef={closeBtn} navRef={drawerRef} handlers={swipe.handlers}
        style={swipe.offset ? { transform: `translateX(${-swipe.offset}px)`, transition: "none" } : undefined} />
      <main id="main" className="main">
        <div className="topbar">
          <DesktopBack />
          <div className="topbar-end">
            {!pathname.startsWith("/search") && <SearchBox compact />}
            {isMock() && <span className="tag tag-mock">{t("shell.mockData")}</span>}
            {accountMenu}
          </div>
        </div>
        <div id="content" className="content" tabIndex={-1} data-width={widthFor(pathname)}>
          {me.data && <TermsNotice terms={me.data.terms} onAccepted={me.reload} />}
          <OnboardingReminder show={Boolean(me.data?.onboarding_deferred)} pathname={pathname} />
          <HiddenTools.Provider value={hidden.data ?? (hidden.error ? [] : null)}>
            <ToolIntroProvider pathname={pathname} ready={content === children}>
              <PageFade routeKey={pathname}>{content}</PageFade>
            </ToolIntroProvider>
          </HiddenTools.Provider>
        </div>
      </main>
      <BottomNav pathname={pathname} unread={unread.data ?? 0} chatUnread={chatUnread} />
      <Toaster label={t("shell.toasts")} closeLabel={t("shell.dismiss")} />
      {session && <FeedReconnectPrompt />}
    </div>
    </TopBarTitleProvider>
  );
}

/** Desktop top bar, left: a quiet "‹ Back to …" link on detail pages (PageHeader `back`), else nothing (no breadcrumb). */
function DesktopBack() {
  const t = useT();
  const back = useTopBarBackValue();
  if (!back) return <span />;
  return (
    <Link href={back.href} className="page-back">
      <span aria-hidden="true">‹</span><span className="sr-only">{t("shell.back", { label: back.label })}</span><span aria-hidden="true">{back.label}</span>
    </Link>
  );
}

"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { useAuth } from "@/lib/auth/AuthProvider";
import { MAIN_NAV, TOOL_NAV } from "@/lib/nav";
import { featureBySlug, probePath } from "@/lib/features";
import { tools } from "@/lib/api/tools";
import { account, notifications } from "@/lib/api";
import { ThemeToggle } from "./ThemeToggle";
import { AgoraMark } from "./AgoraMark";
import { MOTTO, MOTTO_EN, sectionFor } from "./ui";
import { Glyph } from "./Glyph";
import { ROUTE_GLYPHS } from "@/lib/glyphs";
import { useApi } from "@/lib/useApi";
import { isMock } from "@/lib/api/http";
import { saveReturnTo } from "@/lib/auth/returnTo";

const isCurrent = (pathname: string, href: string) => pathname === href || pathname.startsWith(`${href}/`);

export function AppShell({ children }: { children: React.ReactNode }) {
  const { session, ready, signOut } = useAuth();
  const router = useRouter();
  const pathname = usePathname() ?? "";
  const me = useApi(() => (session ? account.me() : Promise.resolve(undefined)), [session?.userId]);
  const unread = useApi(() => (session ? notifications.unreadCount().catch(() => 0) : Promise.resolve(0)), [session?.userId, pathname]);

  // Flagged features answer 404 "feature not enabled" when off: hide their nav items.
  const hidden = useApi(async () => {
    if (!session) return [] as string[];
    const flagged = TOOL_NAV.flatMap((g) => g.items).filter((n) => n.flagged);
    const res = await Promise.all(flagged.map(async (n) => {
      const f = featureBySlug(n.href.slice(1));
      const list = f && probePath(f);
      return list && !(await tools.enabled(list)) ? n.href : null;
    }));
    return res.filter((x): x is string => x !== null);
  }, [session?.userId]);

  useEffect(() => {
    if (ready && !session) {
      saveReturnTo(window.location.pathname + window.location.search);
      router.replace("/signin");
    }
  }, [ready, session, router]);

  useEffect(() => {
    const m = me.data;
    if (!m) return;
    if (!m.age_confirmed) router.replace("/signin?step=age");
    else if (!m.onboarded) router.replace("/onboarding");
  }, [me.data, router]);

  if (!ready || !session) return <p className="centered muted">Loading…</p>;
  const isStaff = me.data?.roles.some((r) => r === "moderator" || r === "admin") ?? false;
  const section = sectionFor(pathname);

  return (
    <div className="shell">
      <a href="#main" className="skip-link">Skip to content</a>
      <nav className="sidebar" aria-label="Main">
        <div className="side-head">
          <Link href="/home" className="brand">
            <AgoraMark size={28} title="" className="mark" />
            <span className="word">Agora</span>
          </Link>
          <span className="motto-sm muted" lang="ja">{MOTTO}</span>
        </div>
        <ul className="nav">
          {MAIN_NAV.filter((n) => !n.staffOnly || isStaff).map((n) => (
            <li key={n.href}>
              <Link href={n.href} aria-current={isCurrent(pathname, n.href) ? "page" : undefined}>
                <NavGlyph href={n.href} />
                <span className="nav-label">{n.label}</span>
                {n.href === "/notifications" && (unread.data ?? 0) > 0 && (
                  <span className="badge" aria-label={`${unread.data} unread`}>{unread.data}</span>
                )}
              </Link>
            </li>
          ))}
        </ul>
        {/* Tool groups fold away (60+ tools made the sidebar a wall of links); the group holding the open page starts open. */}
        {TOOL_NAV.map((g) => {
          const items = g.items.filter((n) => !hidden.data?.includes(n.href));
          const here = items.some((n) => isCurrent(pathname, n.href));
          return (
            <details key={`${g.group}-${here}`} className="nav-group" open={here}>
              <summary className="nav-heading">
                <span>{g.group}</span><span className="nav-count" aria-hidden="true">{items.length}</span>
              </summary>
              <ul className="nav nav-later">
                {items.map((n) => (
                  <li key={n.href}>
                    <Link href={n.href} aria-current={isCurrent(pathname, n.href) ? "page" : undefined}>
                      <NavGlyph href={n.href} /><span className="nav-label">{n.label}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </details>
          );
        })}
        <ul className="nav nav-all">
          <li>
            <Link href="/tools" aria-current={pathname === "/tools" ? "page" : undefined}>
              <NavGlyph href="/tools" /><span className="nav-label">All tools</span><span className="arrow" aria-hidden="true">→</span>
            </Link>
          </li>
        </ul>
        <div className="side-foot">
          <span className="motto-sm" lang="ja">{MOTTO}</span>
          <span className="small en">{MOTTO_EN}</span>
          <span className="small muted signed-in">Signed in as {me.data?.display_name ?? session.userId}</span>
          <ThemeToggle />
          <button type="button" className="btn btn-sm" onClick={signOut}>Sign out</button>
        </div>
      </nav>
      <main id="main" className="main" tabIndex={-1}>
        <div className="topbar">
          <div className="crumbs lbl">
            <span>Agora</span>
            {section && <><span aria-hidden="true">/</span><span className="lbl-ink">{section.label}</span></>}
          </div>
          {isMock() && <span className="tag">Mock data</span>}
        </div>
        <div className="content">{children}</div>
      </main>
    </div>
  );
}

/** The nav item's kanji (decorative: the visible label names the link). */
function NavGlyph({ href }: { href: string }) {
  const k = ROUTE_GLYPHS[href];
  return k ? <Glyph k={k} size="sm" className="nav-g" /> : <span className="nav-g" aria-hidden="true" />;
}

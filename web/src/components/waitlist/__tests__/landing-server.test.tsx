// The landing page as the server sends it, and the switch that hides it from tabs that are leaving for /home.
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderToString } from "react-dom/server";
import { render, screen, waitFor } from "@testing-library/react";
import Index from "@/app/page";
import { I18nProvider } from "@/lib/i18n/I18nProvider";
import { requestLang } from "@/lib/i18n/lang";
import { clearSession, resetSessionStoreForTests } from "@/lib/auth/session";
import { setMockMode } from "@/lib/api/http";
import { LANDING_BOOT_SCRIPT, LEAVING_ATTR } from "../landingBoot";
import { WORDS } from "../wording";

const root = document.documentElement;
const boot = () => new Function(LANDING_BOOT_SCRIPT)();
afterEach(() => { root.removeAttribute(LEAVING_ATTR); clearSession(); resetSessionStoreForTests(); setMockMode(null); vi.unstubAllGlobals(); window.history.replaceState(null, "", "/"); });

describe("landing page HTML", () => {
  it("holds the whole page before any script runs", () => {
    const html = renderToString(<Index />);
    for (const t of [WORDS.en.lead, WORDS.en.howTitle, ...WORDS.en.how.map(([h]) => h), WORDS.en.noScript]) expect(html).toContain(t);
    expect(html).toContain('href="/signin"');
    expect(html).toContain('href="/privacy"');
  });

  it("is in French for a French browser", () => {
    expect(["fr-CA,fr;q=0.9,en;q=0.8", "en-CA,fr;q=0.5", "", null].map(requestLang)).toEqual(["fr", "en", "en", "en"]);
    const html = renderToString(<I18nProvider initial="fr"><Index /></I18nProvider>);
    expect(html).toContain(WORDS.fr.lead);
    expect(html).not.toContain(WORDS.en.lead);
  });
});

describe("tabs that are leaving", () => {
  it("are marked before paint only on / with a stored session or a feed-link answer", () => {
    boot();
    expect(root.hasAttribute(LEAVING_ATTR)).toBe(false);
    window.history.replaceState(null, "", "/?feed=linked");
    boot();
    expect(root.hasAttribute(LEAVING_ATTR)).toBe(true);
    root.removeAttribute(LEAVING_ATTR);
    window.sessionStorage.setItem("agora.session", "{}");
    window.history.replaceState(null, "", "/help");
    boot();
    expect(root.hasAttribute(LEAVING_ATTR)).toBe(false);
    window.history.replaceState(null, "", "/");
    boot();
    expect(root.hasAttribute(LEAVING_ATTR)).toBe(true);
  });

  it("get the page back when the stored session is over", async () => {
    setMockMode(true);
    window.sessionStorage.setItem("agora.session", JSON.stringify({ accessToken: "x", kind: "oidc", userId: "u", expiresAt: 1 }));
    boot();
    render(<Index />);
    await waitFor(() => expect(root.hasAttribute(LEAVING_ATTR)).toBe(false));
    expect(screen.getByRole("heading", { level: 1, name: "Agora" })).toBeInTheDocument();
  });
});

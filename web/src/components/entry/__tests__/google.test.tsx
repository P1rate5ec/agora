import { afterEach, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import SignInPage from "@/app/signin/page";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { envConfig } from "@/lib/config";

const authorize = vi.hoisted(() => vi.fn(async () => "#google"));
vi.mock("@/lib/auth/oidc", async (real) => ({ ...(await real<object>()), buildAuthorizeUrl: authorize }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn(), push: vi.fn() }), useSearchParams: () => new URLSearchParams(), usePathname: () => "/signin" }));
afterEach(() => { delete window.__AGORA_CONFIG__; });

it("shows the Google button only where Google is set up, next to the ordinary sign-in", async () => {
  const page = <AuthProvider><SignInPage /></AuthProvider>;
  const { unmount } = render(page);
  expect(await screen.findByRole("button", { name: /^Sign in/ })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Google/ })).toBeNull();
  unmount();
  window.__AGORA_CONFIG__ = { googleSignin: true };
  render(page);
  await userEvent.click(await screen.findByRole("button", { name: "Sign in with Google" }));
  expect(authorize).toHaveBeenCalledWith({ idpHint: "google" });
  expect(screen.getAllByRole("button", { name: /^Sign in/ })).toHaveLength(2);
});

it("is off unless the server says so", () => {
  expect(envConfig({}).googleSignin).toBe(false);
  expect(envConfig({ NEXT_PUBLIC_GOOGLE_SIGNIN: "0" }).googleSignin).toBe(false);
  expect(envConfig({ NEXT_PUBLIC_GOOGLE_SIGNIN: "1" }).googleSignin).toBe(true);
});

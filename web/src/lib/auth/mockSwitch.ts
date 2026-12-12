/** Mock-mode QA switch for the signed-out screens (sign-in, landing, waitlist). Mock mode normally signs the fixture
 * member in at once, so those screens could not be seen. `?mock=signedout` on any URL signs this tab out and keeps it
 * signed out (sessionStorage) until `?mock=signedin` or the sign-in button. Outside mock mode it does nothing. */
import { config } from "@/lib/config";
import { clearSession } from "./session";

export const MOCK_SIGNED_OUT_KEY = "agora.mock.signedout";

function store(): Storage | null {
  try { return typeof window === "undefined" ? null : window.sessionStorage; } catch { return null; }
}

/** Reads the URL switch and returns whether this tab should stay signed out. Always false outside mock mode. */
export function mockSignedOut(): boolean {
  if (!config.mock) return false;
  const s = store();
  if (!s) return false;
  const q = new URLSearchParams(window.location.search).get("mock");
  if (q === "signedout") {
    s.setItem(MOCK_SIGNED_OUT_KEY, "1");
    clearSession();
  } else if (q === "signedin") s.removeItem(MOCK_SIGNED_OUT_KEY);
  return s.getItem(MOCK_SIGNED_OUT_KEY) === "1";
}

/** The mock sign-in button: leave the signed-out QA mode. */
export function endMockSignedOut(): void {
  store()?.removeItem(MOCK_SIGNED_OUT_KEY);
}

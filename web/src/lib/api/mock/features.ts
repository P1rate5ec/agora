/** Mock of GET /v1/features. Default: the launch manifest (services/agora/release_manifest.json, core only), so mock
 * mode shows the product members get. Tests (and demos) can switch modules on with setMockFeatures. */
import type { Channel, FeatureSet } from "../features";
import { getSession, sessionRoles } from "@/lib/auth/session";

export const LAUNCH_CORE = ["account", "bridge", "chat", "chatfilter", "feed", "governance", "groups", "integrations", "matching",
  "meet", "moderation", "notifications", "profile", "questions", "reconcile", "requests", "search", "security", "staffaudit",
  "support", "tripwire", "reputation", "avatars"] as const;

let extra: Record<string, Channel> = {};
export function setMockFeatures(modules: Record<string, Channel>): void {
  extra = { ...modules };
}
export function resetFeatures(): void {
  extra = {};
}
/** Mock mode in a browser only: localStorage "agora.mockFeatures" = {"vault":"labs",...} switches modules on for a
 * demo or screenshot walk (never read outside the mock). */
function fromStorage(): Record<string, Channel> {
  try {
    const raw = typeof window !== "undefined" ? window.localStorage.getItem("agora.mockFeatures") : null;
    return raw ? (JSON.parse(raw) as Record<string, Channel>) : {};
  } catch {
    return {};
  }
}
/** Mock mode in a browser only: localStorage "agora.mockAdmin" = "1" shows the admin parts of the staff screens (the
 * mock member is a moderator otherwise). */
export function mockAdmin(): boolean {
  try {
    return typeof window !== "undefined" && window.localStorage.getItem("agora.mockAdmin") === "1";
  } catch {
    return false;
  }
}
export function mockFeatures(roles: string[] = sessionRoles(getSession())): FeatureSet {
  const modules: Record<string, Channel> = Object.fromEntries(LAUNCH_CORE.map((m) => [m, "core" as Channel]));
  return { modules: { ...modules, ...fromStorage(), ...extra }, staff: roles.some((r) => r === "admin" || r === "moderator") };
}

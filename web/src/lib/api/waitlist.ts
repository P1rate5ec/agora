// Matches services/agora/modules/waitlist/router.py (public routes; no sign-in needed).
import { http } from "./http";

export type WaitlistLang = "en" | "fr";
export interface WaitlistField { key: string; label: Record<WaitlistLang, string> }
export interface WaitlistStatus {
  open: boolean;
  consent: { version: string; text: Record<WaitlistLang, string> };
  sender: { name: string; address: string; contact: string };
  fields: WaitlistField[];
  field_other_max: number;
  pending_days: number;
}
export interface WaitlistJoin {
  email: string;
  field: string;
  field_other?: string;
  consent: boolean;
  consent_version: string;
  lang: WaitlistLang;
}

export const waitlist = {
  status: () => http.get<WaitlistStatus>("/waitlist/status"),
  join: (j: WaitlistJoin) => http.post<{ status: "check_inbox" }>("/waitlist/join", j),
  confirm: (token: string) => http.post<{ status: "confirmed" }>("/waitlist/confirm", { token }),
  unsubscribe: (token: string) => http.post<{ status: "removed" }>("/waitlist/unsubscribe", { token }),
};

/** The token from a link like /waitlist/confirm#token=...: in the fragment, so it never reaches a server log or a
 * Referer header. Query strings are accepted too (a mail client may move it), but the fragment wins. */
export function tokenFromLocation(loc: { hash: string; search: string }): string {
  const fromHash = new URLSearchParams(loc.hash.replace(/^#/, "")).get("token");
  const fromQuery = new URLSearchParams(loc.search).get("token");
  const t = (fromHash || fromQuery || "").trim();
  return /^[A-Za-z0-9_.-]{1,200}$/.test(t) ? t : "";
}

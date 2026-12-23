/** The invite code a person arrived with (`/invite#code=...`), kept until they are a member. Signing up can leave the
 * tab (the sign-in server sends a "confirm your e-mail" link that opens a new one), so it lives in localStorage, for
 * at most two days, and is removed as soon as it is used, refused or no longer needed. It is useless to anyone once
 * used, and it is never put in a URL that reaches a server. */
const KEY = "agora.invite";
export const INVITE_TTL_MS = 2 * 24 * 3600_000;
const ALPHABET = /^[0-9ABCDEFGHJKMNPQRSTVWXYZ]{20}$/;

/** A typed or pasted code, or a whole invite link, as AGORA-XXXXX-XXXXX-XXXXX-XXXXX; "" when it cannot be one. Same
 * reading as the server (services/agora/modules/waitlist/invites.py `normalise_code`). */
export function normaliseCode(text: string): string {
  let t = text.trim();
  const i = t.lastIndexOf("code=");
  if (i >= 0) t = t.slice(i + 5).split("&")[0]!;
  t = t.replace(/[\s\-\u2010-\u2015]/g, "").toUpperCase();
  if (t.length === 25 && t.startsWith("AGORA")) t = t.slice(5);
  t = t.replace(/[IL]/g, "1").replace(/O/g, "0");
  return ALPHABET.test(t) ? `AGORA-${t.match(/.{5}/g)!.join("-")}` : "";
}

export function codeFromLocation(loc: { hash: string; search: string }): string {
  const raw = new URLSearchParams(loc.hash.replace(/^#/, "")).get("code") || new URLSearchParams(loc.search).get("code") || "";
  return raw ? normaliseCode(raw) || raw.trim().slice(0, 100) : "";
}

export function saveInvite(code: string, now = Date.now()): void {
  try { window.localStorage.setItem(KEY, JSON.stringify({ c: code, t: now })); } catch { /* storage blocked: they type it again */ }
}

export function savedInvite(now = Date.now()): string {
  try {
    const v = JSON.parse(window.localStorage.getItem(KEY) ?? "null") as { c?: unknown; t?: unknown } | null;
    if (v && typeof v.c === "string" && typeof v.t === "number" && now - v.t <= INVITE_TTL_MS) return normaliseCode(v.c);
    window.localStorage.removeItem(KEY);
  } catch { /* nothing saved */ }
  return "";
}

export function clearInvite(): void {
  try { window.localStorage.removeItem(KEY); } catch { /* nothing saved */ }
}

/**
 * Public runtime configuration.
 * Values come from window.__AGORA_CONFIG__ (injected by the root layout from the server's environment at request
 * time, so one Docker image works for any domain), falling back to NEXT_PUBLIC_* values inlined at build time.
 * Read lazily (getters) so the injected script is always in place before first use.
 */
export interface PublicConfig {
  apiUrl: string;
  mock: boolean;
  devAuth: boolean;
  oidcIssuer: string;
  oidcClientId: string;
  chatUrl: string;
  socialUrl: string;
  /** Show "Sign in with ORCID" only once the ORCID sign-in is registered (NEXT_PUBLIC_ORCID_SIGNIN=1). */
  orcidSignin: boolean;
  /** Minimum age to join (NEXT_PUBLIC_AGORA_MIN_AGE, 13 or 18, default 18 = adults-only, the founder 2026-12-12). Keep it
   * equal to the API's AGORA_MIN_AGE. Only the Terms and Privacy pages state it; elsewhere it only hides wording
   * about younger members. */
  minAge: number;
  /** Open conversations inside Agora (NEXT_PUBLIC_CHAT_EMBED=1) instead of in a new tab. The chat server's edge must
   * allow it as well: one setting, AGORA_CHAT_EMBED, drives both (infra/docker-compose.yml). */
  chatEmbed: boolean;
  /** Which build this is (NEXT_PUBLIC_AGORA_RELEASE: a commit or version), sent with error counts; "" = not said. */
  release: string;
}

declare global {
  interface Window {
    __AGORA_CONFIG__?: Partial<PublicConfig>;
  }
}

function flag(v: string | undefined): boolean {
  return v === "1" || v === "true";
}
const trim = (u: string) => u.replace(/\/$/, "");

/** 13 or 18; anything else (unset, another number, not a number) is 18, so a typo can only make Agora stricter. */
export function parseMinAge(v: string | undefined): number {
  return (v ?? "").trim() === "13" ? 13 : 18;
}

/** Build-time values (Next inlines these literal references). Also used on the server for injection. */
export function envConfig(env: Record<string, string | undefined> = {
  NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL,
  NEXT_PUBLIC_API_MOCK: process.env.NEXT_PUBLIC_API_MOCK,
  NEXT_PUBLIC_DEV_AUTH: process.env.NEXT_PUBLIC_DEV_AUTH,
  NEXT_PUBLIC_OIDC_ISSUER: process.env.NEXT_PUBLIC_OIDC_ISSUER,
  NEXT_PUBLIC_OIDC_CLIENT_ID: process.env.NEXT_PUBLIC_OIDC_CLIENT_ID,
  NEXT_PUBLIC_CHAT_URL: process.env.NEXT_PUBLIC_CHAT_URL,
  NEXT_PUBLIC_ZULIP_URL: process.env.NEXT_PUBLIC_ZULIP_URL,
  NEXT_PUBLIC_SOCIAL_URL: process.env.NEXT_PUBLIC_SOCIAL_URL,
  NEXT_PUBLIC_MASTODON_URL: process.env.NEXT_PUBLIC_MASTODON_URL,
  NEXT_PUBLIC_ORCID_SIGNIN: process.env.NEXT_PUBLIC_ORCID_SIGNIN,
  NEXT_PUBLIC_AGORA_MIN_AGE: process.env.NEXT_PUBLIC_AGORA_MIN_AGE,
  NEXT_PUBLIC_CHAT_EMBED: process.env.NEXT_PUBLIC_CHAT_EMBED,
  NEXT_PUBLIC_AGORA_RELEASE: process.env.NEXT_PUBLIC_AGORA_RELEASE,
}): PublicConfig {
  return {
    apiUrl: trim(env.NEXT_PUBLIC_API_URL || "http://localhost:8000"),
    mock: flag(env.NEXT_PUBLIC_API_MOCK),
    devAuth: flag(env.NEXT_PUBLIC_DEV_AUTH),
    oidcIssuer: trim(env.NEXT_PUBLIC_OIDC_ISSUER || "http://localhost:8080/realms/agora"),
    oidcClientId: env.NEXT_PUBLIC_OIDC_CLIENT_ID || "agora-web",
    // infra/docker-compose.yml uses the ZULIP_/MASTODON_ names; both are accepted.
    chatUrl: trim(env.NEXT_PUBLIC_CHAT_URL || env.NEXT_PUBLIC_ZULIP_URL || "http://localhost:9991"),
    socialUrl: trim(env.NEXT_PUBLIC_SOCIAL_URL || env.NEXT_PUBLIC_MASTODON_URL || "http://localhost:3001"),
    orcidSignin: flag(env.NEXT_PUBLIC_ORCID_SIGNIN),
    minAge: parseMinAge(env.NEXT_PUBLIC_AGORA_MIN_AGE),
    chatEmbed: flag(env.NEXT_PUBLIC_CHAT_EMBED),
    release: (env.NEXT_PUBLIC_AGORA_RELEASE ?? "").replace(/[^A-Za-z0-9._+-]/g, "").slice(0, 40),
  };
}

function current(): PublicConfig {
  const base = envConfig();
  if (typeof window !== "undefined" && window.__AGORA_CONFIG__) return { ...base, ...window.__AGORA_CONFIG__ };
  return base;
}

export const config: PublicConfig = {
  get apiUrl() { return current().apiUrl; },
  get mock() { return current().mock; },
  get devAuth() { return current().devAuth; },
  get oidcIssuer() { return current().oidcIssuer; },
  get oidcClientId() { return current().oidcClientId; },
  get chatUrl() { return current().chatUrl; },
  get socialUrl() { return current().socialUrl; },
  get orcidSignin() { return current().orcidSignin; },
  get minAge() { return current().minAge; },
  get chatEmbed() { return current().chatEmbed; },
  get release() { return current().release; },
};

/** Does Agora currently admit members under 18? (Drives wording about younger members, never shows an age.) */
export function youngerMembersOpen(): boolean {
  return config.minAge < 18;
}

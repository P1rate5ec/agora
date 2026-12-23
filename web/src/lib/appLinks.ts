/**
 * The two files with which this website vouches for Agora's phone app, so that its invite and group links open the app
 * instead of the browser (mobile/lib/agora/app_links.dart). Each is served only when the app's ids are configured and
 * well formed; until then the address does not exist, and every link stays in the browser. The ids are public.
 *
 * AGORA_ANDROID_APP_ID       the Android application id
 * AGORA_ANDROID_CERT_SHA256  SHA-256 fingerprint(s) of the signing certificate, comma-separated (AA:BB:...)
 * AGORA_IOS_APP_ID           <Apple team id>.<bundle id>
 */
type Env = Record<string, string | undefined>;

const ANDROID_ID = /^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$/;
const FINGERPRINT = /^([0-9A-F]{2}:){31}[0-9A-F]{2}$/;
const IOS_ID = /^[A-Z0-9]{10}\.[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/;

/** `/.well-known/assetlinks.json`, or null. One wrong fingerprint means no file: half a file fails without a word. */
export function assetLinks(env: Env = process.env): unknown {
  const id = env["AGORA_ANDROID_APP_ID"]?.trim() ?? "";
  const certs = (env["AGORA_ANDROID_CERT_SHA256"] ?? "").split(",").map((c) => c.trim().toUpperCase()).filter(Boolean);
  if (!ANDROID_ID.test(id) || certs.length === 0 || !certs.every((c) => FINGERPRINT.test(c))) return null;
  return [{
    relation: ["delegate_permission/common.handle_all_urls"],
    target: { namespace: "android_app", package_name: id, sha256_cert_fingerprints: certs },
  }];
}

/** `/.well-known/apple-app-site-association`, or null. Only the pages the app can open. */
export function appleAppSite(env: Env = process.env): unknown {
  const id = env["AGORA_IOS_APP_ID"]?.trim() ?? "";
  if (!IOS_ID.test(id)) return null;
  return { applinks: { details: [{ appIDs: [id], components: [{ "/": "/invite" }, { "/": "/join/*" }] }] } };
}

/** JSON with its type (Apple and Google both insist on it, without a redirect), or a plain 404. */
export function appLinkFile(body: unknown): Response {
  return body === null ? new Response("Not found", { status: 404, headers: { "Cache-Control": "no-store" } })
    : Response.json(body, { headers: { "Cache-Control": "public, max-age=3600" } });
}

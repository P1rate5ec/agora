// Matches services/agora/modules/notifications/router.py: pause, quiet hours, e-mail summary, browser push, test.
import { http, request } from "./http";
import type { NotificationPrefs } from "./notifications";

export type PauseChoice = "1h" | "8h" | "24h" | "forever";

export interface NotificationControls extends NotificationPrefs {
  email: { address: string | null; digest_kinds: string[]; digest_on: boolean; opted_out: boolean;
    /** Agora stopped writing to the address: it does not work ("bounce") or a mail was reported as spam. */
    problem?: "bounce" | "complaint" | null;
    /** Kinds e-mailed at once for this member. */ notice_kinds?: string[] };
  webpush: { configured: boolean; subscriptions: number };
}

export interface WebPushSubscriptionJSON {
  endpoint: string;
  keys: { p256dh: string; auth: string };
}

export const notifyPrefs = {
  controls: () => http.get<NotificationControls>("/notifications/controls"),
  pause: (duration: PauseChoice) => http.post<NotificationPrefs>("/notifications/pause", { duration }),
  resume: () => http.del<NotificationPrefs>("/notifications/pause"),
  /** Quiet hours in the member's time zone ("HH:MM"); `null` start and end turn them off. */
  setQuietHours: (start: string | null, end: string | null, timezone: string) =>
    http.put<NotificationPrefs>("/notifications/preferences",
      start && end ? { quiet_start: start, quiet_end: end, timezone } : { clear_quiet: true, timezone }),
  setEmail: (p: { email_opt_out?: boolean; email_include_body?: boolean; digest_every?: "daily" | "weekly" }) =>
    http.put<NotificationPrefs>("/notifications/preferences", p),
  /** "My mailbox works again": Agora writes to the address once more. */
  retryMail: () => http.post<{ problem: null }>("/notifications/mail-retry"),
  test: () => http.post<{ devices: number; sent: number }>("/notifications/test"),
  webPushKey: () => http.get<{ public_key: string | null; configured: boolean }>("/notifications/webpush/public-key"),
  subscribeWeb: (sub: WebPushSubscriptionJSON) =>
    http.post<{ id: string; platform: "web" }>("/notifications/webpush/subscriptions", { ...sub, app_version: "web" }),
  unsubscribeWeb: (endpoint: string) =>
    request<{ removed: boolean }>("DELETE", "/notifications/webpush/subscriptions", { query: { endpoint } }),
};

/** "in 3 h 20 min" style remaining time for a pause (null when not paused or already over). */
export function remaining(untilIso: string | null | undefined, now = Date.now()): string | null {
  if (!untilIso) return null;
  const mins = Math.ceil((new Date(untilIso).getTime() - now) / 60000);
  if (!(mins > 0)) return null;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return h ? `${h} h${m ? ` ${m} min` : ""}` : `${m} min`;
}

/** base64url VAPID key -> bytes for pushManager.subscribe. */
export function urlBase64ToBytes(base64url: string): Uint8Array {
  const pad = "=".repeat((4 - (base64url.length % 4)) % 4);
  const raw = atob((base64url + pad).replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

function sameKey(a: ArrayBuffer | null | undefined, b: Uint8Array): boolean {
  if (!a) return true;  // the browser does not say
  const x = new Uint8Array(a);
  return x.length === b.length && x.every((v, i) => v === b[i]);
}

const OWNER = "agora.push.member";  // who turned notifications on in this browser
const allowed = () => typeof window !== "undefined" && "serviceWorker" in navigator && "Notification" in window && Notification.permission === "granted";
/** Did this member turn browser notifications on here? */
const mine = (userId: string) => allowed() && localStorage.getItem(OWNER) === userId;

/** Tells Agora about this browser's subscription again, for the member who turned notifications on here: browsers renew it on
 * their own, and Agora forgets it at sign-out and when it expired. Silent; asks for nothing. */
export async function refreshBrowserPush(userId: string): Promise<boolean> {
  if (!mine(userId)) return false;
  const reg = await navigator.serviceWorker.getRegistration("/push-sw.js");
  if (!(await reg?.pushManager?.getSubscription())) return false;
  return (await enableBrowserPush(userId)).ok;
}

/** At sign-out: this browser gets nothing more until the member is back (it may be shared). Never holds up signing out. */
export async function silenceBrowserPush(userId: string): Promise<void> {
  if (!mine(userId)) return;
  const stop = async () => {
    const reg = await navigator.serviceWorker.getRegistration("/push-sw.js");
    const sub = await reg?.pushManager.getSubscription();
    if (sub) await notifyPrefs.unsubscribeWeb(sub.endpoint);
  };
  await Promise.race([stop().catch(() => undefined), new Promise((r) => setTimeout(r, 1500))]);
}

/** Turn on browser notifications: register the service worker, ask permission (only now, after the member's
 * click), subscribe, and send the subscription to Agora. Returns a sentence for the member. */
export async function enableBrowserPush(userId?: string): Promise<{ ok: boolean; message: string }> {
  if (typeof window === "undefined" || !("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
    return { ok: false, message: "This browser cannot show notifications from Agora." };
  }
  const { public_key: key, configured } = await notifyPrefs.webPushKey();
  if (!configured || !key) return { ok: false, message: "Browser notifications are not available on this server yet." };
  const permission = await Notification.requestPermission();
  if (permission !== "granted") {
    return { ok: false, message: "Notifications are blocked for Agora in this browser. You can allow them in the browser's site settings." };
  }
  const reg = await navigator.serviceWorker.register("/push-sw.js");
  await navigator.serviceWorker.ready;
  // A subscription made with another server key gets nothing any more: it is replaced, not kept.
  const old = await reg.pushManager.getSubscription();
  const stale = !!old && !sameKey(old.options?.applicationServerKey, urlBase64ToBytes(key));
  if (stale) await old.unsubscribe();
  const sub = (stale ? null : old)
    ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToBytes(key) as BufferSource }));
  const json = sub.toJSON() as { endpoint?: string; keys?: { p256dh?: string; auth?: string } };
  if (!json.endpoint || !json.keys?.p256dh || !json.keys?.auth) return { ok: false, message: "The browser did not finish setting up notifications." };
  await notifyPrefs.subscribeWeb({ endpoint: json.endpoint, keys: { p256dh: json.keys.p256dh, auth: json.keys.auth } });
  if (userId) localStorage.setItem(OWNER, userId);
  return { ok: true, message: "Browser notifications are on for this browser." };
}

export async function disableBrowserPush(): Promise<void> {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) return;
  const reg = await navigator.serviceWorker.getRegistration("/push-sw.js");
  const sub = await reg?.pushManager.getSubscription();
  localStorage.removeItem(OWNER);
  if (!sub) return;
  await notifyPrefs.unsubscribeWeb(sub.endpoint);
  await sub.unsubscribe();
}

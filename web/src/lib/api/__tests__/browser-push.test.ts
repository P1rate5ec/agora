// Browser notifications: on for the member who turned them on here, silent after sign-out, renewed when they are back.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { disableBrowserPush, enableBrowserPush, notifyPrefs, refreshBrowserPush, silenceBrowserPush } from "../notifyprefs";

const KEY = "AQID";  // bytes 1 2 3
function sub(key: number[], endpoint = "https://push.example/1") {
  return { endpoint, options: { applicationServerKey: new Uint8Array(key).buffer }, unsubscribe: vi.fn(async () => true),
    toJSON: () => ({ endpoint, keys: { p256dh: "p", auth: "a" } }) };
}
let current: ReturnType<typeof sub> | null;
const subscribe = vi.fn(async () => (current = sub([1, 2, 3], "https://push.example/new")));

beforeEach(() => {
  localStorage.clear();
  current = null;
  subscribe.mockClear();
  const reg = { pushManager: { getSubscription: async () => current, subscribe } };
  vi.stubGlobal("PushManager", class {});
  vi.stubGlobal("Notification", { permission: "granted", requestPermission: async () => "granted" });
  Object.defineProperty(navigator, "serviceWorker", { configurable: true,
    value: { register: async () => reg, ready: Promise.resolve(reg), getRegistration: async () => reg } });
  vi.spyOn(notifyPrefs, "webPushKey").mockResolvedValue({ public_key: KEY, configured: true });
  vi.spyOn(notifyPrefs, "subscribeWeb").mockResolvedValue({ id: "d", platform: "web" });
  vi.spyOn(notifyPrefs, "unsubscribeWeb").mockResolvedValue({ removed: true });
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  delete (navigator as unknown as Record<string, unknown>).serviceWorker;
});

describe("browser notifications", () => {
  it("replaces a subscription made with another server key", async () => {
    const old = sub([9, 9]);
    current = old;
    expect((await enableBrowserPush("u1")).ok).toBe(true);
    expect(old.unsubscribe).toHaveBeenCalled();
    expect(notifyPrefs.subscribeWeb).toHaveBeenCalledWith(expect.objectContaining({ endpoint: "https://push.example/new" }));
  });

  it("is renewed only for the member who turned it on", async () => {
    await enableBrowserPush("u1");
    vi.mocked(notifyPrefs.subscribeWeb).mockClear();
    expect(await refreshBrowserPush("u2")).toBe(false);
    expect(notifyPrefs.subscribeWeb).not.toHaveBeenCalled();
    expect(await refreshBrowserPush("u1")).toBe(true);
    expect(notifyPrefs.subscribeWeb).toHaveBeenCalledTimes(1);
  });

  it("goes silent at sign-out and stays off once turned off", async () => {
    await enableBrowserPush("u1");
    await silenceBrowserPush("u1");
    expect(notifyPrefs.unsubscribeWeb).toHaveBeenCalledWith("https://push.example/new");
    expect(current!.unsubscribe).not.toHaveBeenCalled();
    await disableBrowserPush();
    expect(await refreshBrowserPush("u1")).toBe(false);
  });
});

import { afterEach, describe, expect, it, vi } from "vitest";
import { GET as android } from "@/app/.well-known/assetlinks.json/route";
import { GET as ios } from "@/app/.well-known/apple-app-site-association/route";
import { appleAppSite, assetLinks } from "@/lib/appLinks";

const CERT = Array.from({ length: 32 }, (_, i) => i.toString(16).padStart(2, "0")).join(":");
const ANDROID = { AGORA_ANDROID_APP_ID: "org.example.app", AGORA_ANDROID_CERT_SHA256: CERT };

afterEach(() => vi.unstubAllEnvs());

describe("the files that let links open the phone app", () => {
  it("do not exist until the ids are configured", async () => {
    for (const k of ["AGORA_ANDROID_APP_ID", "AGORA_ANDROID_CERT_SHA256", "AGORA_IOS_APP_ID"]) vi.stubEnv(k, "");
    for (const get of [android, ios]) expect(get().status).toBe(404);
  });

  it("name the app, as JSON", async () => {
    for (const [k, v] of Object.entries({ ...ANDROID, AGORA_IOS_APP_ID: "ABCDE12345.org.example.app" })) vi.stubEnv(k, v);
    const a = android();
    expect(a.status).toBe(200);
    expect(a.headers.get("content-type")).toContain("application/json");
    expect(await a.json()).toEqual([{ relation: ["delegate_permission/common.handle_all_urls"],
      target: { namespace: "android_app", package_name: "org.example.app", sha256_cert_fingerprints: [CERT.toUpperCase()] } }]);
    const i = ios();
    expect(i.headers.get("content-type")).toContain("application/json");
    expect(await i.json()).toEqual({ applinks: { details: [{ appIDs: ["ABCDE12345.org.example.app"],
      components: [{ "/": "/invite" }, { "/": "/join/*" }] }] } });
  });

  it("take several certificates, and refuse anything malformed", () => {
    expect(assetLinks({ ...ANDROID, AGORA_ANDROID_CERT_SHA256: `${CERT}, ${CERT}` })).not.toBeNull();
    expect(assetLinks({ ...ANDROID, AGORA_ANDROID_CERT_SHA256: `${CERT},AA:BB` })).toBeNull();
    expect(assetLinks({ ...ANDROID, AGORA_ANDROID_APP_ID: "app" })).toBeNull();
    expect(assetLinks({ AGORA_ANDROID_APP_ID: "org.example.app" })).toBeNull();
    for (const id of ["org.example.app", "ABCDE12345", "ABCDE12345.*", "abcde12345.org.example"]) {
      expect(appleAppSite({ AGORA_IOS_APP_ID: id })).toBeNull();
    }
  });
});

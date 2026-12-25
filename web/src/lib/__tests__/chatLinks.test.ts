import { describe, expect, it } from "vitest";
import { channelUrl, conversationKey, dmUrl, openHref, placeOf, placeUrl, safePlace } from "../chatLinks";
import { config } from "../config";

describe("chat deep links (LIVE-052)", () => {
  it("opens a group's own channel by engine id", () => {
    expect(channelUrl("31")).toBe(`${config.chatUrl}/#narrow/channel/31`);
  });
  it("opens the intro chat from a conversation id", () => {
    expect(dmUrl("dm:12,31")).toBe(`${config.chatUrl}/#narrow/dm/12,31-dm`);
    expect(dmUrl("dm:12,31,99")).toBe(`${config.chatUrl}/#narrow/dm/12,31,99-group`);
  });
  it("falls back to the inbox only without a conversation", () => {
    expect(dmUrl(null)).toBe(`${config.chatUrl}/#inbox`);
    expect(dmUrl("garbage")).toBe(`${config.chatUrl}/#inbox`);
  });
});

describe("chats inside Agora", () => {
  it("turns any chat link into an Agora address and back", () => {
    const href = openHref(`${config.chatUrl}/#narrow/channel/31-bayes/topic/week.205/near/880`);
    expect(href).toBe("/chats/open?at=narrow%2Fchannel%2F31-bayes%2Ftopic%2Fweek.205%2Fnear%2F880");
    const at = new URL(href, "http://x").searchParams.get("at")!;
    expect(placeUrl(at)).toBe(`${config.chatUrl}/#narrow/channel/31-bayes/topic/week.205/near/880`);
  });
  it("lets only known chat places through; everything else is the inbox", () => {
    for (const ok of ["inbox", "recent", "feed", "narrow/dm/12,99-group"]) expect(safePlace(ok)).toBe(ok);
    for (const bad of [null, "", "settings/your-account", "narrow/", "narrow/a b", 'narrow/"x', "https://x.example", `narrow/${"a".repeat(901)}`]) {
      expect(safePlace(bad)).toBe("inbox");
    }
    expect(placeOf("https://chat.example/login/")).toBeNull();
  });
  it("recognises the same conversation in every address form", () => {
    expect(conversationKey("#narrow/channel/31-bayes/topic/x")).toBe("channel:31");
    expect(conversationKey("narrow/dm/99,12-group")).toBe("dm:12,99");
    expect(conversationKey("narrow/dm/12,31,99-group", "31")).toBe("dm:12,99");
    expect(conversationKey("narrow/dm/12-dm", "12")).toBe("dm:12");
    expect(conversationKey("inbox")).toBeNull();
  });
});

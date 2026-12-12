import { afterEach, describe, expect, it } from "vitest";
import { MOCK_SIGNED_OUT_KEY, endMockSignedOut, mockSignedOut } from "../mockSwitch";
import { devSession, getSession, setSession } from "../session";

type W = Window & { __AGORA_CONFIG__?: Record<string, unknown> };
const setMock = (on: boolean) => { (window as W).__AGORA_CONFIG__ = { mock: on }; };

afterEach(() => {
  delete (window as W).__AGORA_CONFIG__;
  window.sessionStorage.clear();
  window.history.replaceState(null, "", "/");
});

describe("?mock=signedout", () => {
  it("does nothing outside mock mode: no sign-out, nothing stored", () => {
    setMock(false);
    setSession(devSession("u_ada"));
    window.history.replaceState(null, "", "/signin?mock=signedout");
    expect(mockSignedOut()).toBe(false);
    expect(getSession()).not.toBeNull();
    expect(window.sessionStorage.getItem(MOCK_SIGNED_OUT_KEY)).toBeNull();
    // A flag left in storage is ignored too.
    window.sessionStorage.setItem(MOCK_SIGNED_OUT_KEY, "1");
    expect(mockSignedOut()).toBe(false);
  });

  it("in mock mode signs the tab out and keeps it out until ?mock=signedin or the sign-in button", () => {
    setMock(true);
    setSession(devSession("u_ada"));
    window.history.replaceState(null, "", "/?mock=signedout");
    expect(mockSignedOut()).toBe(true);
    expect(getSession()).toBeNull();
    window.history.replaceState(null, "", "/signin");
    expect(mockSignedOut()).toBe(true);
    window.history.replaceState(null, "", "/?mock=signedin");
    expect(mockSignedOut()).toBe(false);
    window.history.replaceState(null, "", "/?mock=signedout");
    expect(mockSignedOut()).toBe(true);
    endMockSignedOut();
    window.history.replaceState(null, "", "/");
    expect(mockSignedOut()).toBe(false);
  });
});

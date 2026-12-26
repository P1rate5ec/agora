// The privacy page may only promise what the code and the signed contracts back.
import { expect, it } from "vitest";
import { privacyFor } from "@/content/legal/privacy";

const text = JSON.stringify(privacyFor(18));

it("makes no unconfirmed promise about AI providers or storage", () => {
  expect(text).not.toMatch(/zero[- ]data[- ]retention/i);
  expect(text).not.toMatch(/don't store your content/i);
  expect(text).not.toMatch(/at rest/i);
});

it("says AI is opt-in, and how long the provider may keep what it is sent", () => {
  expect(text).toMatch(/AI features are off by default/);
  expect(text).toMatch(/deletes requests and answers within 30 days, unless/);
});

// The privacy page may only promise what the code and the signed contracts back.
import { expect, it } from "vitest";
import { ACCOUNT } from "@/content/help/articles-account";
import { privacyFor } from "@/content/legal/privacy";

const text = JSON.stringify(privacyFor(18));

it("makes no unconfirmed promise about AI providers or storage", () => {
  expect(text).not.toMatch(/zero[- ]data[- ]retention/i);
  expect(text).not.toMatch(/don't store your content/i);
  expect(text).not.toMatch(/at rest/i);
});

it("says AI is opt-in and how long the provider may keep what it is sent, for a lawyer to confirm", () => {
  expect(text).toMatch(/AI features are off by default for private content/);
  expect(text).toMatch(/deletes requests and answers within 30 days, unless/);
  expect(text).toMatch(/TBD by lawyer: confirm contract terms/);
});

it("does not promise that deletion removes everything: it says what stays, without a name", () => {
  const help = JSON.stringify(ACCOUNT);
  for (const page of [text, help]) {
    expect(page).not.toMatch(/account and content are permanently deleted/);
    expect(page).toMatch(/Messages you sent stay|messages you sent stay/);
  }
  expect(text).toMatch(/TBD by lawyer: confirm what may be kept after deletion/);
});

/**
 * Whether this build carries the mock API. next.config.ts inlines AGORA_MOCK_BUILD, so in a real production build
 * `mockBuild` is the constant false and no mock code or fixture is emitted. Write the check as
 * `if (process.env.AGORA_MOCK_BUILD !== "0") await import("./mock/...")`: only the literal form is dropped by the
 * bundler. Unset (vitest, dev) keeps the mock.
 */
export const NO_MOCK = "This build has no mock data. Build it with NEXT_PUBLIC_API_MOCK=1 to use mock mode.";

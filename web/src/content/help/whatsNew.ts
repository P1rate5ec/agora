/** "What's new" changelog, newest first. Plain, member-facing language; no engine names. */
/** An item about a feature of `module` is listed only while that module is on (GET /v1/features). */
export type ChangeItem = string | { text: string; module: string };
export interface ChangeEntry { date: string; title: string; items: ChangeItem[] }
export const itemText = (i: ChangeItem): string => (typeof i === "string" ? i : i.text);

export const WHATS_NEW: ChangeEntry[] = [
  {
    date: "2026-12-10",
    title: "Radiants, rank badges and avatars",
    items: [
      { text: "Radiants work like karma: upvotes on your questions and Home posts, and on your answers and replies, earn post and comment Radiants. Downvotes take them away; awards add more.", module: "reputation" },
      { text: "Cosmic ladder rank badges next to names: moon, planet, star, nebula and galaxy, with orbit rings for each level. You can hide yours in Settings.", module: "reputation" },
      { text: "Build your own avatar, or upload a picture. Agora removes location and camera details from pictures before saving them.", module: "avatars" },
    ],
  },
  {
    date: "2026-12-07",
    title: "Help, safety and account tools",
    items: [
      "A help centre with searchable articles, and a contact page that works even when you can't sign in.",
      "Follow your support requests under Settings.",
      "A status page that shows whether each part of Agora is up.",
      "Draft Terms of Service, Privacy policy and Community rules, published for review.",
      "Account security: two-factor sign-in, passkeys, recovery codes, signed-in devices and login alerts.",
      { text: "Vault recovery with a recovery key or trusted contacts.", module: "vault" },
      "Safety tools: mute, restrict, muted words and who can contact you.",
      "Notification quiet hours and pause all; text size, reduced motion, high contrast and French.",
    ],
  },
  {
    date: "2026-12-06",
    title: "Reputation and private messaging",
    items: [
      { text: "Secure messages: messages encrypted on your device (not independently reviewed yet), with bring-your-own PGP keys.", module: "securemsg" },
      { text: "Reputation: ranks and awards, with a setting for who can see them.", module: "reputation" },
    ],
  },
  {
    date: "2026-12-05",
    title: "Connect your AI",
    items: [
      { text: "Use Agora from the AI assistant you already have, with per-group permissions and approvals.", module: "byoagent" },
      { text: "Surveys and polls.", module: "surveys" },
      { text: "Startups and business pages.", module: "business" },
    ],
  },
];

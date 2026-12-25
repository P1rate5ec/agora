/** What Secure messages protect and what they do not. One wording for the /secure page and the help article; keep
 * docs/security/WEB_CLIENT.md, the module README and the Privacy Policy in step. Do not claim more: not "Agora cannot
 * read", "even we", "quantum-safe" or "end-to-end encrypted" without the limits next to it. */
export const SECURE_SUMMARY = "Messages to one person or a small group, encrypted on your device before they reach Agora.";
export const SECURE_WARNING = "New, and not yet checked by outside security experts. If a leak would do serious harm, do not rely on it alone.";
export const SECURE_LIMITS: readonly string[] = [
  "Your keys are made and kept on your devices. Agora stores only the encrypted form of a message, until the devices it is for pick it up, or for a limited time (normally 14 days), and then deletes it.",
  "Agora can still see who writes to whom and when, roughly how long a message is, and who is in which group.",
  "The first time you write to someone, you rely on Agora to give you the right keys. Comparing the safety number settles that. After that, a changed key stops sending until you decide.",
  "This website itself comes from Agora each time you open it, so it cannot fully protect you from someone who takes control of Agora's servers. Agora could also hold a message back.",
  "Whoever gets both a device's stored data and its passphrase can read the messages on it, and older encrypted messages they recorded (there is no \u201cforward secrecy\u201d).",
  "Disappearing messages are deleted by the devices that got them. Nothing stops someone from copying one first.",
  "Group chat and direct messages in Agora's chat are not end-to-end encrypted. This page is separate from them.",
];

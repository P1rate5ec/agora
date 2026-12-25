/**
 * The two-way messages between an open conversation in Agora (components/chat/ChatFrame.tsx) and the chat app inside
 * its frame (infra/engine-brand/static/embed.js). Everything that arrives is checked: it must come from that frame, from
 * the chat app's own origin, and have one of the few known shapes. Message text, keys and names never pass here.
 */
import { config } from "./config";
import { safePlace } from "./chatLinks";

export type FrameState = "loading" | "signin" | "signin-needed" | "page" | "ready";
export type FrameMessage =
  /** Where the chat app is in its start-up; `user` (with "ready") = whose chat account this browser is signed in to. */
  | { type: "state"; state: FrameState; user: string | null }
  /** The member moved to another conversation inside the frame. */
  | { type: "at"; place: string }
  /** The member clicked a link to an Agora page inside a message. */
  | { type: "open"; path: string };
export type ToFrame =
  | { type: "hello"; scheme: "dark" | "light"; tidy: boolean }
  | { type: "theme"; scheme: "dark" | "light" }
  | { type: "go"; place: string }
  | { type: "switch" };

const STATES: readonly FrameState[] = ["loading", "signin", "signin-needed", "page", "ready"];

export function chatOrigin(): string | null {
  try {
    return new URL(config.chatUrl).origin;
  } catch {
    return null;
  }
}

/** A path of this app, or null. Only a path ever comes out: never another site ("//host", "/\\host"), never a scheme. */
export function agoraPath(path: unknown): string | null {
  if (typeof path !== "string" || path.length > 2000 || !path.startsWith("/")) return null;
  try {
    const here = window.location.origin;
    const u = new URL(path, here);
    return u.origin === here && !u.pathname.startsWith("//") ? u.pathname + u.search + u.hash : null;
  } catch {
    return null;
  }
}

/** Reads a window message; null = not from this frame, not from the chat app, or not a known message. */
export function readFrameMessage(e: Pick<MessageEvent, "source" | "origin" | "data">, frame: Window | null | undefined): FrameMessage | null {
  if (!frame || e.source !== frame || e.origin !== chatOrigin()) return null;
  const d = e.data as Record<string, unknown> | null;
  if (!d || typeof d !== "object" || d.source !== "agora-chat") return null;
  if (d.type === "state" && STATES.includes(d.state as FrameState)) {
    return { type: "state", state: d.state as FrameState, user: typeof d.user === "string" && /^\d{1,18}$/.test(d.user) ? d.user : null };
  }
  if (d.type === "at" && typeof d.place === "string") return { type: "at", place: safePlace(d.place.replace(/^#/, "")) };
  if (d.type === "open") {
    const path = agoraPath(d.path);
    return path ? { type: "open", path } : null;
  }
  return null;
}

export function tellFrame(frame: Window | null | undefined, msg: ToFrame): void {
  const origin = chatOrigin();
  if (!frame || !origin) return;
  const out = msg.type === "go" ? { ...msg, place: `#${safePlace(msg.place)}` } : msg;
  frame.postMessage({ source: "agora", ...out }, origin);
}

/** Agora's look right now (the member's theme choice, or the device's). */
export function currentScheme(): "dark" | "light" {
  return getComputedStyle(document.documentElement).colorScheme.includes("light") ? "light" : "dark";
}

/** Calls back when the theme changes: the switch sets <html data-theme>, "system" follows the device. */
export function onSchemeChange(fn: (s: "dark" | "light") => void): () => void {
  const tell = () => fn(currentScheme());
  const seen = new MutationObserver(tell);
  seen.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  const mq = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: light)") : null;
  mq?.addEventListener?.("change", tell);
  return () => { seen.disconnect(); mq?.removeEventListener?.("change", tell); };
}

/** This browser could not show chats inside Agora (an extension, a policy, an old browser): remembered for this tab, so
 * the next conversation offers the new tab at once instead of waiting again. "Try again" clears it. */
const BLOCKED = "agora.chat.noframe";
export function frameBlocked(): boolean {
  try { return window.sessionStorage.getItem(BLOCKED) === "1"; } catch { return false; }
}
export function setFrameBlocked(on: boolean): void {
  try {
    if (on) window.sessionStorage.setItem(BLOCKED, "1");
    else window.sessionStorage.removeItem(BLOCKED);
  } catch { /* storage blocked: it just waits again next time */ }
}

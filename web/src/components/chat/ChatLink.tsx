"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { config } from "@/lib/config";
import { openHref } from "@/lib/chatLinks";

/** Every link to a conversation. With chats inside Agora (config.chatEmbed) it opens the conversation here, in the same
 * tab; without it, the chat app in a new tab as before, and `newTab` (read by screen readers) says so. `url` is what
 * lib/chatLinks returns (channelUrl, dmUrl, narrowUrl). */
export function ChatLink({ url, className, label, onClick, children, newTab = "(opens in a new tab)", current }: {
  url: string; className?: string; label?: string; onClick?: () => void; children: ReactNode; newTab?: string | null; current?: boolean;
}) {
  if (config.chatEmbed) {
    return <Link href={openHref(url)} className={className} aria-label={label} aria-current={current || undefined} onClick={onClick}>{children}</Link>;
  }
  return (
    <a href={url} className={className} aria-label={label} target="_blank" rel="noreferrer" onClick={onClick}>
      {children}{newTab && <>{" "}<span className="sr-only">{newTab}</span></>}
    </a>
  );
}

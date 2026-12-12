"use client";
import { useEffect, useRef, useState } from "react";
import type { FeedStatus } from "@/lib/api/feed";
import { useT } from "@/lib/i18n";
import { BottomSheet, Fab } from "@/components/kit";
import { Composer } from "./Composer";
import { useIsPhone } from "./hooks";

/** Where Home's composer lives. Phones: a Fab opens it in a BottomSheet (the feed starts right under the tabs; the
 * draft survives closing the sheet). Wider screens: a compact one-line row above the feed that opens up in place.
 * `open`/`onOpenChange` let an empty state's "Write a post" open it too.
 * No flash: which one shows is decided by a CSS breakpoint (.home-fab / .home-compose in home.css), not by matchMedia
 * after mount, so the server-rendered page already looks right on a phone. The hook only drops the hidden inline
 * composer once the client knows it is on a phone. */
export function HomeComposer({ onPosted, open, onOpenChange }: {
  onPosted: (id: string, status: FeedStatus | null) => void;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useT();
  const phone = useIsPhone();
  const [foot, setFoot] = useState<HTMLDivElement | null>(null);
  const inline = useRef<HTMLDivElement>(null);
  // Wide screens: "Write a post" (from an empty state) focuses the inline composer instead of opening a sheet.
  useEffect(() => {
    if (phone || !open) return;
    const el = inline.current?.querySelector("textarea");
    el?.scrollIntoView?.({ block: "center" });
    el?.focus();
    onOpenChange(false);
  }, [phone, open, onOpenChange]);
  return (
    <>
      {!phone && (
        <div className="home-compose" ref={inline}>
          <Composer onPosted={onPosted} />
        </div>
      )}
      <Fab label={t("feed.writeLabel")} icon="write" className="home-fab" onClick={() => onOpenChange(true)} />
      <BottomSheet open={open && phone} onClose={() => onOpenChange(false)} title={t("home.compose")} closeLabel={t("feed.compose.close")}
        footer={<div ref={setFoot} className="cmp-foot" />}>
        <Composer variant="sheet" actionsTarget={foot} autoFocus
          onPosted={(id, st) => { onOpenChange(false); onPosted(id, st); }} />
      </BottomSheet>
    </>
  );
}

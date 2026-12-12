"use client";
import type { ReactNode } from "react";
import { SettingsNav } from "@/components/settings/SettingsNav";
import "@/styles/settings.css";

/** Settings (M10): a section rail on desktop and one section at a time; on phones the rail hides and /settings is an
 * index list that opens one route per section. */
export default function SettingsLayout({ children }: { children: ReactNode }) {
  return (
    <div className="st-layout">
      <SettingsNav />
      <div className="st-body">{children}</div>
    </div>
  );
}

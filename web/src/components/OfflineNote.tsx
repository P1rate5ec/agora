"use client";
import { useEffect, useState } from "react";
import { useT } from "@/lib/i18n";

/** True while the browser says it is offline. */
export function useOnline(): boolean {
  const [online, setOnline] = useState(true);
  useEffect(() => {
    const sync = () => setOnline(navigator.onLine);
    sync();
    window.addEventListener("online", sync);
    window.addEventListener("offline", sync);
    return () => { window.removeEventListener("online", sync); window.removeEventListener("offline", sync); };
  }, []);
  return online;
}

/** The app-wide "you are offline" line (in the shell, so every screen says it). What was typed stays on the page, and
 * screens that failed to load fetch again when the connection returns (lib/useApi). */
export function OfflineNote() {
  const t = useT();
  const online = useOnline();
  if (online) return null;
  return <p role="status" className="alert small">{t("shell.offline")}</p>;
}

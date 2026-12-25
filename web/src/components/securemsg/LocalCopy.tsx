"use client";
import { useEffect, useState } from "react";
import { ConfirmButton } from "@/components/Confirm";
import { useT } from "@/lib/i18n";

const lib = () => import("@/lib/securemsg/forget");

/** Shown when an account is about to go: secure messages in this browser are not on Agora, so they stay until removed here. */
export function LocalSecureMessages() {
  const [owner, setOwner] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  const t = useT();
  useEffect(() => {
    let alive = true;
    lib().then((l) => l.localOwner()).then((u) => { if (alive) setOwner(u); }).catch(() => undefined);
    return () => { alive = false; };
  }, []);
  if (!owner) return said ? <p className="small" role="status">{said}</p> : null;
  return (
    <div className="stack">
      <p className="small">{t("settings.data.del.secureLocal")}</p>
      {said && <p className="small" role="alert">{said}</p>}
      <div><ConfirmButton label={t("settings.data.del.secureRemove")} yesLabel={t("settings.data.del.secureYes")} question={t("settings.data.del.secureAsk")}
        onConfirm={async () => {
          try { await (await lib()).forgetLocal(owner); setOwner(null); setSaid(t("settings.data.del.secureGone")); } catch { setSaid(t("settings.data.del.secureFailed")); }
        }} /></div>
    </div>
  );
}

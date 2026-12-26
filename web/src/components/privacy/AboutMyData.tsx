"use client";
// "What Agora knows about you": for each feature the member can use, in plain words, what is kept, who sees it, how
// long, and what deletion does. The words live with the code they describe: services/agora/modules/<feature>/data/privacy.json.
import { useState } from "react";
import { privacy } from "@/lib/api/privacy";
import { useApi } from "@/lib/useApi";
import { useT } from "@/lib/i18n";
import { Async } from "@/components/ui";
import { BottomSheet } from "@/components/kit";
import { SettingsRow } from "@/components/settings/Rows";

const PARTS = [["holds", "settings.data.about.holds"], ["seen_by", "settings.data.about.seen"], ["kept", "settings.data.about.kept"],
  ["on_delete", "settings.data.about.del"]] as const;

function List() {
  const state = useApi(() => privacy.aboutMyData());
  const t = useT();
  return (
    <Async state={state}>{(features) => (
      <div className="stack">
        {features.map((f) => (
          <details key={f.key} className="st-details">
            <summary>{f.name}</summary>
            <dl className="stack small">
              {PARTS.map(([key, label]) => (
                <div key={key}><dt className="muted">{t(label)}</dt><dd style={{ margin: 0 }}>{f[key]}</dd></div>
              ))}
            </dl>
          </details>
        ))}
        <p className="small muted">{t("settings.data.about.all")}</p>
      </div>
    )}</Async>
  );
}

export function AboutMyData() {
  const [open, setOpen] = useState(false);
  const t = useT();
  return (
    <>
      <div className="st-inrows">
        <SettingsRow glyph="private" title={t("settings.data.about.title")} summary={t("settings.data.about.hint")} expanded={open}
          onClick={() => setOpen(true)} />
      </div>
      <BottomSheet open={open} onClose={() => setOpen(false)} width={560} title={t("settings.data.about.title")}>
        {open && <List />}
      </BottomSheet>
    </>
  );
}

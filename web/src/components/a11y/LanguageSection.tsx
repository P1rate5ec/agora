"use client";
import { Select } from "@/components/kit/Select";
import { Glyph } from "@/components/Glyph";
import { LANGS, useLang, useT, type Lang } from "@/lib/i18n";

/** Settings card: interface language (English / Français), saved on this device. */
export function LanguageSection() {
  const t = useT();
  const [lang, setLang] = useLang();
  return (
    <section id="language" className="card stack" aria-labelledby="lang-h">
      <h2 id="lang-h" className="gh"><Glyph k="talk" />{t("settings.lang.title")}</h2>
      <div className="field">
        <label htmlFor="lang-select">{t("settings.lang.label")}</label>
        <Select id="lang-select" value={lang} onChange={(v) => setLang(v as Lang)} aria-describedby="lang-hint" options={LANGS.map((l) => ({ value: String(l.id), label: l.label }))} />
        <span id="lang-hint" className="hint">{t("settings.lang.hint")}</span>
      </div>
    </section>
  );
}

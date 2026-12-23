"use client";
import { Select } from "@/components/kit/Select";
import { toast } from "@/components/kit";
import { notifications } from "@/lib/api/notifications";
import { getSession } from "@/lib/auth/session";
import { Glyph } from "@/components/Glyph";
import { LANGS, translate, useLang, useT, type Lang } from "@/lib/i18n";

/** Settings card: interface language (English / Français), saved on this device; for a signed-in member it is also the
 * language of the e-mail Agora sends them. */
export function LanguageSection() {
  const t = useT();
  const [lang, setLang] = useLang();
  async function choose(next: Lang) {
    setLang(next);
    if (!getSession()) return;
    try {
      await notifications.setPrefs({ language: next });
    } catch {
      toast({ message: translate(next, "settings.lang.mailFailed"), tone: "error" });
    }
  }
  return (
    <section id="language" className="card stack" aria-labelledby="lang-h">
      <h2 id="lang-h" className="gh"><Glyph k="talk" />{t("settings.lang.title")}</h2>
      <div className="field">
        <label htmlFor="lang-select">{t("settings.lang.label")}</label>
        <Select id="lang-select" value={lang} onChange={(v) => void choose(v as Lang)} aria-describedby="lang-hint" options={LANGS.map((l) => ({ value: String(l.id), label: l.label }))} />
        <span id="lang-hint" className="hint">{t("settings.lang.hint")}</span>
      </div>
    </section>
  );
}

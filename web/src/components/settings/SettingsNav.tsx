"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useT } from "@/lib/i18n";
import { Glyph } from "../Glyph";
import { RowList, SettingsRow } from "./Rows";
import { SECTIONS } from "./sections";

/** Desktop rail (M10): one link per section, the open one marked. Hidden on phones, where /settings is the index. */
export function SettingsNav() {
  const t = useT();
  const pathname = usePathname() ?? "";
  return (
    <nav className="st-nav" aria-label={t("settings.sections")}>
      <p className="st-nav-h" aria-hidden="true">{t("settings.title")}</p>
      <ul>
        {SECTIONS.map((s) => {
          const href = `/settings/${s.id}`;
          return (
            <li key={s.id}>
              <Link href={href} aria-current={pathname === href ? "page" : undefined}>
                <Glyph k={s.glyph} size="sm" /><span>{t(s.label)}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/** Phone index (M10): one row per section with a one-line summary; each opens /settings/<section>. */
export function SettingsIndex() {
  const t = useT();
  return (
    <RowList label={t("settings.sections")}>
      {SECTIONS.map((s) => (
        <SettingsRow key={s.id} href={`/settings/${s.id}`} glyph={s.glyph} title={t(s.label)} summary={t(s.summary)} />
      ))}
    </RowList>
  );
}

"use client";
import { useLang } from "@/lib/i18n";
import { formatAbsolute, formatDate, formatDay } from "./index";

/** A date as members see it: short text ("6d", "Dec 5"), the absolute date and time in the title, and the machine
 * date in dateTime. `day` shows the calendar date even when recent (deadlines, "member since"). */
export function When({ at, day = false, className, prefix }: { at: string; day?: boolean; className?: string; prefix?: string }) {
  const [lang] = useLang();
  const text = day ? formatDay(at, { lang }) : formatDate(at, { lang });
  if (!text) return null;
  return <time className={className} dateTime={at} title={formatAbsolute(at, { lang })}>{prefix}{text}</time>;
}

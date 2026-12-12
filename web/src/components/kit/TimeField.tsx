"use client";
import { useLang } from "@/lib/i18n";
import { formatHm } from "@/lib/format";
import { Select, type SelectProps } from "./Select";

const pad = (n: number) => String(n).padStart(2, "0");

/** Time of day picker (S11) that replaces <input type="time">: a kit Select of times every `step` minutes (default 30),
 * shown in the interface language ("10:00 PM" / "22 h 00"). Value and onChange use "HH:MM" (24h), like the native input. */
export function TimeField({ value, onChange, step = 30, ...rest }: Omit<SelectProps, "options" | "look" | "value"> & { value: string; step?: number }) {
  const [lang] = useLang();
  const values: string[] = [];
  for (let m = 0; m < 24 * 60; m += step) values.push(`${pad(Math.floor(m / 60))}:${pad(m % 60)}`);
  const v = (value ?? "").slice(0, 5);
  if (v && !values.includes(v)) { values.push(v); values.sort(); }
  return <Select {...rest} value={v} onChange={onChange} options={values.map((x) => ({ value: x, label: formatHm(x, { lang }) }))} />;
}

"use client";
// A bot's settings, drawn from the schema the server sends (label, help, type, choices). Values are kept as typed
// and turned into the API shape by `changedSettings`.
import type { SettingField } from "@/lib/api/bots";
import { Select } from "@/components/kit/Select";

export type SettingValues = Record<string, string | boolean>;

function asText(f: SettingField, v: unknown): string | boolean {
  if (f.type === "boolean") return v === true;
  if (f.type === "list") return Array.isArray(v) ? v.join("\n") : "";
  return v === undefined || v === null ? "" : String(v);
}

export function initialSettings(fields: SettingField[], config: Record<string, unknown> = {}): SettingValues {
  return Object.fromEntries(fields.map((f) => [f.key, asText(f, config[f.key] ?? f.default)]));
}

function parsed(f: SettingField, v: string | boolean): unknown {
  if (f.type === "boolean") return v === true;
  const s = String(v).trim();
  if (f.type === "list") return s.split(/[\n,]/).map((x) => x.trim()).filter(Boolean);
  if (f.type === "choice") return f.options?.find((o) => String(o.value) === s)?.value ?? s;
  return s;
}

/** Only what the member changed. An emptied field goes back to the default (null). */
export function changedSettings(fields: SettingField[], before: SettingValues, after: SettingValues): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const f of fields) {
    if (after[f.key] === before[f.key]) continue;
    const v = parsed(f, after[f.key] ?? "");
    out[f.key] = v === "" || (Array.isArray(v) && v.length === 0) ? null : v;
  }
  return out;
}

export function SettingsFields({ fields, values, onChange, idPrefix }: {
  fields: SettingField[]; values: SettingValues; onChange: (v: SettingValues) => void; idPrefix: string;
}) {
  const set = (key: string, v: string | boolean) => onChange({ ...values, [key]: v });
  return (
    <>
      {fields.map((f) => {
        const id = `${idPrefix}-${f.key}`;
        const help = f.help ? <span id={`${id}-h`} className="hint">{f.help}</span> : null;
        const described = f.help ? `${id}-h` : undefined;
        if (f.type === "boolean") {
          return (
            <div key={f.key} className="field">
              <label className="check">
                <input type="checkbox" checked={values[f.key] === true} aria-describedby={described} onChange={(e) => set(f.key, e.target.checked)} /> {f.label}
              </label>
              {help}
            </div>
          );
        }
        const value = String(values[f.key] ?? "");
        return (
          <div key={f.key} className="field">
            <label htmlFor={id}>{f.label}</label>
            {f.type === "choice" ? (
              <Select id={id} value={value} onChange={(v) => set(f.key, v)} aria-describedby={described}
                options={(f.options ?? []).map((o) => ({ value: String(o.value), label: o.label }))} />
            ) : f.type === "list" ? (
              <textarea id={id} rows={3} value={value} aria-describedby={described} onChange={(e) => set(f.key, e.target.value)} />
            ) : (
              <input id={id} type="text" value={value} maxLength={f.max_length} aria-describedby={described} onChange={(e) => set(f.key, e.target.value)} />
            )}
            {help}
          </div>
        );
      })}
    </>
  );
}

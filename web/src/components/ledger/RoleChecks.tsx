"use client";
import s from "@/components/evidence/evidence.module.css";

export function RoleChecks({ legend, roles, value, onChange, disabled }: { legend: string; roles: string[]; value: string[]; onChange: (r: string[]) => void; disabled?: boolean }) {
  return (
    <fieldset className={s.group} disabled={disabled} style={{ gap: 4 }}>
      <legend className={s.legend}>{legend}</legend>
      <div className={s.two} style={{ gap: "4px 16px" }}>
        {roles.map((r) => <label key={r} className="check"><input type="checkbox" checked={value.includes(r)} onChange={(e) => onChange(e.target.checked ? [...value, r] : value.filter((x) => x !== r))} /> {r}</label>)}
      </div>
    </fieldset>
  );
}

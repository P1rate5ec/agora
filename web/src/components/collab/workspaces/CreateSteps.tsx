"use client";
import { useId, useState } from "react";
import { InstallsPicker } from "@/components/WorkspaceInstalls";
import { Select, SwitchRow } from "@/components/kit";
import type { Catalog, Features } from "./api";
import { RULES, money } from "./words";

export interface Draft {
  own: boolean; windows: boolean; region: string; plan: string; template: string; rules: string[]; administrator: string; policy: string;
  attested: boolean; note: string; encrypted: boolean; firewall: boolean; reason: string;
}
interface Step { d: Draft; set: (patch: Partial<Draft>) => void }

export function KindStep({ d, set, catalog, features, groupName }: Step & { catalog: Catalog; features: Features; groupName: string }) {
  const id = useId();
  const win = catalog.windows;
  return (
    <div className="stack">
      <p>For <strong>{groupName}</strong>. Everyone in the group can use it.</p>
      <fieldset className="ws-choice">
        <legend className="small muted">Which server</legend>
        <label><input type="radio" name={`${id}-kind`} checked={!d.own && features.renting} disabled={!features.renting} onChange={() => set({ own: false, firewall: true })} />
          <span><strong>Rent a server</strong><br /><span className="small muted">{!features.renting ? "Not open yet: payments are switched off on this Agora server." : `Agora orders it from a hosting provider. The group wallet pays every month.${catalog.automatic ? "" : " A person sets it up, which can take a few days."}`}</span></span></label>
        <label><input type="radio" name={`${id}-kind`} checked={d.own} disabled={!features.own_server} onChange={() => set({ own: true, windows: false, firewall: false })} />
          <span><strong>Use a machine the group already owns</strong><br /><span className="small muted">{features.own_server ? "You run an install script on it. Free. Needs Debian or Ubuntu." : "Not available on this Agora server yet."}</span></span></label>
      </fieldset>
      {!d.own && features.renting && win?.available && (
        <fieldset className="ws-choice">
          <legend className="small muted">System</legend>
          <label><input type="radio" name={`${id}-os`} checked={!d.windows} onChange={() => set({ windows: false })} />
            <span><strong>Linux</strong><br /><span className="small muted">Comes with ready-made apps, tool bundles and a private network. Right for most groups.</span></span></label>
          <label><input type="radio" name={`${id}-os`} checked={d.windows} onChange={() => set({ windows: true, firewall: true })} />
            <span><strong>Windows</strong><br /><span className="small muted">{win.note}</span></span></label>
        </fieldset>
      )}
    </div>
  );
}

export function ServerStep({ d, set, catalog }: Step & { catalog: Catalog }) {
  const id = useId();
  return (
    <div className="stack">
      <fieldset className="ws-choice">
        <legend className="small muted">Size</legend>
        {catalog.plans.map((p) => {
          const price = d.windows ? p.windows_price_minor ?? 0 : p.monthly_price_minor;
          return (
            <label key={p.id}><input type="radio" name={`${id}-plan`} checked={d.plan === p.id}
              onChange={() => set({ plan: p.id, region: !p.regions?.length || p.regions.includes(d.region) ? d.region : p.regions[0]! })} />
              <span><strong>{money(price, p.currency)} a month</strong><br />
                <span className="small muted">{p.vcpus} processor{p.vcpus === 1 ? "" : "s"}, {Math.round(p.ram_mb / 1024)} GB memory, {p.disk_gb} GB disk</span></span></label>
          );
        })}
      </fieldset>
      {d.windows && <p className="small muted">These prices are the hosting provider&rsquo;s price plus {catalog.windows?.markup_percent ?? 20}%.</p>}
      <div className="field">
        <label htmlFor={`${id}-region`}>Where the server stands</label>
        <Select id={`${id}-region`} value={d.region} onChange={(region) => set({ region })}
          options={catalog.regions.map((r) => { const p = catalog.plans.find((x) => x.id === d.plan); const ok = !p?.regions?.length || p.regions.includes(r.id);
            return { value: r.id, label: `${r.city}, ${r.country}`, disabled: !ok }; })} />
        <span className="hint">Closer is faster. If your data must stay in a country, choose that one.</span>
      </div>
    </div>
  );
}

export function MachineStep({ d, set }: Step) {
  const id = useId();
  return (
    <div className="stack">
      <div className="field">
        <label htmlFor={`${id}-who`}>Who looks after the machine</label>
        <input id={`${id}-who`} value={d.administrator} maxLength={200} onChange={(ev) => set({ administrator: ev.target.value })} aria-describedby={`${id}-who-h`} />
        <span id={`${id}-who-h`} className="hint">A person, a team or an IT office. Everyone in the group can read this.</span>
      </div>
      <div className="field">
        <label htmlFor={`${id}-pol`}>Rules of your institution that apply (optional)</label>
        <input id={`${id}-pol`} value={d.policy} maxLength={300} onChange={(ev) => set({ policy: ev.target.value })} placeholder="Name or number of the policy" />
      </div>
      <SwitchRow label="Keep the workspace's files on an encrypted disk area" hint="Uses 20 GB. After each restart an admin has to unlock it. Switch this off if the machine's disks are encrypted already."
        checked={d.encrypted} onChange={(ev) => set({ encrypted: ev.target.checked })} />
      <SwitchRow label="My institution approved this machine for restricted data" checked={d.attested} onChange={(ev) => set({ attested: ev.target.checked })}
        hint="This is your group's own statement. Agora does not check it and does not certify machines." />
      {d.attested && (
        <div className="field"><label htmlFor={`${id}-note`}>Who approved it, and for what</label>
          <textarea id={`${id}-note`} value={d.note} maxLength={500} onChange={(ev) => set({ note: ev.target.value })} /></div>
      )}
    </div>
  );
}

export function ToolsStep({ d, set, catalog }: Step & { catalog: Catalog }) {
  const id = useId();
  const [more, setMore] = useState(false);
  return (
    <div className="stack">
      <div className="field">
        <label htmlFor={`${id}-t`}>Apps on the server</label>
        <Select id={`${id}-t`} value={d.template} onChange={(template) => set({ template })} options={catalog.templates.map((t) => ({ value: t.id, label: t.label }))} />
      </div>
      {!d.own && <RulePicker value={d.rules} onChange={(rules) => set({ rules })} />}
      <div className="stack">
        <strong>Research tools (optional)</strong>
        <p className="small muted">Free, open-source tools by field. Paid tools and tools where you bring your own subscription are a separate choice at the end of the list.</p>
        {!more && <div><button type="button" className="btn btn-sm" onClick={() => setMore(true)}>Choose tools</button></div>}
        {more && <InstallsPicker name="installs" id={`${id}-inst`} />}
      </div>
    </div>
  );
}

export function RulePicker({ value, onChange }: { value: string[]; onChange: (r: string[]) => void }) {
  return (
    <fieldset className="stack" style={{ border: 0, padding: 0, margin: 0 }}>
      <legend className="small muted ws-legend">What the server does with new files. It happens on your server; Agora scans nothing.</legend>
      {Object.entries(RULES).map(([k, r]) => (
        <label key={k} className="check"><input type="checkbox" checked={value.includes(k)} onChange={(ev) => onChange(ev.target.checked ? [...value, k] : value.filter((x) => x !== k))} />
          <span>{r.label}<br /><span className="small muted">{r.hint}</span></span></label>
      ))}
    </fieldset>
  );
}

export function FirewallStep({ d, set, note }: Step & { note?: string }) {
  const id = useId();
  return (
    <div className="stack">
      <SwitchRow label="Agent firewall" checked={d.firewall} onChange={(ev) => set({ firewall: ev.target.checked })}
        hint={note ?? "Limits what AI agents running on the server may reach."} />
      {!d.own && !d.firewall && (
        <div className="field"><label htmlFor={`${id}-r`}>Why switch it off?</label>
          <input id={`${id}-r`} value={d.reason} maxLength={300} onChange={(ev) => set({ reason: ev.target.value })} aria-describedby={`${id}-rh`} />
          <span id={`${id}-rh`} className="hint">The group can read this in the workspace&rsquo;s history.</span></div>
      )}
    </div>
  );
}

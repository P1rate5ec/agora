"use client";
import { useId, useState } from "react";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { workspaces, type Device, type NewDevice } from "./api";
import { CopyBox, Panel, Problem, nameOf, useAction, type TabProps } from "./Parts";
import { isUp } from "./words";

const STATE: Record<Device["state"], string> = {
  pending: "Waiting: run the command on the device", active: "On the private network", expired: "The key ran out before it was used: remove it and add the device again",
  revoking: "Being removed: Agora keeps trying until the network confirms it",
};

export function DevicesTab({ ws, role, members }: TabProps) {
  const id = useId();
  const s = useApi(() => workspaces.devices(ws.id), [ws.id]);
  const [label, setLabel] = useState("");
  const [made, setMade] = useState<NewDevice | null>(null);
  const { busy, error, run, setError } = useAction();
  async function add(ev: React.FormEvent) {
    ev.preventDefault();
    if (!label.trim()) return setError("Give the device a name.");
    await run("add", async () => { setMade(await workspaces.addDevice(ws.id, label.trim())); setLabel(""); s.reload(); });
  }
  const list = (rows: Device[], name: string, whose: (d: Device) => string) => (
    <ul className="ws-list" aria-label={name}>{rows.map((d) => (
      <li key={d.id}><span><strong>{d.label}</strong>{whose(d)}<br /><span className="small muted">{STATE[d.state]}</span></span>
        {d.state !== "revoking" && <ConfirmButton label="Remove" yesLabel="Remove the device" question={`Remove ${d.label} from the private network?`}
          onConfirm={async () => { if (await run("rm", () => workspaces.removeDevice(ws.id, d.id), "Device is being removed")) { if (made?.device_id === d.id) setMade(null); s.reload(); } }} />}</li>
    ))}</ul>
  );
  return (
    <>
      <Panel title="My devices" intro="The workspace only opens on devices that are on the group's private network. It connects your device to this group's server and nothing else.">
        <Async state={s} skeleton="row">{(d) => (
          <>
            {!d.network_checked && <p className="alert alert-warning" role="status">The private network does not answer right now, so the states below may be out of date.</p>}
            {d.devices.length ? list(d.devices, "My devices", () => "") : <p className="muted">You have not added a device yet.</p>}
            {!isUp(ws.state) ? <p className="small muted">You can add a device once the server is running.</p>
              : d.devices.length >= d.limit && d.devices.every((x) => x.state !== "expired") ? <p className="small muted">You have {d.limit} devices, which is the most one person can have. Remove one to add another.</p> : (
                <form className="row" aria-label="Add a device" onSubmit={add}>
                  <div className="field"><label htmlFor={`${id}-l`}>Name of the device</label><input id={`${id}-l`} value={label} maxLength={40} placeholder="Work laptop" onChange={(ev) => setLabel(ev.target.value)} /></div>
                  <button className="btn btn-primary" disabled={!!busy}>Add this device</button>
                </form>
              )}
          </>
        )}</Async>
        <Problem text={error} />
        {made && (
          <div className="card stack" role="region" aria-label="Connect the device">
            <h3>Now connect it</h3>
            <ol className="stack">
              <li>Install the free Tailscale app on the device (tailscale.com/download).</li>
              <li><CopyBox label="Run this in a terminal on the device. Shown once, works once, for 15 minutes"
                text={`tailscale up --login-server=${made.login_server} --auth-key=${made.auth_key} --hostname=${made.node_name}`} /></li>
              <li><button type="button" className="btn" onClick={() => { setMade(null); s.reload(); }}>Done, check the connection</button></li>
            </ol>
          </div>
        )}
      </Panel>
      {role === "admin" && !!s.data?.others?.length && (
        <Panel title="Other people's devices" intro="Remove one when it is lost or stolen.">{list(s.data.others, "Other people's devices", (d) => `, ${nameOf(members, d.user_id)}`)}</Panel>
      )}
    </>
  );
}

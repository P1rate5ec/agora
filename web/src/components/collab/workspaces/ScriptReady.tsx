"use client";
import type { Enrolment } from "./api";
import { CopyBox } from "./Parts";

export function ScriptReady({ made, onOpen }: { made: Enrolment; onOpen?: () => void }) {
  return (
    <section className="card stack" aria-label="Run the install script">
      <h2>Run this script on your machine</h2>
      <ol className="stack">
        <li>Save the script now: it is shown once and works once, within one hour.</li>
        <li>Read it. It installs programs and starts services. It does not change your firewall, your disks or files that are already there.</li>
        <li>Run it on the machine (Debian or Ubuntu) with <code>sudo bash agora-install.sh</code>.</li>
      </ol>
      <CopyBox label="Install script" text={made.install_script} fileName="agora-install.sh" rows={12} />
      <p className="small muted">Agora knows nothing about the machine but its public key and what it reports: free disk space, how long it has been on and which apps run.</p>
      {onOpen && <div><button type="button" className="btn btn-primary" onClick={onOpen}>I saved it, open the workspace</button></div>}
    </section>
  );
}

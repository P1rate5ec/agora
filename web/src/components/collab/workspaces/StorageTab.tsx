"use client";
import { useId, useRef, useState } from "react";
import { ApiError } from "@/lib/api/http";
import { useApi } from "@/lib/useApi";
import { Async, EmptyState } from "@/components/ui";
import { ConfirmButton } from "@/components/Confirm";
import { workspaces, type StoredFile } from "./api";
import { Panel, Problem, useAction, type TabProps } from "./Parts";
import { bytes } from "./words";

const TEST_STORE = "This Agora server uses a pretend storage: files cannot really be moved.";

/** Sends the file straight to the storage server; the bytes do not pass through Agora's app. */
function put(url: string, file: File, onPart: (percent: number) => void): Promise<void> {
  if (!/^https?:/.test(url)) return Promise.reject(new Error(TEST_STORE));
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("PUT", url);
    x.upload.onprogress = (ev) => { if (ev.lengthComputable) onPart(Math.round((ev.loaded / ev.total) * 100)); };
    x.onload = () => (x.status < 300 ? resolve() : reject(new Error("The storage refused the file. Try again.")));
    x.onerror = () => reject(new Error("The upload was interrupted. Check your connection and try again."));
    x.send(file);
  });
}

export function StorageTab({ ws, role }: TabProps) {
  const id = useId();
  const picker = useRef<HTMLInputElement>(null);
  const s = useApi(() => Promise.all([workspaces.storage(ws.id), workspaces.files(ws.id)]), [ws.id]);
  const [more, setMore] = useState<{ rows: StoredFile[]; next: string | null } | null>(null);
  const [replace, setReplace] = useState<File | null>(null);
  const [percent, setPercent] = useState<number | null>(null);
  const { busy, error, run, setError } = useAction();
  const again = () => { setMore(null); s.reload(); };

  async function upload(file: File, overwrite: boolean) {
    setReplace(null);
    const free = s.data?.[0].free_bytes;
    if (free !== undefined && file.size > free) return setError(`This file is ${bytes(file.size)}, but only ${bytes(free)} are free.`);
    let taken = false;
    const ok = await run("upload", async () => {
      let url: string;
      try {
        ({ url } = await workspaces.uploadUrl(ws.id, file.name, file.size, overwrite));
      } catch (e) {
        if (e instanceof ApiError && e.status === 409 && !overwrite) { taken = true; return; }
        throw e;
      }
      setPercent(0);
      await put(url, file, setPercent);
    });
    setPercent(null);
    if (picker.current) picker.current.value = "";
    if (taken) setReplace(file);
    else if (ok) again();
  }
  async function open(key: string) {
    await run("open", async () => {
      const { url } = await workspaces.downloadUrl(ws.id, key);
      if (!/^https?:/.test(url)) throw new Error(TEST_STORE);
      window.location.assign(url);
    });
  }

  return (
    <Panel title="Shared files" intro="For passing files around in the group. Everyone in the group can add, open and replace them. Unlike the server's own disk, this space is run by Agora, which could technically read it: do not put confidential data here unless you encrypted it first.">
      <Async state={s} skeleton="row">{([info, first]) => {
        const rows = [...first.objects, ...(more?.rows ?? [])];
        const next = more ? more.next : first.next_cursor;
        return (
          <>
            <div className="field">
              <label htmlFor={`${id}-m`}>{bytes(info.used_bytes)} of {bytes(info.quota_bytes)} used</label>
              <progress id={`${id}-m`} max={info.quota_bytes || 1} value={info.used_bytes} style={{ width: "100%" }} />
            </div>
            <div className="field">
              <label htmlFor={`${id}-f`}>Add a file</label>
              <input ref={picker} id={`${id}-f`} type="file" disabled={!!busy} onChange={(ev) => { const f = ev.target.files?.[0]; if (f) void upload(f, false); }} />
            </div>
            {percent !== null && <p role="status">Sending: {percent}%</p>}
            {replace && (
              <div className="alert alert-warning stack" role="alertdialog" aria-label="Replace the file?">
                <span>There is already a file called &ldquo;{replace.name}&rdquo;. Replacing it cannot be undone.</span>
                <span className="row"><button className="btn btn-sm btn-danger" onClick={() => upload(replace, true)}>Replace it</button><button className="btn btn-sm" onClick={() => setReplace(null)}>Keep the old one</button></span>
              </div>
            )}
            <Problem text={error} />
            {rows.length === 0 ? <EmptyState k="place" title="No shared files yet" text="Add the first one above." /> : (
              <ul className="ws-list" aria-label="Files">{rows.map((f) => (
                <li key={f.key}><span>{f.key}<br /><span className="small muted">{bytes(f.size)}</span></span>
                  <span className="row"><button className="btn btn-sm" disabled={!!busy} aria-label={`Download ${f.key}`} onClick={() => open(f.key)}>Download</button>
                    {role === "admin" && <ConfirmButton label="Delete" yesLabel="Delete for everyone" question={`Delete ${f.key}?`} onConfirm={async () => { if (await run("del", () => workspaces.deleteFile(ws.id, f.key), "File deleted")) again(); }} />}</span></li>
              ))}</ul>
            )}
            {next && <div><button className="btn btn-sm" disabled={!!busy} onClick={() => run("more", async () => {
              const r = await workspaces.files(ws.id, next);
              setMore({ rows: [...(more?.rows ?? []), ...r.objects], next: r.next_cursor });
            })}>Show more</button></div>}
            <p className="small muted">A download link works for a few minutes, for anyone who has it. Shared files are deleted when the workspace ends.</p>
          </>
        );
      }}</Async>
    </Panel>
  );
}

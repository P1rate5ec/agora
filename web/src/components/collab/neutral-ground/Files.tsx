"use client";
// Your group's files: pick from the device, choose whether the other group sees the names, add. The fingerprint is made
// in the browser first, so the room only takes the file that was listed.
import { useRef, useState } from "react";
import { sha256Hex } from "@/lib/browserCrypto";
import { Select } from "@/components/kit";
import { ConfirmButton } from "@/components/Confirm";
import { ng, type Room, type RoomFile, type Run } from "./client";
import { LIST, Part, Problem, useAction } from "./parts";
import { fileSize, isLive, other, roomName, sideName } from "./words";

export function Files({ room, runs, reload }: { room: Room; runs: Run[]; reload: () => void }) {
  const files = room.my_manifest ?? [];
  const them = other(room);
  const n = them ? room.staged_counts[them.group_id] ?? 0 : 0;
  const running = runs.some(isLive);
  const waiting = runs.some((r) => r.status === "proposed");
  const { busy, error, setError, act } = useAction(reload);
  return (
    <Part title="Files" id="ng-files">
      <div>
        <h3>From your group</h3>
        {files.length === 0 ? <p className="muted">Nothing yet.</p> : (
          <ul className="stack" style={LIST}>
            {files.map((f) => (
              <li key={f.item_id} className="spread">
                <span style={{ overflowWrap: "anywhere" }}>
                  <strong>{f.name}</strong>{" "}
                  <span className="small muted">{f.in_room ? fileSize(f.size) : "listed, not in the room yet: add the same file again"}
                    {room.my_group_ids.length > 1 ? ` · ${sideName(room, f.group_id)}` : ""}{f.name_shared ? " · name shown to the other group" : ""}</span>
                </span>
                {room.status === "open" && !room.managed && <ConfirmButton label={`Remove ${f.name}`} yesLabel="Remove" disabled={running || busy !== null}
                  question={waiting ? "Remove this file? Proposed programs then need a new approval." : "Remove this file from the room?"}
                  onConfirm={async () => { await act("remove", () => ng.removeFile(room.session_id, f.item_id)); }} />}
              </li>
            ))}
          </ul>
        )}
      </div>
      {room.status === "open" && !room.managed && <AddFiles room={room} files={files} disabled={running} waiting={waiting} reload={reload} onError={setError} />}
      {running && <p className="small muted">Files cannot change while a program runs.</p>}
      <Problem text={error} />
      <div>
        <h3>From {them?.name ?? "the other group"}</h3>
        <p className="muted">{n === 0 ? "Nothing yet." : `${n} ${n === 1 ? "file" : "files"} ${room.status === "open" ? "in the room" : "brought, deleted with the room"}.`} You never see what is in them.
          {(room.other_names?.length ?? 0) > 0 && <> Names it chose to show: <strong>{room.other_names!.join(", ")}</strong>.</>}</p>
      </div>
    </Part>
  );
}

function AddFiles({ room, files, disabled, waiting, reload, onError }: {
  room: Room; files: RoomFile[]; disabled: boolean; waiting: boolean; reload: () => void; onError: (t: string | null) => void;
}) {
  const [picked, setPicked] = useState<File[]>([]);
  const [share, setShare] = useState(true);
  const [group, setGroup] = useState(room.my_group_ids[0] ?? "");
  const [step, setStep] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const cap = room.limits.max_file_bytes;
  const names = picked.map((f) => roomName(f.name));
  const tooBig = picked.find((f) => f.size > cap);
  const empty = picked.find((f) => f.size === 0);
  const twice = names.find((n, i) => names.indexOf(n) !== i);
  const replaces = names.filter((n) => files.some((f) => f.name === n && f.group_id === group));
  const stop = tooBig ? `${tooBig.name} is too big: one file may be ${fileSize(cap)}.` : empty ? `${empty.name} is empty.`
    : twice ? `Two of these files would both be called ${twice}. Rename one.` : null;

  async function add() {
    onError(null);
    try {
      const items = [];
      for (const [i, f] of picked.entries()) {
        setStep(`Checking ${f.name}`);
        items.push({ name: names[i]!, sha256: await sha256Hex(f), name_shared: share });
      }
      await ng.list(room.session_id, group, items);
      for (const [i, f] of picked.entries()) {
        setStep(`Adding ${f.name}`);
        await ng.bring(room.session_id, group, names[i]!, f, (p) => setStep(`Adding ${f.name}: ${Math.round(p * 100)}%`));
      }
      setPicked([]);
      if (input.current) input.current.value = "";
    } catch (e) {
      onError(e instanceof Error ? e.message : "The files could not be added. Try again.");
    } finally {
      setStep(null);
      reload();
    }
  }
  return (
    <div className="stack">
      {room.my_group_ids.length > 1 && (
        <div className="field"><label htmlFor="ng-file-group">For which group?</label>
          <Select id="ng-file-group" value={group} onChange={setGroup} options={room.my_group_ids.map((g) => ({ value: g, label: sideName(room, g) }))} /></div>
      )}
      <div className="field"><label htmlFor="ng-file">Add files</label>
        <input ref={input} id="ng-file" type="file" multiple disabled={disabled || step !== null} aria-describedby="ng-file-h"
          onChange={(e) => { onError(null); setPicked([...(e.target.files ?? [])]); }} />
        <p className="hint" id="ng-file-h">Up to {fileSize(cap)} each. Remove names and other personal details first.</p>
      </div>
      {picked.length > 0 && (
        <>
          <label className="check"><input type="checkbox" checked={share} onChange={(e) => setShare(e.target.checked)} />
            <span>Show the file names to the other group <span className="muted">(it needs them to write or read a program)</span></span></label>
          {names.some((n, i) => n !== picked[i]!.name) && <p className="small muted">In the room: {names.join(", ")}</p>}
          {replaces.length > 0 && <p className="small">Replaces the file already in the room: {replaces.join(", ")}</p>}
          {waiting && <p className="small">A proposed program then needs a new approval, because it would see different files.</p>}
          {stop && <p role="alert" className="alert alert-error">{stop}</p>}
          <div><button type="button" className="btn btn-primary" disabled={disabled || step !== null || !!stop} onClick={() => void add()}>
            {step ? "Adding…" : `Add ${picked.length === 1 ? "this file" : `${picked.length} files`} to the room`}</button></div>
        </>
      )}
      <p className="small muted" role="status">{step ?? ""}</p>
    </div>
  );
}

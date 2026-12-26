"use client";
// Results leave the room only when an admin of each group signed. Until then a member sees a rough size and, if both
// groups agreed on it before, the name; never the content.
import { useState } from "react";
import { download, sha256Hex } from "@/lib/browserCrypto";
import { ConfirmButton } from "@/components/Confirm";
import { StatusTag } from "@/components/ui";
import { ng, resultFile, type Result, type Room, type Run } from "./client";
import { LIST, NoSay, Part, Problem, useAction } from "./parts";
import { RESULT_WORD, fileSize, sideName } from "./words";
import { ReportContent } from "@/components/ReportContent";

export function Results({ room, runs, reload }: { room: Room; runs: Run[]; reload: () => void }) {
  const { busy, error, act } = useAction(reload);
  const list = [...room.exports].reverse().sort((a, b) => Number(b.status === "pending") - Number(a.status === "pending"));
  const from = (e: Result) => runs.find((r) => r.run_id === e.run_id)?.summary;
  return (
    <Part title="Results" id="ng-results">
      <p className="small muted">A result leaves the room only when an admin of each group signs. Then both groups can download it, until the room is wiped.</p>
      <Problem text={error} />
      {list.length === 0 && <p className="muted">No results yet.</p>}
      <ul className="stack" style={LIST}>
        {list.map((e) => {
          const signed = !!room.decides_for && e.signed_by_groups.includes(room.decides_for);
          const waiting = room.groups.filter((g) => !e.signed_by_groups.includes(g.group_id)).map((g) => (g.mine ? "your group" : sideName(room, g.group_id)));
          const open = e.status === "pending" && room.status === "open";
          return (
            <li key={e.export_id} className={`card stack${open && room.decides_for && !signed ? " unread" : ""}`}>
              <div className="spread">
                <h3 style={{ margin: 0, overflowWrap: "anywhere" }}>{e.artifact_name}</h3>
                <StatusTag status={e.status} label={RESULT_WORD[e.status]} />
              </div>
              <p className="small muted">{e.run_id ? <>From the program “{from(e) || e.summary}”</> : <>{e.summary || "No description"}. This file is not stored in the room.</>}
                {e.size !== null ? ` · ${fileSize(e.size)}` : e.size_band ? ` · all results of this program together: ${e.size_band}` : ""}</p>
              {open && <p className="small">Still to sign: {waiting.join(" and ")}.</p>}
              <div><ReportContent surface="neutralground:export" id={e.export_id} what="this file" /></div>
              {open && room.decides_for && (
                <div className="row">
                  {!signed && <ConfirmButton label="Sign" yesLabel="Sign" danger={false} className="btn-primary" disabled={busy !== null}
                    question={e.run_id ? "When both groups have signed, both can download it. You cannot see it before. Sign?" : "Sign this file for your group?"}
                    onConfirm={async () => { await act("sign", () => ng.sign(e.export_id)); }} />}
                  <ConfirmButton label={signed ? "Take back and decline" : "Decline"} yesLabel="Decline" className="btn" disabled={busy !== null}
                    question="Decline? This result then never leaves the room." onConfirm={async () => { await act("decline", () => ng.decline(e.export_id)); }} />
                </div>
              )}
              {e.downloadable && room.status === "open" && (
                <div><button type="button" className="btn btn-primary btn-sm" disabled={busy !== null}
                  onClick={() => void act("download", async () => download(await resultFile(e.export_id), e.artifact_name.split("/").pop() || "result"))}>
                  Download {e.artifact_name.split("/").pop()}</button></div>
              )}
              {e.status === "released" && !e.run_id && <p className="small">Both groups signed. Agora never had this file, so send it to each other yourselves.</p>}
              {e.sha256 && <details><summary>Fingerprint</summary><p className="small" style={{ overflowWrap: "anywhere" }}><code>{e.sha256}</code></p></details>}
            </li>
          );
        })}
      </ul>
      {room.status === "open" && room.exports.some((e) => e.status === "pending") && <NoSay room={room} what="sign results" />}
      {room.status === "open" && !room.managed && <OtherFile room={room} reload={reload} />}
    </Part>
  );
}

/** Both groups sign a file that no program in the room made, for example a joint report: only its fingerprint is sent. */
function OtherFile({ room, reload }: { room: Room; reload: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [about, setAbout] = useState("");
  const [n, setN] = useState(0);
  const { busy, error, setError, act } = useAction(reload);
  return (
    <details>
      <summary>Have both groups sign another file</summary>
      <form className="stack" style={{ marginTop: 12 }} noValidate onSubmit={(e) => {
        e.preventDefault();
        if (!file) return setError("Choose a file.");
        void act("ask", async () => {
          await ng.askExport(room.session_id, file.name, await sha256Hex(file), about.trim());
          setFile(null); setAbout(""); setN(n + 1);
        });
      }}>
        <p className="small muted">For example a joint report. The file stays on your device: only its name and a fingerprint are sent, and the other group sees both.</p>
        <div className="field"><label htmlFor="ng-other-file">File</label><input key={n} id="ng-other-file" type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
        <div className="field"><label htmlFor="ng-other-about">What is it?</label><input id="ng-other-about" maxLength={500} value={about} onChange={(e) => setAbout(e.target.value)} /></div>
        <Problem text={error} />
        <div><button type="submit" className="btn" disabled={busy !== null}>{busy ? "Sending…" : "Ask for both signatures"}</button></div>
      </form>
    </details>
  );
}

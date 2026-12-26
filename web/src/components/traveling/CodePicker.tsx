"use client";
// Choosing code files. They are packed in the browser; the person never has to make an archive or a fingerprint.
import { useRef } from "react";
import { bytesOf, pack, packProblem, pathsOf } from "@/lib/tarball";
import { sha256Hex } from "@/lib/browserCrypto";
import { sizeText } from "@/components/trustchecks/parts";

export interface Picked { path: string; file: File }

/** The packed code and its fingerprint. Throws a message for the person when it cannot be packed or is too big. */
export async function packCode(files: Picked[], maxFiles: number, maxBytes: number): Promise<{ archive: Blob; sha: string }> {
  const problem = packProblem(files, maxFiles);
  if (problem) throw new Error(problem);
  const total = files.reduce((n, f) => n + f.file.size, 0);
  if (total > 60 * 1024 * 1024) throw new Error("That is more than 60 MB of code. Leave out data and build files.");
  const archive = await pack(await Promise.all(files.map(async (f) => ({ path: f.path, data: await bytesOf(f.file) }))));
  if (archive.size > maxBytes) throw new Error(`The code is ${sizeText(archive.size)} packed. At most ${sizeText(maxBytes)} fits here.`);
  return { archive, sha: await sha256Hex(archive) };
}

export function CodePicker({ files, onChange, disabled }: { files: Picked[]; onChange: (f: Picked[]) => void; disabled?: boolean }) {
  const folder = useRef<HTMLInputElement | null>(null);
  const take = (list: FileList | null) => onChange(pathsOf([...(list ?? [])]));
  return (
    <div className="stack">
      <div className="field"><label htmlFor="ta-files">Your code files</label>
        <input id="ta-files" type="file" multiple disabled={disabled} onChange={(e) => take(e.target.files)} /></div>
      <div>
        <button type="button" className="btn btn-sm" disabled={disabled} onClick={() => folder.current?.click()}>Choose a whole folder instead</button>
        <input ref={(el) => { folder.current = el; el?.setAttribute("webkitdirectory", ""); }} type="file" multiple hidden aria-hidden tabIndex={-1} onChange={(e) => take(e.target.files)} />
      </div>
      {files.length > 0 && (
        <details open={files.length < 8}><summary className="small">{files.length} {files.length === 1 ? "file" : "files"} chosen</summary>
          <ul className="small" style={{ margin: "8px 0 0", paddingLeft: 20 }}>{files.map((f) => <li key={f.path} style={{ overflowWrap: "anywhere" }}>{f.path} ({sizeText(f.file.size)})</li>)}</ul>
        </details>
      )}
      <p className="small muted">Hidden files are left out. The data&apos;s group reads every line, so do not put passwords or data in it.</p>
    </div>
  );
}

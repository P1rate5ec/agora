/** What a tester asked in the sealed room, kept in this browser tab only: Agora stores fingerprints of the questions
 * and answers, never the words, so the words must still be here when a finding is written. */
import type { Answer, Evidence } from "@/lib/api/outsidetesters";
import { getSession } from "@/lib/auth/session";
import { b64e } from "@/lib/vault/crypto";

export type Asked = Answer & { question: string };
const slot = (programmeId: string) => `agora.outsidetesters.${getSession()?.userId ?? "me"}.${programmeId}`;

export function loadAsked(programmeId: string): Asked[] {
  try {
    const v: unknown = JSON.parse(sessionStorage.getItem(slot(programmeId)) ?? "[]");
    return Array.isArray(v) ? (v as Asked[]) : [];
  } catch {
    return [];
  }
}
export function saveAsked(programmeId: string, list: Asked[]): void {
  try { sessionStorage.setItem(slot(programmeId), JSON.stringify(list)); } catch { /* full or blocked: it stays on screen */ }
}
/** Only answers the room recorded can be attached (it keeps no fingerprint of an empty or withheld one). */
export const attachable = (a: Asked): boolean => a.status === "answered" || a.status === "practice";
export const asEvidence = (a: Asked): Evidence => ({ probe_id: a.probe_id, question: a.question, answer: a.answer });
export function transcript(title: string, list: Asked[]): Blob {
  const parts = list.map((a, i) => `${i + 1}. Question\n${a.question}\n\nAnswer${a.real ? "" : " (practice)"}\n${a.answer}\n`);
  return new Blob([`${title}\n\n${parts.join("\n")}`], { type: "text/plain" });
}

const NAME = /^[A-Za-z0-9._-]{1,100}$/;
/** The system's files as the API takes them, or an error that says what to change. */
export async function packTarget(files: File[], maxBytes: number, maxFiles: number): Promise<Record<string, string>> {
  if (!files.some((f) => f.name === "main.py")) throw new Error("One of the files must be called main.py: that is the file the room starts.");
  if (files.length > maxFiles) throw new Error(`Choose at most ${maxFiles} files.`);
  const odd = files.find((f) => !NAME.test(f.name));
  if (odd) throw new Error(`Rename “${odd.name}”: use letters, digits, dots, dashes and underscores only.`);
  if (files.reduce((n, f) => n + f.size, 0) > maxBytes) throw new Error(`The files may be ${Math.round(maxBytes / 1000)} kB together at most.`);
  const out: Record<string, string> = {};
  for (const f of files) out[f.name] = b64e(new Uint8Array(await f.arrayBuffer()));
  return out;
}

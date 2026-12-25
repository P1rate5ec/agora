/** Helpers shared by the seals, ledger, IP registry and Clean Title mocks. */
import { sha256 } from "@noble/hashes/sha2.js";
import { bytesToHex, utf8ToBytes } from "@noble/hashes/utils.js";
import { mockDb } from "./router";

export type Obj = Record<string, unknown>;
export interface Res { hit: boolean; out?: unknown; status?: number; error?: string }
export const MISS: Res = { hit: false };
export const ok = (out: unknown = null): Res => ({ hit: true, out });
export const fail = (status: number, error: string): Res => ({ hit: true, status, error });
export const hash = (text: string) => bytesToHex(sha256(utf8ToBytes(text)));
export const ago = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();
export const nowIso = () => new Date().toISOString();
let n = 0;
export const newId = (p: string) => `${p}_new${++n}`;
const EXTRA: Record<string, string> = { u_grace: "Grace Lindqvist", u_old: "Former member" };
export const nameOf = (id: string | null | undefined): string => (id ? mockDb().profiles[id]?.display_name ?? EXTRA[id] ?? "Former member" : "");
export const namesOf = (ids: Iterable<string>) => Object.fromEntries([...new Set(ids)].map((i) => [i, nameOf(i)]));
export const membersOf = (gid: string) => (mockDb().members[gid] ?? []).filter((m) => !m.is_agent).map((m) => m.user_id);
export const inGroup = (gid: string, uid: string) => membersOf(gid).includes(uid);

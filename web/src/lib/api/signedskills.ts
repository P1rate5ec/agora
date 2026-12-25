/** Signed Skills (services/agora/modules/signedskills/router.py). */
import type { Statement } from "@/lib/signedskills/canonical";
import { ApiError, http } from "./http";

const e = encodeURIComponent;
const v = (id: string) => `/signedskills/versions/${e(id)}`;

export interface Expect { contains?: string[]; not_contains?: string[]; regex?: string; max_chars?: number }
export interface SkillTest { name: string; input: string; expect: Expect }
export interface SkillTool { name?: string; description?: string; [k: string]: unknown }
export interface SkillDraft { name: string; description: string; changes: string; instructions: string; tools: SkillTool[]; tests: SkillTest[] }
export interface SkillContent extends SkillDraft { version: number; skill_id: string }
export interface Finding { severity: "high" | "medium"; why: string; where: string }
export interface TestRun { cases: { name: string; passed: boolean; failures: string[]; output?: string }[]; passed: number; total: number; complete: boolean }
export interface Signer {
  signer_id: string; kind: "author" | "endorse" | "agora"; name: string; public_key: string; key_id: string; signed_at: string;
  signature?: string; statement?: Record<string, unknown> | null; valid?: boolean;
}
export type VersionStatus = "draft" | "published" | "revoked";
export interface SkillSummary {
  version_id: string; skill_id: string; name: string; version: number; description: string; changes: string; status: VersionStatus; sha256: string;
  author: { id: string; name: string }; mine: boolean; created_at: string; published_at: string | null;
  scan: { clean: boolean; findings: Finding[]; requested_scopes: string[] };
  tests: { passed: number | null; total: number; complete: boolean; runs: number };
  signers: Signer[]; endorsements: number; installs: number; withdrawn: { why: string; reason: string; at: string } | null;
}
export interface Verification { ok: boolean; status: InstallStatus | "draft"; why: string }
export interface SkillVersion extends SkillSummary {
  content: SkillContent | null; test_results: TestRun | null; recheck_results: TestRun | null; sign_statement: Statement;
  blockers: { code: string; text: string }[]; endorsed_by_me: boolean; latest_version_id: string | null;
  versions: { version_id: string; version: number; status: VersionStatus; published_at: string | null; changes: string }[];
  verification: Verification;
}
export interface MemberKey { key_id: string; public_key: string; created_at: string; retired_at: string | null; retired_reason: "" | "replaced" | "stopped" | "compromised" }
export interface MyKey { user_id: string; public_key: string | null; key_id: string | null; history: MemberKey[]; expert: { papers: number; badges: string[]; verified: boolean } }
export interface AgoraKey { public_key: string | null; key_id: string | null; ready: boolean; trusted: { key_id: string; public_key: string; current: boolean }[] }
export interface Place { kind: "group" | "agent"; id: string; name: string }
export type InstallStatus = "ok" | "withdrawn" | "paused" | "broken";
export interface Install {
  install_id: string; skill_id: string; version_id: string; name: string; version: number; status: InstallStatus; why: string;
  update: { version_id: string; version: number; changes: string } | null; target: Place; can_manage: boolean; installed_at: string;
}
export interface SignedRevocations { list: { key_id: string; count: number; issued_at: string; entries: { version_id: string; sha256: string }[] }; signature: string; public_key: string }

export const signedSkills = {
  browse: (q?: string, offset = 0) => http.get<SkillSummary[]>("/signedskills/skills", { q: q || undefined, offset: offset || undefined }),
  mine: () => http.get<SkillSummary[]>("/signedskills/skills/mine"),
  get: (id: string) => http.get<SkillVersion>(v(id)),
  create: (d: SkillDraft, skillId?: string) => http.post<SkillVersion>("/signedskills/skills", skillId ? { ...d, skill_id: skillId } : d),
  edit: (id: string, d: SkillDraft) => http.put<SkillVersion>(v(id), d),
  remove: (id: string) => http.del<void>(v(id)),
  test: (id: string, consent = false) => http.post<SkillVersion>(`${v(id)}/test`, { consent }),
  sign: (id: string, signature: string) => http.post<SkillVersion>(`${v(id)}/sign`, { signature }),
  publish: (id: string) => http.post<SkillVersion>(`${v(id)}/publish`),
  endorse: (id: string, signature: string) => http.post<SkillVersion>(`${v(id)}/endorse`, { signature }),
  unendorse: (id: string) => http.del<void>(`${v(id)}/endorse`),
  withdraw: (id: string, reason: string) => http.post<SkillSummary>(`${v(id)}/revoke`, { reason }),
  places: () => http.get<Place[]>("/signedskills/targets"),
  install: (id: string, p: Place) => http.post<{ install_id: string }>(`${v(id)}/install`, { target_kind: p.kind, target_id: p.id }),
  installs: () => http.get<Install[]>("/signedskills/installs"),
  update: (installId: string) => http.post<unknown>(`/signedskills/installs/${e(installId)}/update`),
  uninstall: (installId: string) => http.del<void>(`/signedskills/installs/${e(installId)}`),
  myKey: () => http.get<MyKey>("/signedskills/keys/me"),
  registerKey: (public_key: string, proof: string) => http.put<MemberKey & { replaced: boolean }>("/signedskills/keys/me", { public_key, proof }),
  retireKey: (compromised: boolean, keyId?: string) => http.post<{ withdrawn: number }>("/signedskills/keys/me/retire", keyId ? { compromised, key_id: keyId } : { compromised }),
  agoraKey: () => http.get<AgoraKey>("/signedskills/agora-key"),
  revocations: () => http.get<SignedRevocations>("/signedskills/revocations/signed"),
};

/** The `code` of a refusal such as {"code": "ai_consent_needed", "message": "..."}. */
export function refusalCode(err: unknown): string | null {
  const d = err instanceof ApiError ? (err.detail as { code?: unknown } | undefined) : undefined;
  return typeof d?.code === "string" ? d.code : null;
}
/** The sentence to show for a failure: the server's own when it sent one. */
export function problem(err: unknown): string {
  const d = err instanceof ApiError ? (err.detail as { message?: unknown } | undefined) : undefined;
  if (typeof d?.message === "string") return d.message;
  const m = err instanceof Error && err.message ? err.message : "Something went wrong. Try again.";
  return m[0]!.toUpperCase() + m.slice(1);
}

/** Checking a skill in this browser, without taking the server's word for the result. */
import type { AgoraKey, SignedRevocations, SkillVersion } from "@/lib/api/signedskills";
import { contentHash, keyId, revocationsMessage, statementMessage, verify, type Role, type Statement } from "./canonical";

export interface Check { id: "text" | "author" | "agora" | "withdrawn" | "endorse"; ok: boolean; text: string }

/** What a signature of `role` by `signerId` must cover, taken from the text on screen. */
export function statementOf(v: SkillVersion, role: Role, signerId: string): Statement {
  return { role, skill_id: v.skill_id, name: v.content?.name ?? v.name, version: v.version, author_id: v.author.id, signer_id: signerId, sha256: v.sha256 };
}

/** The hash on record belongs to exactly the text shown. Never sign when this is false. */
export function textMatches(v: SkillVersion): boolean {
  try {
    return !!v.content && contentHash(v.content) === v.sha256 && v.content.version === v.version && v.content.skill_id === v.skill_id && v.content.name === v.name;
  } catch {
    return false;
  }
}

export function checkSkill(v: SkillVersion, agora: AgoraKey, gone: SignedRevocations | null): Check[] {
  const out: Check[] = [];
  const text = textMatches(v);
  out.push({ id: "text", ok: text, text: text ? "The text you see is the text that was signed." : "The text does not match what was signed." });

  const author = v.signers.find((s) => s.kind === "author" && s.signer_id === v.author.id);
  const authorOk = !!author?.signature && verify(author.public_key, author.signature, statementMessage(statementOf(v, "author", v.author.id)));
  out.push({ id: "author", ok: authorOk, text: authorOk ? `${v.author.name} signed this version.` : "The author's signature is missing or does not fit." });

  const a = v.signers.find((s) => s.kind === "agora");
  const trusted = new Set(agora.trusted.map((k) => k.public_key));
  const st = a?.statement ?? {};
  const covers = Object.entries({ ...statementOf(v, "agora", "agora"), author_key: author?.public_key, author_signature: author?.signature, key_id: a ? keyId(a.public_key) : "" })
    .every(([k, x]) => st[k] === x);
  const passed = Number(st.tests_total) > 0 && st.tests_passed === st.tests_total;
  const agoraOk = !!a?.signature && trusted.has(a.public_key) && covers && passed && verify(a.public_key, a.signature, statementMessage(st));
  out.push({ id: "agora", ok: agoraOk, text: agoraOk
    ? `Agora signed that it passed ${st.tests_total === 1 ? "its test" : `all ${String(st.tests_total)} tests`}.`
    : "Agora's signature is missing or does not fit." });

  const listOk = !!gone && gone.list.count === gone.list.entries.length && trusted.has(gone.public_key) && verify(gone.public_key, gone.signature, revocationsMessage(gone.list));
  const listed = !!gone?.list.entries.some((x) => x.version_id === v.version_id || x.sha256 === v.sha256);
  out.push({ id: "withdrawn", ok: listOk && !listed, text: !listOk ? "The list of withdrawn skills could not be checked."
    : listed ? "This version was withdrawn." : "It is not on Agora's signed list of withdrawn skills." });

  for (const s of v.signers.filter((x) => x.kind === "endorse")) {
    const ok = !!s.signature && verify(s.public_key, s.signature, statementMessage(statementOf(v, "endorse", s.signer_id)));
    out.push({ id: "endorse", ok, text: ok ? `${s.name} endorsed this version.` : `The endorsement by ${s.name} does not fit.` });
  }
  return out;
}

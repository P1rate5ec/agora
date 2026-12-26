"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { problem, signedSkills, type MyKey, type SkillSummary } from "@/lib/api/signedskills";
import { loadKey, type WrappedKey } from "@/lib/signedskills/keys";
import { startReauth, isReauthRequired } from "@/lib/vault/keyChange";
import { useApi } from "@/lib/useApi";
import { StatusTag } from "@/components/ui";

export const skillHref = (id: string) => `/signed-skills/${encodeURIComponent(id)}`;
export const KEY_HREF = "/signed-skills?tab=key";

/** Run an action with one busy flag, one error sentence and the "sign in again" case. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [reauth, setReauth] = useState(false);
  const run = useCallback(async (fn: () => Promise<void>) => {
    setBusy(true); setErr(null); setReauth(false);
    try { await fn(); } catch (e) {
      if (isReauthRequired(e)) setReauth(true); else setErr(problem(e));
    } finally { setBusy(false); }
  }, []);
  return { busy, err, reauth, run, setErr };
}

export function Problem({ err, reauth }: { err: string | null; reauth?: boolean }) {
  if (reauth) return (
    <div role="alert" className="alert alert-error stack">
      <span>For your safety, changing your signing key needs a sign-in from the last 5 minutes. Sign in again, then come back here.</span>
      <div><button type="button" className="btn btn-sm" onClick={() => void startReauth()}>Sign in again</button></div>
    </div>
  );
  return err ? <p role="alert" className="alert alert-error">{err}</p> : null;
}

export interface KeyState { me: MyKey; local: WrappedKey | null; /** This browser holds the key the account uses. */ ready: boolean }
/** My key on the account and the encrypted copy in this browser. */
export function useMyKey() {
  return useApi<KeyState>(async () => {
    const me = await signedSkills.myKey();
    const local = await loadKey(me.user_id).catch(() => null);
    return { me, local, ready: !!local && local.public_key === me.public_key };
  }, []);
}

export function SkillStatus({ s }: { s: Pick<SkillSummary, "status"> }) {
  if (s.status === "draft") return <StatusTag status="draft" label="Draft, only you see it" />;
  if (s.status === "revoked") return <StatusTag status="revoked" label="Withdrawn" />;
  return <StatusTag status="signed" label="Signed and tested" />;
}

/** "By Lin · version 2 · 1 test passed · 1 endorsement". */
export function SkillFacts({ s, link = false }: { s: SkillSummary; link?: boolean }) {
  const n = s.tests.passed ?? 0, e = s.endorsements;
  return (
    <p className="small muted" style={{ margin: 0 }}>
      {s.mine ? "By you" : <>By {link ? <Link href={`/profile/${encodeURIComponent(s.author.id)}`}>{s.author.name}</Link> : s.author.name}</>}
      {" · "}version {s.version}
      {s.status === "published" && <>{" · "}{n} {n === 1 ? "test" : "tests"} passed</>}
      {e > 0 && <>{" · "}{e} {e === 1 ? "endorsement" : "endorsements"}</>}
    </p>
  );
}

/** A value that settles after typing stops. */
export function useSettled<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

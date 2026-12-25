"use client";
import { useId, useRef, type FormEvent } from "react";
import Link from "next/link";
import { signedSkills, type SkillVersion } from "@/lib/api/signedskills";
import { statementOf, textMatches } from "@/lib/signedskills/check";
import { signStatement } from "@/lib/signedskills/keys";
import { BottomSheet } from "@/components/kit";
import { KEY_HREF, Problem, useAction, type KeyState } from "./shared";

/** Ask for the passphrase and sign exactly the version on screen, as its author or as an endorser. */
export function SignSheet({ v, k, role, open, onClose, onSigned }: {
  v: SkillVersion; k: KeyState | undefined; role: "author" | "endorse"; open: boolean; onClose: () => void; onSigned: (v: SkillVersion) => void;
}) {
  const id = useId();
  const pass = useRef<HTMLInputElement>(null);
  const { busy, err, run } = useAction();
  const author = role === "author";
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const passphrase = pass.current?.value ?? "";
    void run(async () => {
      if (!textMatches(v)) throw new Error("The text on this page is not the text on record. Reload the page; do not sign it like this.");
      const sig = await signStatement(k!.local!, passphrase, statementOf(v, role, k!.me.user_id));
      const next = await (author ? signedSkills.sign : signedSkills.endorse)(v.version_id, sig);
      if (pass.current) pass.current.value = "";
      onSigned(next);
    });
  }
  return (
    <BottomSheet open={open} onClose={onClose} title={author ? "Sign and publish" : "Endorse this version"} initialFocus={k?.ready ? pass : undefined}
      description={author ? `Every member will be able to read ${v.name}, version ${v.version}, with your name on it.` : `Your name will stand next to ${v.name}, version ${v.version}. Endorse it only if you have read it and would use it.`}>
      {!k ? <p className="muted">Looking for your signing key…</p> : k.ready ? (
        <form className="stack" onSubmit={submit}>
          <div className="field">
            <label htmlFor={id}>Passphrase of your signing key</label>
            <input id={id} ref={pass} type="password" required autoComplete="current-password" />
          </div>
          <Problem err={err} />
          <div className="row">
            <button className="btn btn-primary" disabled={busy}>{busy ? "Signing…" : author ? "Sign and publish" : "Sign endorsement"}</button>
            <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
          </div>
        </form>
      ) : (
        <div className="stack">
          <p>{k.me.public_key ? "Your signing key is not in this browser. Restore it from your backup first." : "You need a signing key first. It takes a minute."}</p>
          <div><Link className="btn btn-primary" href={KEY_HREF}>{k.me.public_key ? "Restore my key" : "Create my key"}</Link></div>
        </div>
      )}
    </BottomSheet>
  );
}

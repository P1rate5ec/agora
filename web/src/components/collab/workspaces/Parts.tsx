"use client";
import { useCallback, useState, type ReactNode } from "react";
import type { GroupMember } from "@/lib/api/groups";
import { download } from "@/lib/browserCrypto";
import { toast } from "@/components/kit";
import type { Role, Workspace } from "./api";

/** What every tab of the workspace page gets. `reload` refetches the workspace after a change. */
export interface TabProps { ws: Workspace; me: string; role: Role; groupName: string; members: GroupMember[]; reload: () => void }

export function people(members: GroupMember[]): GroupMember[] {
  return members.filter((m) => !m.is_agent);
}
export function nameOf(members: GroupMember[], id: string | null | undefined): string {
  if (!id) return "Agora";
  return members.find((m) => m.user_id === id)?.display_name ?? "Someone who left";
}

export const failure = (e: unknown) => (e instanceof Error && e.message ? e.message : "That did not work. Try again.");

/** Runs one action at a time, shows its error in place and says when it worked. */
export function useAction() {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async (name: string, fn: () => Promise<unknown>, done?: string): Promise<boolean> => {
    setBusy(name);
    setError(null);
    try {
      await fn();
      if (done) toast({ message: done, tone: "success" });
      return true;
    } catch (e) {
      setError(failure(e));
      return false;
    } finally {
      setBusy("");
    }
  }, []);
  return { busy, error, run, setError };
}

export function Problem({ text }: { text: string | null }) {
  return text ? <p role="alert" className="alert alert-error">{text}</p> : null;
}

export function Panel({ title, intro, children, action }: { title: string; intro?: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <section className="card stack" aria-label={title}>
      <div className="spread"><h2>{title}</h2>{action}</div>
      {intro && <p className="small muted">{intro}</p>}
      {children}
    </section>
  );
}

/** A piece of text to copy or save, e.g. a command, a script or a file for the server. */
export function CopyBox({ label, text, fileName, rows }: { label: string; text: string; fileName?: string; rows?: number }) {
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      toast({ message: "Copied", tone: "success" });
    } catch {
      toast({ message: "Could not copy: select the text and copy it yourself", tone: "error" });
    }
  }
  return (
    <div className="stack ws-copy">
      <span className="small muted" id={`cb-${label}`}>{label}</span>
      <pre tabIndex={0} role="region" aria-label={label} style={rows ? { maxHeight: `${rows * 1.5}em` } : undefined}><code>{text}</code></pre>
      <div className="row">
        <button type="button" className="btn btn-sm" onClick={copy} aria-label={`Copy: ${label}`}>Copy</button>
        {fileName && <button type="button" className="btn btn-sm" aria-label={`Save as a file: ${label}`} onClick={() => download(new Blob([text], { type: "text/plain" }), fileName)}>Save as a file</button>}
      </div>
    </div>
  );
}

export function Facts({ items }: { items: [string, ReactNode][] }) {
  return <dl className="ws-facts">{items.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

"use client";
// Guided set-up. The steps stay mounted (hidden) so nothing a person filled in is lost when they go back.
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { account, groups } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Async } from "@/components/ui";
import { workspaces, type Catalog, type Enrolment, type Features, type Installs, type MineRow } from "./api";
import { FirewallStep, KindStep, MachineStep, ServerStep, ToolsStep, type Draft } from "./CreateSteps";
import { KeyMaker, type KeyChoice } from "./KeyMaker";
import { Facts, Problem, people, useAction } from "./Parts";
import { ScriptReady } from "./ScriptReady";
import { SplitFields, draftOf, splitOf } from "./SplitFields";
import { money } from "./words";

type StepId = "kind" | "server" | "machine" | "tools" | "key" | "review";
const TITLES: Record<StepId, string> = { kind: "Where it runs", server: "Size and place", machine: "The machine", tools: "Apps and tools", key: "Your key", review: "Check and finish" };

export function CreateFlow({ group, features, onDone }: { group: MineRow; features: Features; onDone: (workspaceId: string) => void }) {
  const state = useApi(() => Promise.all([workspaces.catalog(), groups.members(group.group_id), account.me()]), [group.group_id]);
  return (
    <Async state={state} skeleton="field" skeletonCount={4}>
      {([catalog, members, me]) => <Flow group={group} features={features} catalog={catalog} members={people(members)} me={me.user_id} onDone={onDone} />}
    </Async>
  );
}

type Members = Awaited<ReturnType<typeof groups.members>>;

function Flow({ group, features, catalog, members, me, onDone }: { group: MineRow; features: Features; catalog: Catalog; members: Members; me: string; onDone: (id: string) => void }) {
  const form = useRef<HTMLFormElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const [at, setAt] = useState(0);
  const first = useRef(true);
  useEffect(() => { if (first.current) first.current = false; else heading.current?.focus(); }, [at]);
  const [seenTools, setSeenTools] = useState(false);
  const [d, setD] = useState<Draft>({ own: !features.renting && features.own_server, windows: false, region: catalog.regions[0]?.id ?? "", plan: catalog.plans[0]?.id ?? "", template: "mix", rules: [],
    administrator: "", policy: "", attested: false, note: "", encrypted: true, firewall: features.renting || !features.own_server, reason: "" });
  const [key, setKey] = useState<KeyChoice>({ publicKey: "", ready: false, why: "Make a key or paste your public key" });
  const [split, setSplit] = useState(draftOf(undefined, me));
  const [agreed, setAgreed] = useState(false);
  const [script, setScript] = useState<Enrolment | null>(null);
  const { busy, error, run, setError } = useAction();

  const steps: StepId[] = ["kind", d.own ? "machine" : "server", ...(d.windows && !d.own ? [] : ["tools" as const]), "key", "review"];
  const step = steps[Math.min(at, steps.length - 1)]!;
  const plan = catalog.plans.find((p) => p.id === d.plan);
  const price = plan ? (d.windows ? plan.windows_price_minor ?? 0 : plan.monthly_price_minor) : 0;
  const set = (patch: Partial<Draft>) => { setError(null); setD((x) => ({ ...x, ...patch })); };
  const firewallReasonMissing = !d.own && !d.windows && !d.firewall && !d.reason.trim();

  const blocker: Record<StepId, string> = {
    kind: d.own || features.renting ? "" : "Setting up a workspace is not open yet", server: plan && d.region ? "" : "Choose a size and a place", machine: d.administrator.trim() ? "" : "Say who looks after the machine",
    tools: firewallReasonMissing ? "Say why the agent firewall is switched off" : "", key: key.ready ? "" : key.why,
    review: !d.own && typeof splitOf(split) === "string" ? String(splitOf(split)) : agreed ? "" : "Tick the box first",
  };
  function go(n: number) {
    if (n > at && blocker[step]) return setError(`${blocker[step]}.`);
    setError(null);
    if (steps[n] === "tools") setSeenTools(true);
    setAt(n);
  }
  /** The tool-bundle picker keeps its choice in one hidden input. */
  function installs(): Installs {
    const raw = form.current ? new FormData(form.current).get("installs") : null;
    const v = typeof raw === "string" && raw ? (JSON.parse(raw) as Installs) : {};
    return v.bundles?.length ? v : {};
  }
  async function finish() {
    if (blocker.review) return setError(`${blocker.review}.`);
    const admin_keys = [{ user_id: me, public_key: key.publicKey }];
    await run("finish", async () => {
      if (d.own) {
        setScript(await workspaces.enrol(group.group_id, { ...installs(), template: d.template, admin_keys, encrypted_volume: d.encrypted, agent_firewall: d.firewall,
          declaration: { administrator: d.administrator.trim(), policy_reference: d.policy.trim(), attested_environment: d.attested, attestation_note: d.attested ? d.note.trim() : "" } }));
        return;
      }
      const ws = await workspaces.order(group.group_id, { ...(d.windows ? {} : installs()), provider: catalog.provider, region: d.region, plan: d.plan, template: d.windows ? "files" : d.template,
        os: d.windows ? "windows" : "linux", admin_keys, upload_rules: d.windows ? [] : d.rules, billing_split: splitOf(split) as Exclude<ReturnType<typeof splitOf>, string>,
        agent_firewall: d.windows || d.firewall, agent_firewall_reason: d.firewall ? "" : d.reason.trim(), expected_price_minor: price });
      onDone(ws.id);
    }, d.own ? undefined : "Workspace ordered");
  }

  if (script) return <ScriptReady made={script} onOpen={() => onDone(script.workspace!.id)} />;
  const show = (s: StepId) => ({ hidden: step !== s });
  return (
    <form ref={form} className="card stack" aria-label={`New workspace for ${group.group_name}`} onSubmit={(ev) => { ev.preventDefault(); if (step === "review") void finish(); else go(at + 1); }}>
      <ol className="ws-steps" aria-label="Steps">{steps.map((s, i) => <li key={s} aria-current={s === step ? "step" : undefined}>{i + 1}. {TITLES[s]}</li>)}</ol>
      <h2 ref={heading} tabIndex={-1}>{TITLES[step]}</h2>
      <div {...show("kind")}><KindStep d={d} set={set} catalog={catalog} features={features} groupName={group.group_name} /></div>
      {!d.own && <div {...show("server")}><ServerStep d={d} set={set} catalog={catalog} /></div>}
      {d.own && <div {...show("machine")}><MachineStep d={d} set={set} /></div>}
      {seenTools && !(d.windows && !d.own) && (
        <div className="stack" {...show("tools")}><ToolsStep d={d} set={set} catalog={catalog} /><FirewallStep d={d} set={set} note={catalog.agent_firewall?.note} /></div>
      )}
      <div {...show("key")}><KeyMaker onChange={setKey} /></div>
      <div className="stack" {...show("review")}>
        <Facts items={[["Group", group.group_name], ["Server", d.own ? "The group's own machine" : d.windows ? "Rented Windows server" : "Rented Linux server"],
          ...(d.own ? [["Looked after by", d.administrator] as [string, string]] : [["Place", placeOf(catalog, d.region)], ["Size", sizeOf(plan)]] as [string, string][]),
          ...(d.windows && !d.own ? [] : [["Apps", catalog.templates.find((t) => t.id === d.template)?.label ?? d.template] as [string, string]]),
          ["Price", d.own ? "Free" : `${money(price, plan?.currency ?? "USD")} a month`]]} />
        {!d.own && <SplitFields value={split} onChange={setSplit} members={members} />}
        {!d.own && (
          <p className="notice" role="note">
            The first month is taken from the group wallet as soon as it holds enough, then every 30 days. Who pays what is a suggestion shown to the group; Agora never takes money from a member for it.
            Payments are test payments for now. {catalog.provider === "fake" && "This Agora server uses a pretend hosting provider: no real server is started. "}You can add money to the group wallet on the next page.
          </p>
        )}
        <p className="small muted">{catalog.privacy}</p>
        <label className="check"><input type="checkbox" checked={agreed} onChange={(ev) => setAgreed(ev.target.checked)} />
          <span>{d.own ? "I may connect this machine, and I will read the install script before I run it." : `I order this server for the group at ${money(price, plan?.currency ?? "USD")} a month until an admin ends it.`}</span></label>
      </div>
      <Problem text={error} />
      <div className="row">
        {at > 0 && <button type="button" className="btn" onClick={() => go(at - 1)}>Back</button>}
        <button type="submit" className="btn btn-primary" disabled={!!busy}>{busy ? "Working…" : step !== "review" ? "Next" : d.own ? "Make the install script" : "Order the server"}</button>
        <Link className="btn btn-ghost" href="/workspaces">Cancel</Link>
      </div>
    </form>
  );
}

const placeOf = (c: Catalog, id: string) => { const r = c.regions.find((x) => x.id === id); return r ? `${r.city}, ${r.country}` : id; };
const sizeOf = (p: Catalog["plans"][number] | undefined) => (p ? `${p.vcpus} processor${p.vcpus === 1 ? "" : "s"}, ${Math.round(p.ram_mb / 1024)} GB memory, ${p.disk_gb} GB disk` : "");

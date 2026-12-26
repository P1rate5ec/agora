/** In-memory mock of /v1/workspaces (services/agora/modules/workspaces). Seeds one running server that a group of the
 * demo member rents and one other group without a workspace. Tests change `mockWorkspaces()` for other states. */
type Obj = Record<string, unknown>;
type Result = { hit: boolean; out?: unknown; status?: number; error?: string };
type Ws = Obj & { id: string; group_id: string; state: string; provider: string; admin_keys: { user_id: string; fingerprint: string }[]; upload_rules: string[] };

const DAY = 86400_000;
const at = (days: number) => new Date(Date.now() + days * DAY).toISOString();
const GROUPS = [
  { group_id: "g_bayes", group_name: "Bayesian Methods Reading Group", role: "admin" },
  { group_id: "g_plankton", group_name: "Plankton Modelling", role: "member" },
];
const LABELS: Record<string, string> = { notebooks: "Notebooks (JupyterHub)", files: "Files (Nextcloud)", mix: "Files, notebooks and code", code: "Code (Forgejo)" };
const PRIVACY = "Agora has no sign-in and no key to the server. The hosting provider runs the hardware, so treat it like any rented computer.";
const FIREWALL_NOTE = "The agent firewall limits what AI agents running on the server may reach. The program is not packaged yet: the server stores your choice and logs it, and agents run without the firewall until it ships.";
const PRICES: Record<string, number> = { "small-1c-2g": 1200, "medium-2c-4g": 2400 };

interface State {
  ws: Record<string, Ws>; events: Obj[]; devices: Obj[]; files: { key: string; size: number }[]; exports: Obj[]; sponsors: Obj[];
  votes: Obj[]; usage: Record<string, number>; balance: number; features: { own_server: boolean; storage: boolean; sponsors: boolean; renting: boolean };
}
let n = 0;
let s: State;
/** The mock's state, for tests that need another situation. */
export const mockWorkspaces = (): State => s;

function workspace(group: string, over: Obj): Ws {
  return {
    id: `ws_${++n}`, group_id: group, state: "provisioning", provider: "fake", region: "ams", country: "NL", plan: "small-1c-2g", template: "mix", template_label: LABELS.mix, os: "linux", access: "mesh",
    monthly_price_minor: 1200, currency: "USD", url: null, hostname: "demo.ws.example", upload_rules: [], paid_until: at(30), grace_until: null, grace_days: 14, billing_split: { mode: "equal" },
    shamir_policy: null, admin_keys: [], keys_changed_at: null, installs: null, end_requested: false, end: null, privacy: PRIVACY,
    agent_firewall: { on: true, default: true, reason: "", apply_with: "sudo agora-install wall-e on", available: true, note: FIREWALL_NOTE }, ...over,
  } as Ws;
}
function log(ws: Ws, action: string, actor: string | null, details: Obj = {}): void {
  s.events.push({ workspace_id: ws.id, id: `ev_${++n}`, action, from: null, to: null, actor_id: actor, details, at: new Date().toISOString() });
}

export function resetWorkspaces(): void {
  n = 0;
  s = { ws: {}, events: [], devices: [], files: [], exports: [], sponsors: [], votes: [], usage: {}, balance: 0, features: { own_server: true, storage: true, sponsors: true, renting: true } };
  const w = workspace("g_plankton", { state: "low_balance", template: "notebooks", template_label: LABELS.notebooks, url: "https://demo.ws.example", paid_until: at(6), upload_rules: ["malware_scan"],
    admin_keys: [{ user_id: "u_kwame", fingerprint: "SHA256:8f2c41d0" }], installs: { bundles: ["essentials", "biology"], tools: ["samtools"], tiers: ["open"] } });
  s.ws[w.id] = w;
  s.balance = 450;
  s.files = [{ key: "station-14-counts.csv", size: 48_200 }, { key: "protocol-v3.pdf", size: 1_820_000 }];
  for (const [action, actor, days] of [["requested", "u_kwame", -24], ["charged", null, -24], ["provisioned", null, -24], ["low_balance_reminder", null, -1]] as const) {
    s.events.push({ workspace_id: w.id, id: `ev_${++n}`, action, from: null, to: null, actor_id: actor, details: {}, at: at(days) });
  }
}
resetWorkspaces();

const ok = (out: unknown): Result => ({ hit: true, out });
const no = (status: number, error: string): Result => ({ hit: true, status, error });
const live = (group: string) => Object.values(s.ws).filter((w) => w.group_id === group && !["ended", "detached"].includes(w.state)).pop();
const finger = (key: string) => `SHA256:${key.slice(-8)}`;
const members = (w: Ws) => (w.group_id === "g_bayes" ? ["u_ada", "u_lin", "u_sofia"] : ["u_kwame", "u_ada"]);

function catalog(): Obj {
  return {
    provider: "fake", automatic: true, privacy: PRIVACY, features: s.features,
    regions: [{ id: "ams", city: "Amsterdam", country: "NL" }, { id: "fra", city: "Frankfurt", country: "DE" }],
    plans: [{ id: "small-1c-2g", vcpus: 1, ram_mb: 2048, disk_gb: 55, monthly_price_minor: 1200, currency: "USD", regions: ["ams", "fra"], windows_price_minor: 1440 },
      { id: "medium-2c-4g", vcpus: 2, ram_mb: 4096, disk_gb: 80, monthly_price_minor: 2400, currency: "USD", regions: ["ams"], windows_price_minor: 2880 }],
    templates: Object.entries(LABELS).map(([id, label]) => ({ id, label })), upload_rules: ["malware_scan", "strip_metadata", "redact_personal_data"],
    windows: { available: true, markup_percent: 20, note: "The hosting provider's price plus 20%. You sign in with Remote Desktop; ready-made apps, tool bundles and upload rules are for Linux only." },
    agent_firewall: { note: FIREWALL_NOTE },
  };
}

function shares(w: Ws): Record<string, number> {
  const split = w.billing_split as { mode: string; payer_id?: string; shares?: Record<string, number> };
  const all = members(w);
  const weights = split.mode === "one_payer" ? { [split.payer_id!]: 1 } : split.mode === "custom" ? split.shares! : split.mode === "usage" && Object.keys(s.usage).length ? s.usage : Object.fromEntries(all.map((u) => [u, 1]));
  const sum = Object.values(weights).reduce((a, b) => a + b, 0);
  return Object.fromEntries(Object.entries(weights).filter(([, v]) => v > 0).map(([k, v]) => [k, Math.round((Number(w.monthly_price_minor) * v) / sum)]));
}

export function workspacesMock(method: string, path: string, body: unknown, me: string, query: Record<string, unknown>): Result {
  const b = (body ?? {}) as Obj;
  const [bare, search = ""] = path.split("?") as [string, string?];
  const ballot = /^\/governance\/(?:groups\/([^/]+)\/proposals|proposals\/(prop_ws_\d+)\/vote)$/.exec(bare);
  if (ballot?.[1] && method === "GET") return ok(s.votes.filter((v) => v.group_id === ballot[1]));
  if (ballot?.[2]) {
    const v = s.votes.find((x) => x.id === ballot[2]);
    if (v) { v.my_vote = b.choice; if (b.choice === "yes") { v.status = "passed"; const p = v.payload as { workspace_id: string; rules: string[] }; s.ws[p.workspace_id]!.upload_rules = p.rules; } }
    return v ? ok({ choice: b.choice }) : no(404, "proposal not found");
  }
  const pay = /^\/payments\/wallets\/gw_ws_\d+\/checkout$/.test(bare);
  if (pay) return ok({ url: "https://pay.example.invalid/c/1", amount_minor: b.amount_minor });
  if (!bare.startsWith("/workspaces/") || bare.startsWith("/workspaces/admin/") || search.includes("installs")) return { hit: false };
  if (bare === "/workspaces/mine") {
    return ok({ groups: GROUPS.map((g) => ({ ...g, workspace: live(g.group_id) ?? null })), features: s.features });
  }
  if (bare === "/workspaces/catalog") return ok(catalog());
  if (bare === "/workspaces/pool/donate") return ok({ ok: Number(b.amount_minor) <= 5000 });

  const group = /^\/workspaces\/groups\/([^/]+)(\/own-server)?$/.exec(bare);
  if (group) {
    const gid = group[1]!;
    if (method === "GET") return ok({ workspace: live(gid) ?? null });
    if (live(gid)) return no(409, "this group already has a workspace");
    const keys = ((b.admin_keys ?? []) as { user_id?: string; public_key: string }[]).map((k) => ({ user_id: me, fingerprint: finger(k.public_key) }));
    if (group[2]) {
      const w = workspace(gid, { state: "enrolling", provider: "own_server", template: b.template, template_label: LABELS[String(b.template)] ?? b.template, monthly_price_minor: 0, admin_keys: keys, paid_until: null,
        agent_firewall: { on: !!b.agent_firewall, default: false, reason: "", apply_with: "sudo agora-install wall-e off", available: true, note: FIREWALL_NOTE },
        own_server: { declaration: b.declaration, encrypted_volume: !!b.encrypted_volume, fingerprint: "", last_heartbeat_at: null, report: null, agora_verifies_nothing: "Agora does not check the machine or what you say about it." } });
      s.ws[w.id] = w;
      log(w, "enrolment_requested", me);
      return ok({ workspace: w, install_script: "#!/usr/bin/env bash\n# Agora own-server install (demo)\nset -euo pipefail\n", expires_at: at(1 / 24) });
    }
    const price = PRICES[String(b.plan)] ?? 0;
    const w = workspace(gid, { region: b.region, plan: b.plan, os: b.os ?? "linux", access: b.os === "windows" ? "public" : "mesh", template: b.template, template_label: b.os === "windows" ? "Windows server" : LABELS[String(b.template)] ?? b.template,
      monthly_price_minor: b.os === "windows" ? price * 1.2 : price, admin_keys: keys, upload_rules: b.upload_rules ?? [], billing_split: b.billing_split ?? { mode: "equal" }, state: "awaiting_funds", paid_until: null,
      installs: (b.bundles as string[] | undefined)?.length ? { bundles: b.bundles, tools: b.tools, tiers: b.tiers } : null });
    if (b.expected_price_minor !== undefined && b.expected_price_minor !== w.monthly_price_minor) return no(409, "the price changed; look at it again");
    s.ws[w.id] = w;
    log(w, "requested", me);
    return ok(w);
  }

  const m = /^\/workspaces\/([^/]+)(?:\/(.+))?$/.exec(bare);
  const w = m ? s.ws[decodeURIComponent(m[1]!)] : undefined;
  if (!m) return { hit: false };
  if (!w) return no(404, "workspace not found");
  const rest = m[2] ?? "";
  const [a, id, verb] = rest.split("/") as [string, string?, string?];
  switch (`${method} ${a}`) {
    case "GET ": return ok(w);
    case "GET events": return ok({ events: s.events.filter((x) => x.workspace_id === w.id), more: false });
    case "POST retry": w.state = "provisioning"; log(w, "retry", me); return ok(w);
    case "POST resume": {
      const paid = s.balance >= Number(w.monthly_price_minor);
      if (paid) { w.state = "provisioning"; log(w, "resumed", me); }
      return ok({ resumed: paid, state: w.state });
    }
    case "POST end":
      if (id === "cancel") { w.end = null; log(w, "end_cancelled", me); return ok({ end_requested: false }); }
      if (id === "confirm") {
        if (b.confirm !== GROUPS.find((g) => g.group_id === w.group_id)?.group_name) return no(400, "type the group's exact name to confirm the wipe");
        w.state = w.provider === "own_server" ? "detached" : "ending"; log(w, "ending_started", me); return ok({ state: w.state });
      }
      w.end = { requested_by: me, requested_at: new Date().toISOString(), how: "name", proposal_id: null }; log(w, "end_requested", me); return ok({ status: "awaiting_confirmation" });
    case "GET windows-sign-in": return ok({ address: "192.0.2.10", sealed_credentials: null, note: "Change the password after the first sign-in." });
    case "POST own-server":
      if (id === "token") return ok({ install_script: "#!/usr/bin/env bash\n# Agora own-server install (demo, new)\n", expires_at: at(1 / 24) });
      w.state = "detached"; return ok({ state: w.state });
    case "PUT keys":
      w.admin_keys = [...w.admin_keys.filter((k) => k.user_id !== me), { user_id: me, fingerprint: finger(String(b.public_key)) }];
      w.keys_changed_at = new Date().toISOString(); log(w, "key_registered", me); return ok({ fingerprint: finger(String(b.public_key)) });
    case "DELETE keys": w.admin_keys = w.admin_keys.filter((k) => k.user_id !== id); w.keys_changed_at = new Date().toISOString(); log(w, "key_removed", me); return ok({ removed: true });
    case "GET keys": return ok({ path: "/etc/agora/admin-recipients.txt", content: "age1demo\n", apply_with: "sudo agora-rekey < admin-recipients.txt", note: "Agora only has the public keys." });
    case "POST keys": w.keys_changed_at = null; log(w, "keys_applied", me); return ok({ keys_changed_at: null });
    case "PUT shamir": w.shamir_policy = { k: b.k, n: b.n, outdated: false }; log(w, "shamir_policy_set", me); return ok({ policy: w.shamir_policy });
    case "POST export": s.exports.unshift({ id: `ex_${++n}`, user_id: me, status: "requested", created_at: new Date().toISOString() }); log(w, "export_requested", me); return ok({ status: "requested" });
    case "GET exports": return ok({ requests: s.exports });
    case "POST exports": s.exports = s.exports.map((x) => (x.id === id ? { ...x, status: verb === "done" ? "done" : "cancelled" } : x)); return ok({});
    case "PUT upload-rules":
      s.votes.push({ id: `prop_ws_${++n}`, group_id: w.group_id, action: "workspaces.set_upload_rules", title: "Workspace upload rules", status: "open", closes_at: at(3), my_vote: null, payload: { workspace_id: w.id, rules: b.rules } });
      log(w, "upload_rules_proposed", me); return ok({ status: "proposed" });
    case "GET upload-rules": return ok({ path: "/etc/agora/upload-rules.json", content: JSON.stringify({ rules: w.upload_rules }), apply_with: "sudo agora-set-rules < upload-rules.json", note: "" });
    case "PUT agent-firewall": w.agent_firewall = { ...(w.agent_firewall as Obj), on: b.on, reason: b.on ? "" : b.reason, apply_with: `sudo agora-install wall-e ${b.on ? "on" : "off"}` };
      log(w, b.on ? "agent_firewall_on" : "agent_firewall_off", me, b.on ? {} : { reason: b.reason }); return ok(w.agent_firewall);
    case "GET mesh": return ok({ devices: s.devices, others: [], limit: 5, network_checked: true });
    case "POST mesh": {
      const d = { id: `dev_${++n}`, label: b.label, state: "pending" };
      s.devices.push(d); log(w, "device_key_issued", me);
      return ok({ device_id: d.id, auth_key: "demo-key", login_server: "https://mesh.example", node_name: `d-${d.id}`, expires_at: at(0.01) });
    }
    case "DELETE mesh": s.devices = s.devices.filter((d) => d.id !== verb); return ok({ revoked: true });
    case "GET shares": return ok({ wallet_id: `gw_${w.id}`, currency: "USD", monthly_price_minor: w.monthly_price_minor, shares: shares(w), balance_minor: s.balance, split: w.billing_split, next_charge_at: w.paid_until });
    case "PUT billing-split": w.billing_split = b; log(w, "billing_split_changed", me); return ok(b);
    case "GET usage": return ok({ period: 1, usage: s.usage, shares_bp: {} });
    case "PUT usage": s.usage = b.usage as Record<string, number>; log(w, "usage_recorded", me); return ok({});
    case "GET sponsors": return ok({ sponsorships: s.sponsors });
    case "POST sponsors":
      if (id === "settle") return ok({ settled: s.sponsors.map((x) => ({ amount_minor: x.max_monthly_minor, ok: true })) });
      s.sponsors.push({ id: `sp_${++n}`, sponsor_user_id: me, beneficiary_user_id: b.beneficiary_user_id, max_monthly_minor: b.max_monthly_minor, can_stop: true }); log(w, "sponsorship_added", me); return ok({});
    case "DELETE sponsors": s.sponsors = s.sponsors.filter((x) => x.id !== id); return ok({ revoked: true });
    case "GET storage": {
      if (id === "objects") return ok({ objects: s.files, next_cursor: null });
      const used = s.files.reduce((t, f) => t + f.size, 0);
      return ok({ used_bytes: used, quota_bytes: 5 * 1024 ** 3, free_bytes: 5 * 1024 ** 3 - used, objects: s.files.length, backend: "memory" });
    }
    case "POST storage":
      if (id === "upload-url" && b.overwrite === false && s.files.some((f) => f.key === b.key)) return no(409, "a file with this name exists");
      return ok({ url: `memory://${String(b.key)}` });
    case "DELETE storage": { const key = new URLSearchParams(search).get("key") ?? query.key; s.files = s.files.filter((f) => f.key !== key); return ok({ deleted: key }); }
  }
  return { hit: false };
}

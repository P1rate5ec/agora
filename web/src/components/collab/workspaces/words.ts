// Every state in plain words: what is going on, what happens next and who has to do something.
import { formatDay } from "@/lib/format";
import type { MineRow, WsEvent, WsState } from "./api";

type Ws = NonNullable<MineRow["workspace"]>;
export interface StateWords { label: string; now: string; todo?: string }

export function stateWords(ws: Pick<Ws, "state" | "paid_until" | "grace_until" | "provider">, admin: boolean): StateWords {
  const until = ws.grace_until ? formatDay(ws.grace_until) : "the end of the grace period";
  const byHand = ws.provider === "manual";
  const words: Record<WsState, StateWords> = {
    requested: { label: "Ordered", now: "The order is being checked." },
    awaiting_funds: { label: "Waiting for money", now: "The group wallet does not cover the first month yet. The server starts by itself once it does.",
      todo: "Anyone in the group can add money to the group wallet. An order that is not paid for 60 days is dropped." },
    provisioning: { label: "Starting", now: byHand ? "A person at the hosting provider sets this server up. That can take a few days." : "The server is being set up. This usually takes a few minutes; you get a notification." },
    active: { label: "Running", now: ws.provider === "own_server" ? "Your group's own server is connected and reporting in." : `The server is running${ws.paid_until ? ` and paid until ${formatDay(ws.paid_until)}` : ""}.` },
    low_balance: { label: "Running, wallet low", now: `The server is paid until ${ws.paid_until ? formatDay(ws.paid_until) : "the end of the month"}, but the group wallet does not cover the next month.`,
      todo: `Add money to the group wallet before ${ws.paid_until ? formatDay(ws.paid_until) : "then"}.` },
    grace: { label: "Payment overdue", now: `The last month was not paid. The server keeps running until ${until}, then it is saved and switched off. Nothing is deleted.`,
      todo: `Add money to the group wallet before ${until}.` },
    paused: { label: "Switched off", now: "The money ran out, so the server is switched off. Its files are kept.",
      todo: admin ? "Add money to the group wallet, then press Switch on again." : "Add money to the group wallet. The server then starts again." },
    failed: { label: "Did not start", now: "There is no running server. Nothing more is charged, and a month that was paid is used for the next try.",
      todo: admin ? "Try again, or end the workspace." : "A group admin can try again or end the workspace." },
    ending: { label: "Being wiped", now: "The server and all its saved copies are being deleted. Agora keeps trying until the hosting provider says they are gone." },
    ended: { label: "Ended", now: "The server was wiped." },
    enrolling: { label: "Waiting for your server", now: "The install script has not been run to the end yet. It works for one hour.",
      todo: admin ? "Run the script on your machine as an administrator (root)." : "A group admin runs the install script on the machine." },
    unreachable: { label: "Not reporting", now: "Your group's server has not reported in for a while. Nothing on it was changed.",
      todo: "Whoever looks after the machine should check that it is on and online." },
    detached: { label: "Disconnected", now: "The server is no longer connected to Agora. Nothing on it was changed." },
  };
  return words[ws.state];
}

export function statusTone(s: WsState): string {
  if (s === "active") return "tag tag-new";
  return ["grace", "failed", "paused", "unreachable", "low_balance", "ending", "awaiting_funds"].includes(s) ? "tag tag-accent" : "tag";
}

export const isUp = (s: WsState) => ["active", "low_balance", "grace", "unreachable"].includes(s);
export const isOver = (s: WsState) => ["ended", "detached", "ending"].includes(s);

export const RULES: Record<string, { label: string; hint: string }> = {
  malware_scan: { label: "Check new files for malware", hint: "A suspicious file, or one that cannot be checked, is put aside for an admin." },
  strip_metadata: { label: "Remove hidden details", hint: "Location, author names and similar details inside photos and documents." },
  redact_personal_data: { label: "Black out e-mail addresses and phone numbers", hint: "In plain text files only, as well as a program can. This is not anonymisation." },
};

const EVENTS: Record<string, string> = {
  requested: "Workspace ordered", awaiting_funds: "Waiting for money in the group wallet", charged: "Month paid from the group wallet",
  provisioning_started: "Server ordered from the hosting provider", instance_created: "Server created", instance_adopted: "Server found again after an interruption",
  provisioned: "Server is running", provision_failed: "The server could not be started", provision_slow: "The hosting provider is taking long",
  create_unclear: "The hosting provider's answer was unclear; checking before trying again", server_missing: "The hosting provider no longer has the server",
  retry: "Trying again", low_balance_reminder: "Reminder: the wallet is low", balance_restored: "The wallet covers the next month again",
  grace_started: "Payment overdue", renewed: "Next month paid", paused: "Server saved and switched off", resumed: "Server switched on again",
  refunded: "Unused month paid back to the group wallet", order_expired: "Unpaid order dropped",
  end_requested: "Ending the workspace was asked for", end_cancelled: "The request to end was withdrawn", ending_started: "Wipe started", wiped: "Server and saved copies deleted",
  staff_end: "Ended by Agora staff: nobody was left in the group", key_registered: "Admin key registered", key_removed: "Admin key removed", keys_applied: "New recovery bundle made on the server",
  shamir_policy_set: "Recovery rule changed", upload_rules_proposed: "Vote opened on upload rules", upload_rules_changed: "Upload rules changed",
  agent_firewall_on: "Agent firewall switched on", agent_firewall_off: "Agent firewall switched off", billing_split_changed: "Who pays what changed", usage_recorded: "Usage recorded",
  sponsorship_added: "A member offered to pay for another", sponsorship_revoked: "Support for a member stopped", sponsor_settled: "Support paid into the group wallet", pool_grant: "Help from the shared fund",
  export_requested: "A copy of files was asked for", export_done: "A copy of files was made", device_key_issued: "Device added", device_revoked: "Device removed",
  mesh_key_issued: "Server given access to the private network", enrolment_requested: "Own server announced", enrolment_token_reissued: "New install script made",
  machine_enrolled: "Own server signed in", first_heartbeat: "Own server reported in for the first time", heartbeats_missed: "Own server stopped reporting",
  heartbeat_resumed: "Own server reports again", detached: "Own server disconnected",
};
export function eventWords(ev: WsEvent): string {
  const base = EVENTS[ev.action] ?? ev.action.replace(/_/g, " ");
  const why = ev.action === "agent_firewall_off" ? ev.details?.reason : undefined;
  return typeof why === "string" && why ? `${base}: "${why}"` : base;
}

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let v = n, i = -1;
  do { v /= 1024; i++; } while (v >= 1024 && i < units.length - 1);
  return `${v < 10 ? v.toFixed(1) : Math.round(v)} ${units[i]}`;
}

/** "12.50" to 1250; null when it is not an amount. */
export function toMinor(v: string): number | null {
  const m = /^(\d{1,7})(?:[.,](\d{1,2}))?$/.exec(v.trim());
  if (!m) return null;
  return Number(m[1]) * 100 + Number((m[2] ?? "").padEnd(2, "0") || 0);
}

export function money(minor: number, currency: string): string {
  return `${currency} ${(minor / 100).toFixed(2)}`;
}

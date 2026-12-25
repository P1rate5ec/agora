// Matches services/agora/modules/workspaces (router.py, own_routes.py, fair_routes.py, storage_routes.py).
import { http } from "@/lib/api/http";

export type WsState = "requested" | "awaiting_funds" | "provisioning" | "active" | "low_balance" | "grace" | "paused" | "failed"
  | "ending" | "ended" | "enrolling" | "unreachable" | "detached";
export type Role = "admin" | "member";
export interface Features { own_server: boolean; storage: boolean; sponsors: boolean; /** Payments are on, so a server can be rented. */ renting: boolean }
export interface Split { mode: "equal" | "one_payer" | "custom" | "usage"; payer_id?: string; shares?: Record<string, number> }
export interface Firewall { on: boolean; default: boolean; reason: string; apply_with: string; available: boolean; note: string }
export interface Installs { fields?: string[]; bundles?: string[]; tools?: string[]; with_optional?: boolean; tiers?: string[] }
export interface OwnServer {
  declaration: { administrator: string; policy_reference: string; attested_environment: boolean; attestation_note: string };
  encrypted_volume: boolean; fingerprint: string; last_heartbeat_at: string | null;
  report: { disk_free_gb?: number; uptime_seconds?: number; services?: Record<string, boolean> } | null; agora_verifies_nothing: string;
}
export interface Workspace {
  id: string; group_id: string; state: WsState; provider: string; region: string; country: string; plan: string; template: string;
  template_label: string; os: "linux" | "windows"; access: "" | "mesh" | "public"; monthly_price_minor: number; currency: string;
  url: string | null; hostname: string; upload_rules: string[]; paid_until: string | null; grace_until: string | null; grace_days: number;
  billing_split: Split; shamir_policy: { k: number; n: number; outdated?: boolean } | null;
  admin_keys: { user_id: string; fingerprint: string }[]; keys_changed_at: string | null; agent_firewall: Firewall; installs: Installs | null;
  end: { requested_by: string; requested_at: string; how: "vote" | "name"; proposal_id: string | null } | null;
  own_server?: OwnServer; privacy: string;
}
export interface MineRow {
  group_id: string; group_name: string; role: Role;
  workspace: Pick<Workspace, "id" | "state" | "provider" | "os" | "template_label" | "monthly_price_minor" | "currency" | "paid_until" | "grace_until" | "url"> | null;
}
export interface Mine { groups: MineRow[]; features: Features }
export interface Plan { id: string; vcpus: number; ram_mb: number; disk_gb: number; monthly_price_minor: number; currency: string; regions: string[]; windows_price_minor?: number | null }
export interface Catalog {
  provider: string; automatic: boolean; regions: { id: string; city: string; country: string }[]; plans: Plan[];
  templates: { id: string; label: string }[]; upload_rules: string[]; privacy: string; features?: Features;
  windows?: { available: boolean; markup_percent: number; note: string }; agent_firewall?: { note: string };
}
export interface Costs { currency: string; monthly_price_minor: number; shares: Record<string, number>; balance_minor: number; wallet_id?: string | null; split: Split; next_charge_at: string | null }
export interface WsEvent { id: string; action: string; from: string | null; to: string | null; actor_id: string | null; details: Record<string, unknown>; at: string }
export interface Device { id: string; label: string; state: "pending" | "active" | "expired" | "revoking"; user_id?: string }
export interface DeviceList { devices: Device[]; others?: Device[]; limit: number; network_checked: boolean }
export interface NewDevice { device_id: string; auth_key: string; login_server: string; node_name: string; expires_at: string }
export interface Sponsorship { id: string; sponsor_user_id: string; beneficiary_user_id: string; max_monthly_minor: number; can_stop: boolean }
export interface ExportRequest { id: string; user_id: string; status: "requested" | "done" | "cancelled"; created_at: string }
export interface FileToApply { path: string; content: string; apply_with: string; note: string }
export interface StorageInfo { used_bytes: number; quota_bytes: number; free_bytes: number; objects: number; backend: string }
export interface StoredFile { key: string; size: number }
export interface Enrolment { workspace?: Workspace; install_script: string; expires_at: string }
export interface OrderBody extends Installs {
  provider: string; region: string; plan: string; template: string; os: string; admin_keys: { user_id: string; public_key: string }[];
  upload_rules: string[]; billing_split: Split; agent_firewall: boolean; agent_firewall_reason: string; expected_price_minor: number;
}
export interface EnrolBody extends Installs {
  template: string; admin_keys: { user_id: string; public_key: string }[]; encrypted_volume: boolean; agent_firewall: boolean;
  declaration: { administrator: string; policy_reference: string; attested_environment: boolean; attestation_note: string };
}

const e = encodeURIComponent;
const w = (id: string) => `/workspaces/${e(id)}`;
export const workspaces = {
  mine: () => http.get<Mine>("/workspaces/mine"),
  catalog: () => http.get<Catalog>("/workspaces/catalog"),
  order: (groupId: string, body: OrderBody) => http.post<Workspace>(`/workspaces/groups/${e(groupId)}`, body),
  enrol: (groupId: string, body: EnrolBody) => http.post<Enrolment>(`/workspaces/groups/${e(groupId)}/own-server`, body),
  get: (id: string) => http.get<Workspace>(w(id)),
  events: (id: string, before?: string) => http.get<{ events: WsEvent[]; more: boolean }>(`${w(id)}/events`, { limit: 50, before }),
  retry: (id: string) => http.post<Workspace>(`${w(id)}/retry`),
  resume: (id: string) => http.post<{ resumed: boolean; state: WsState }>(`${w(id)}/resume`),
  end: (id: string) => http.post<{ status: "proposed" | "awaiting_confirmation" }>(`${w(id)}/end`),
  endCancel: (id: string) => http.post<unknown>(`${w(id)}/end/cancel`),
  endConfirm: (id: string, confirm: string) => http.post<{ state: WsState }>(`${w(id)}/end/confirm`, { confirm }),
  newScript: (id: string) => http.post<Enrolment>(`${w(id)}/own-server/token`),
  detach: (id: string) => http.post<unknown>(`${w(id)}/own-server/detach`),
  windowsSignIn: (id: string) => http.get<{ address: string | null; sealed_credentials: string | null; note: string }>(`${w(id)}/windows-sign-in`),
  // people and keys
  setKey: (id: string, public_key: string) => http.put<{ fingerprint: string }>(`${w(id)}/keys/me`, { public_key }),
  removeKey: (id: string, userId: string) => http.del<unknown>(`${w(id)}/keys/${e(userId)}`),
  recipients: (id: string) => http.get<FileToApply>(`${w(id)}/keys/recipients`),
  keysApplied: (id: string) => http.post<unknown>(`${w(id)}/keys/applied`),
  setRecovery: (id: string, k: number, n: number) => http.put<unknown>(`${w(id)}/shamir`, { k, n }),
  exports: (id: string) => http.get<{ requests: ExportRequest[] }>(`${w(id)}/exports`),
  askExport: (id: string) => http.post<unknown>(`${w(id)}/export`),
  exportDone: (id: string, rid: string) => http.post<unknown>(`${w(id)}/exports/${e(rid)}/done`),
  exportCancel: (id: string, rid: string) => http.post<unknown>(`${w(id)}/exports/${e(rid)}/cancel`),
  // tools
  setRules: (id: string, rules: string[]) => http.put<{ status: "proposed" | "applied" }>(`${w(id)}/upload-rules`, { rules }),
  rulesFile: (id: string) => http.get<FileToApply>(`${w(id)}/upload-rules/config`),
  setFirewall: (id: string, on: boolean, reason: string) => http.put<Firewall>(`${w(id)}/agent-firewall`, { on, reason }),
  // devices
  devices: (id: string) => http.get<DeviceList>(`${w(id)}/mesh/devices`),
  addDevice: (id: string, label: string) => http.post<NewDevice>(`${w(id)}/mesh/devices`, { label }),
  removeDevice: (id: string, deviceId: string) => http.del<{ revoked: boolean }>(`${w(id)}/mesh/devices/${e(deviceId)}`),
  // costs
  costs: (id: string) => http.get<Costs>(`${w(id)}/shares`),
  myWallet: () => http.get<{ wallet_id: string; balance_minor: number; currency: string }>("/payments/me/wallet"),
  payIn: (walletId: string, amount_minor: number) => http.post<{ url: string }>(`/payments/wallets/${e(walletId)}/checkout`, { amount_minor }),
  setSplit: (id: string, split: Split) => http.put<Split>(`${w(id)}/billing-split`, split),
  usage: (id: string) => http.get<{ period: number | null; usage: Record<string, number>; shares_bp: Record<string, number> }>(`${w(id)}/usage`),
  setUsage: (id: string, usage: Record<string, number>) => http.put<unknown>(`${w(id)}/usage`, { usage }),
  sponsors: (id: string) => http.get<{ sponsorships: Sponsorship[] }>(`${w(id)}/sponsors`),
  sponsor: (id: string, beneficiary_user_id: string, max_monthly_minor: number) => http.post<unknown>(`${w(id)}/sponsors`, { beneficiary_user_id, max_monthly_minor }),
  stopSponsor: (id: string, sid: string) => http.del<unknown>(`${w(id)}/sponsors/${e(sid)}`),
  settle: (id: string) => http.post<{ settled: { amount_minor: number; ok: boolean }[] }>(`${w(id)}/sponsors/settle`),
  donate: (amount_minor: number, request_id: string) => http.post<{ ok: boolean }>("/workspaces/pool/donate", { amount_minor, request_id }),
  // shared storage
  storage: (id: string) => http.get<StorageInfo>(`${w(id)}/storage`),
  files: (id: string, cursor = "") => http.get<{ objects: StoredFile[]; next_cursor: string | null }>(`${w(id)}/storage/objects`, { limit: 100, cursor: cursor || undefined }),
  uploadUrl: (id: string, key: string, size: number, overwrite: boolean) => http.post<{ url: string }>(`${w(id)}/storage/upload-url`, { key, size, overwrite }),
  downloadUrl: (id: string, key: string) => http.post<{ url: string }>(`${w(id)}/storage/download-url`, { key }),
  deleteFile: (id: string, key: string) => http.del<unknown>(`${w(id)}/storage/objects?key=${e(key)}`),
};

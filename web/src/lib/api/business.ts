// Matches services/agora/modules/business/router.py (prefix /v1/business). No call here can list or search members.
import { http } from "./http";

export type Category = "hiring" | "consulting" | "advisory" | "beta_testing" | "research_partnership" | "pilot";
export type OrgKind = "startup" | "business";
export const CATEGORY_LABEL: Record<Category, string> = {
  hiring: "Hiring", consulting: "Consulting", advisory: "Advisory roles", beta_testing: "Beta testing",
  research_partnership: "Research partnerships", pilot: "Pilot projects",
};
export const STAGE_LABEL: Record<string, string> = {
  idea: "Idea", pre_seed: "Pre-seed", seed: "Seed", series_a: "Series A", growth: "Growth", established: "Established",
};

export interface Plan {
  id: string; label: string; price_minor: number | null; annual_price_minor?: number | null; currency: string; kinds: OrgKind[];
  seats: number; open_briefs: number; contacts_per_month: number; verified_badge: boolean; summary: string;
}
export interface PlansInfo {
  plans: Plan[]; categories: Category[]; stages: string[]; never_for_sale: string[]; annual_months_charged: number; members_pay: number;
}
export interface Brief {
  id: string; org_id: string; category: Category; title: string; body: string; fields: string[]; compensation: string;
  remote: boolean; status: "open" | "closed"; created_at: string | null;
  org?: { slug: string; name: string; kind: OrgKind; verified: boolean }; matches_my_fields?: boolean; raised?: boolean; yours?: boolean;
}
export interface OrgBrief extends Brief { pending_hands: number; on_hold: boolean }
export interface DirectoryEntry {
  slug: string; name: string; kind: OrgKind; tagline: string; fields: string[]; stage: string; looking_for: Category[];
  location: string; verified: boolean; open_briefs: number;
}
export type Role = "owner" | "admin" | "member";
export interface Org extends Omit<DirectoryEntry, "open_briefs"> {
  id: string; about: string; website: string; team_size: number; founded_year: number | null; plan_label: string;
  open_briefs: Brief[]; my_role?: Role | null; status?: "active" | "suspended";
}
export interface OrgIn {
  name: string; kind: OrgKind; tagline?: string; about?: string; website?: string; location?: string; fields?: string[];
  stage?: string; team_size?: number; founded_year?: number | null; looking_for?: Category[];
}
export interface BriefIn { category: Category; title: string; body: string; fields?: string[]; compensation?: string; remote?: boolean }
export interface Persona { pen_name: string; badges: string[] }
export interface Hand { id: string; brief_id: string; brief: string; note: string; status: string; conversation_id: string | null; member: Persona }
export interface OptIn { categories: Category[]; paused: boolean; muted?: { slug: string; name: string }[] }
export interface MyHand { id: string; brief_id: string; brief: string; note: string; org: string; slug: string | null; status: string; conversation_id: string | null }
export interface MyIntro {
  id: string; org: string; slug: string | null; verified: boolean; category: Category; message: string; status: string;
  conversation_id: string | null; open: boolean;
}
export interface MyBusiness {
  orgs: { seat_id: string; role: Role; accepted: boolean; slug: string; name: string; kind: OrgKind; plan: string; status: string }[];
  hands: MyHand[];
  intros: MyIntro[];
  optin: OptIn;
}
export interface Seat { seat_id: string; role: Role; accepted: boolean; you: boolean; link: boolean; name: string }
export interface SentIntro {
  id: string; category: Category; message: string; status: "sent" | "accepted"; to: string | null;
  conversation_id: string | null; created_at: string | null;
}
export interface PlanRequest { id: string; plan: string; cycle: "monthly" | "annual"; status: string; created_at: string | null }
export interface Usage {
  plan: string; label: string; intros_used: number; intros_quota: number; open_briefs: number; open_briefs_quota: number;
  seats_quota: number; cycle?: string; renews_at?: string | null; pending_request?: PlanRequest | null;
}

const b = "/business";
const e = encodeURIComponent;
const o = (slug: string) => `${b}/orgs/${e(slug)}`;
export const business = {
  plans: () => http.get<PlansInfo>(`${b}/plans`),
  directory: (q: { kind?: string; field?: string; looking_for?: string; q?: string; limit?: number; offset?: number } = {}) =>
    http.get<DirectoryEntry[]>(`${b}/directory`, q),
  org: (slug: string) => http.get<Org>(o(slug)),
  briefs: (category?: string) => http.get<Brief[]>(`${b}/briefs`, { category }),
  me: () => http.get<MyBusiness>(`${b}/me`),
  setOptIn: (v: { categories: Category[]; paused: boolean }) => http.put<OptIn>(`${b}/me/optin`, v),
  stopAll: () => http.post<OptIn>(`${b}/me/stop-all`),
  mute: (slug: string, muted: boolean) => http.post<OptIn>(`${b}/me/muted`, { slug, muted }),
  raiseHand: (briefId: string, note: string) => http.post<{ id: string }>(`${b}/briefs/${e(briefId)}/hands`, { note }),
  withdrawHand: (id: string) => http.del<void>(`${b}/hands/${e(id)}`),
  answerIntro: (id: string, accept: boolean) =>
    http.post<{ id: string; status: string; conversation_id: string | null }>(`${b}/intros/${e(id)}/answer`, { accept }),
  answerSeat: (id: string, accept: boolean) => http.post<{ seat_id: string; accepted: boolean }>(`${b}/seats/${e(id)}/answer`, { accept }),
  peekInvite: (code: string) => http.post<{ org: string; slug: string; role: Role }>(`${b}/invites/peek`, { code }),
  redeemInvite: (code: string) => http.post<{ org: string; slug: string; role: Role }>(`${b}/invites/redeem`, { code }),
  report: (slug: string, reason: string, details: string) => http.post<{ status: string }>(`${o(slug)}/report`, { reason, details }),
  createOrg: (v: OrgIn) => http.post<Org>(`${b}/orgs`, v),
  updateOrg: (slug: string, v: Partial<Omit<OrgIn, "kind">>) => http.patch<Org>(o(slug), v),
  deleteOrg: (slug: string) => http.del<void>(o(slug)),
  seats: (slug: string) => http.get<Seat[]>(`${o(slug)}/seats`),
  inviteLink: (slug: string, role: "admin" | "member") =>
    http.post<{ seat_id: string; role: Role; code: string; expires_days: number }>(`${o(slug)}/invite-links`, { role }),
  setRole: (slug: string, seatId: string, role: "admin" | "member") => http.patch<{ seat_id: string; role: Role }>(`${o(slug)}/seats/${e(seatId)}`, { role }),
  removeSeat: (slug: string, seatId: string) => http.del<void>(`${o(slug)}/seats/${e(seatId)}`),
  transfer: (slug: string, seat_id: string) => http.post<{ ok: boolean }>(`${o(slug)}/transfer`, { seat_id }),
  orgBriefs: (slug: string) => http.get<OrgBrief[]>(`${o(slug)}/briefs`),
  createBrief: (slug: string, v: BriefIn) => http.post<Brief>(`${o(slug)}/briefs`, v),
  editBrief: (id: string, v: Partial<BriefIn>) => http.patch<Brief>(`${b}/briefs/${e(id)}`, v),
  closeBrief: (id: string) => http.post<Brief>(`${b}/briefs/${e(id)}/close`),
  reopenBrief: (id: string) => http.post<Brief>(`${b}/briefs/${e(id)}/reopen`),
  deleteBrief: (id: string) => http.del<void>(`${b}/briefs/${e(id)}`),
  hands: (slug: string) => http.get<Hand[]>(`${o(slug)}/hands`),
  answerHand: (id: string, accept: boolean) =>
    http.post<{ id: string; status: string; conversation_id: string | null }>(`${b}/hands/${e(id)}/answer`, { accept }),
  sentIntros: (slug: string) => http.get<SentIntro[]>(`${o(slug)}/intros`),
  sendIntro: (slug: string, v: { category: Category; message: string; user_id?: string; hand_id?: string }) =>
    http.post<{ id: string; status: string }>(`${o(slug)}/intros`, v),
  usage: (slug: string) => http.get<Usage>(`${o(slug)}/usage`),
  requestPlan: (slug: string, plan: string, cycle: "monthly" | "annual") =>
    http.post<{ id: string; status: string; note: string }>(`${o(slug)}/plan-requests`, { plan, cycle }),
  cancelPlanRequest: (slug: string) => http.del<void>(`${o(slug)}/plan-requests`),
};

export function priceLabel(p: Pick<Plan, "price_minor" | "currency">, annual?: number | null): string {
  if (p.price_minor === null) return "Custom";
  if (p.price_minor === 0) return "Free";
  const amount = annual ?? p.price_minor;
  return `${(amount / 100).toLocaleString("en-CA", { minimumFractionDigits: amount % 100 ? 2 : 0 })} ${p.currency} a ${annual ? "year" : "month"}`;
}

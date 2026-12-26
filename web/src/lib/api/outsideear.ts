// Matches services/agora/modules/outsideear/router.py.
import { ApiError, http } from "./http";

const e = encodeURIComponent;
export interface EarResources {
  framing: string; crisis: string; topics: string[]; checked: string[]; not_checked: string[];
  readers_at_once: number; readers_max: number; offer_days: number; search_days: number; conversation_days: number; erased_after_days: number;
}
export interface EarRequest {
  id: string; topics: string; situation: string; status: "matching" | "matched" | "no_match" | "closed"; conversation_id: string | null;
  asked_on: string; search_until: string | null; erased_on: string | null; can_ask_again: boolean; shows_pen_name: boolean;
}
export interface EarRequestIn {
  situation: string; topics: string; named_parties: string[]; named_people: string[]; verified_only: boolean; use_pen_name: boolean;
}
export interface EarAdviser { topics: string[]; monthly_capacity: number; active: boolean; used_this_month: number; verified: boolean; basis: string }
export interface EarOffer { offer_id: string; topics: string; situation: string; answer_by: string | null }
export type EarRole = "requester" | "adviser";
export interface EarConversationRow { id: string; role: EarRole; pen_name: string; topics: string; status: "open" | "closed"; ends_on: string; unread: boolean }
export interface EarFace { pid: string; role: EarRole; pen_name: string; badges: string[]; verified?: boolean; basis?: string }
export interface EarMessage { id: string; author: string; role: string; body: string; sent_on: string; /** mine, not yet shown to the other side */ on_its_way?: boolean }
export type ProfileThanks = "none" | "asked" | "done" | "declined";
export interface EarConversation {
  id: string; you: EarFace; counterpart: EarFace; topics: string; situation: string; status: "open" | "closed"; ends_on: string;
  erased_on: string | null; thanks: { id: string; text: string; profile: ProfileThanks } | null; framing: string; crisis: string; messages: EarMessage[];
}
export interface EarReportIn { reason: string; note: string; include_messages: boolean; close: boolean }
export interface PenName { pen_name: string; enabled: boolean; show_badges: string[]; available_badges?: Record<string, string>; career_verified?: boolean }

export interface EarStaffReport { id: string; reported_role: EarRole; reason: string; status: string; resolution: string; has_messages: boolean; reported_on: string }
export interface EarStaffReportOpen extends EarStaffReport { note: string; messages: { role: string; body: string }[] }

/** `null` instead of a 404: "you have not set this up yet" is not an error. */
async function orNull<T>(p: Promise<T>): Promise<T | null> {
  try {
    return await p;
  } catch (x) {
    if (x instanceof ApiError && x.status === 404) return null;
    throw x;
  }
}

export const outsideear = {
  resources: () => http.get<EarResources>("/outsideear/resources"),
  requests: () => http.get<EarRequest[]>("/outsideear/requests"),
  ask: (b: EarRequestIn) => http.post<EarRequest>("/outsideear/requests", b),
  closeRequest: (id: string) => http.post<unknown>(`/outsideear/requests/${e(id)}/close`),
  askAgain: (id: string) => http.post<EarRequest>(`/outsideear/requests/${e(id)}/again`),
  adviser: () => orNull(http.get<EarAdviser>("/outsideear/adviser/me")),
  saveAdviser: (b: { topics: string[]; monthly_capacity: number; active: boolean }) => http.put<EarAdviser>("/outsideear/adviser", b),
  leaveAdvising: () => http.del<unknown>("/outsideear/adviser"),
  offers: () => http.get<EarOffer[]>("/outsideear/offers"),
  respond: (id: string, accept: boolean) => http.post<{ status: string; conversation_id?: string }>(`/outsideear/offers/${e(id)}/respond`, { accept }),
  conversations: () => http.get<EarConversationRow[]>("/outsideear/conversations"),
  conversation: (id: string) => http.get<EarConversation>(`/outsideear/conversations/${e(id)}`),
  send: (id: string, body: string) => http.post<unknown>(`/outsideear/conversations/${e(id)}/messages`, { body }),
  close: (id: string, avoid: boolean) => http.post<unknown>(`/outsideear/conversations/${e(id)}/close`, { avoid }),
  report: (id: string, b: EarReportIn) => http.post<unknown>(`/outsideear/conversations/${e(id)}/report`, b),
  thank: (id: string, b: { text: string; count_on_profile: boolean; reveal_identity_ack: boolean }) => http.post<unknown>(`/outsideear/conversations/${e(id)}/thanks`, b),
  answerProfileThanks: (id: string, accept: boolean) =>
    http.post<{ profile: ProfileThanks }>(`/outsideear/conversations/${e(id)}/thanks/profile`, { accept, reveal_identity_ack: accept }),
  penName: () => orNull(http.get<PenName>("/profile/persona")),
  /** Changes the name only: the badges the member already shows stay as they are. */
  savePenName: (pen_name: string, now: PenName | null) => http.put<unknown>("/profile/persona", { pen_name, enabled: true, show_badges: now?.show_badges ?? [] }),
  staffReports: (status: "open" | "resolved") => http.get<EarStaffReport[]>("/outsideear/admin/reports", { status }),
  staffOpen: (id: string, reason: string) => http.post<EarStaffReportOpen>(`/outsideear/admin/reports/${e(id)}/open`, { reason }),
  staffResolve: (id: string, action: "dismiss" | "remove") => http.post<EarStaffReport>(`/outsideear/admin/reports/${e(id)}/resolve`, { action }),
  staffIdentity: (id: string, reason: string) => http.post<{ user_id: string; display_name: string }>(`/outsideear/admin/reports/${e(id)}/identity`, { reason }),
};

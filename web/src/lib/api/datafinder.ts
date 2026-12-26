// Matches services/agora/modules/datafinder/router.py. Searchers never get a group or a card id; a group never gets
// the searcher's name until it has agreed.
import { http } from "./http";

export const SIZES = [
  { value: "small", label: "Small" }, { value: "medium", label: "Medium" },
  { value: "large", label: "Large" }, { value: "very_large", label: "Very large" },
] as const;
export const ACCESS = [
  { value: "on_request", label: "Ask first" }, { value: "open", label: "Open to anyone" },
  { value: "collaboration", label: "With a collaboration" }, { value: "paid", label: "Paid access" },
  { value: "restricted", label: "Restricted" },
] as const;
export const RIGHTS = [
  { value: "unclear", label: "Not sure yet" }, { value: "group", label: "Our group" },
  { value: "institution", label: "Our institution" },
] as const;
export const labelOf = (list: readonly { value: string; label: string }[], v: string) => list.find((x) => x.value === v)?.label ?? "";

export interface Descriptor { modality: string; organism: string; size_bucket: string; access_terms: string; conditions?: string[] }
export interface Hit extends Descriptor { ref: string }
export interface SearchResult { count: number; datasets: Hit[]; limited: boolean }
export type RequestStatus = "pending" | "revealed" | "declined" | "withdrawn" | "expired" | "closed";
export interface MyRequest {
  id: string;
  status: RequestStatus;
  dataset: Descriptor | null;
  message: string;
  created_at: string;
  can_withdraw: boolean;
  group?: { id: string; name: string };
  conversation_group_id?: string | null;
}
export interface InboxRequest {
  id: string;
  status: RequestStatus;
  dataset: Descriptor | null;
  message: string;
  created_at: string;
  can_decide: boolean;
  searcher: { user_id: string; display_name: string } | null;
  searcher_fields: string[];
  conversation_group_id: string | null;
  deal_id: string | null;
  can_propose_deal: boolean;
}
export interface Card extends Descriptor {
  id: string;
  conditions: string[];
  share_conditions: boolean;
  rights_status: string;
  active: boolean;
  can_remove: boolean;
}
export interface CardIn {
  modality: string; organism: string; size_bucket: string; conditions: string[]; share_conditions: boolean;
  access_terms: string; rights_status: string;
}

const e = encodeURIComponent;
export const datafinder = {
  config: () => http.get<{ deals: boolean; searches_per_day: number; answer_days: number }>("/datafinder/config"),
  search: (body: { text: string; modality?: string; organism?: string }) => http.post<SearchResult>("/datafinder/search", body),
  ask: (ref: string, message: string) => http.post<MyRequest>(`/datafinder/hits/${e(ref)}/request`, { message }),
  mine: (offset = 0, limit = 20) => http.get<MyRequest[]>("/datafinder/requests", { offset, limit }),
  withdraw: (id: string) => http.post<MyRequest>(`/datafinder/requests/${e(id)}/withdraw`),
  cards: (groupId: string) => http.get<Card[]>(`/datafinder/groups/${e(groupId)}/cards`),
  addCard: (groupId: string, body: CardIn) => http.post<Card>(`/datafinder/groups/${e(groupId)}/cards`, body),
  removeCard: (id: string) => http.del<Card>(`/datafinder/cards/${e(id)}`),
  inbox: (groupId: string, offset = 0, limit = 20) => http.get<InboxRequest[]>(`/datafinder/groups/${e(groupId)}/requests`, { offset, limit }),
  decide: (id: string, reveal: boolean) => http.post<InboxRequest>(`/datafinder/requests/${e(id)}/decide`, { reveal }),
  deal: (id: string, body: { title: string; amount_minor: number; currency: string }) => http.post<InboxRequest>(`/datafinder/requests/${e(id)}/deal`, body),
};

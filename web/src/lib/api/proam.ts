// Matches services/agora/modules/proam/router.py. Request bodies are built by the screens from form rows.
import { http } from "./http";

export const EQUIPMENT: Record<string, string> = {
  telescope: "Telescope", microscope: "Microscope", "3d_printer": "3D printer", sdr: "Software-defined radio",
  weather_station: "Weather station", electronics_bench: "Electronics bench", camera: "Camera",
  audio_recorder: "Audio recorder", other: "Other equipment",
};
export const KINDS: Record<string, string> = {
  observation: "Observation", build: "Build", data_collection: "Data collection", field_recording: "Field recording",
};
export const CREDITS: Record<string, string> = {
  acknowledgement: "Acknowledgement", co_authorship: "Co-authorship", assists: "An Assist (signed thank-you)",
  paid: "Payment (test money only)",
};
export const FIELD_KINDS: Record<string, string> = {
  number: "Number", integer: "Whole number", string: "Text", boolean: "Yes or no", enum: "One of a list",
};
export const PAGE = 20;

export interface DataField { type: string; required?: boolean; values?: string[]; min?: number; max?: number; unit?: string }
export interface DataFormat { fields: Record<string, DataField>; order?: string[] }
/** Field names in the order the researcher wrote them. */
export const fieldOrder = (f: DataFormat): string[] => (f.order?.length ? f.order : Object.keys(f.fields));

export interface ProamRequestView {
  id: string; title: string; kind: string; specs: string; data_format: DataFormat; status: string;
  deadline: string | null; region: string; required_equipment: string[]; required_skills: string[]; credit_type: string;
  safety_notes: string; requester_id: string; requester_name: string; pay_amount_minor: number | null; currency: string;
  max_takers: number; spots_left: number; match_score?: number | null;
  review_note?: string; credit_group_id?: string | null; credit_group_name?: string | null; offers_waiting?: number;
  to_check?: number; declared_hazards?: boolean; declared_human_subjects?: boolean; declared_protected_species?: boolean;
}
export interface RequestInput {
  title: string; kind: string; specs: string; data_format: DataFormat; deadline: string | null; region: string;
  required_equipment: string[]; required_skills: string[]; credit_type: string; credit_group_id: string | null;
  pay_amount_minor: number | null; currency: string; safety_notes: string; declared_hazards: boolean;
  declared_human_subjects: boolean; declared_protected_species: boolean; max_takers: number;
}
export interface Equipment { kind: string; detail: string }
export interface ProfileInput { skills: string[]; equipment: Equipment[]; region: string; bio: string; visible: boolean }
export interface RecordEntry { title: string; credit_type: string; at: string; note?: string }
export interface AmateurProfile extends ProfileInput { user_id: string; tier: string; accepted_count: number; record: RecordEntry[] }
export interface Submission {
  id: string; status: string; review_note: string; metadata: Record<string, unknown>; notes: string; links: string[]; created_at: string;
}
export interface MyClaim {
  id: string; request_id: string; status: string; title: string; available: boolean; note: string; created_at: string;
  escrow_deal_id: string | null; request_status?: string; requester_id?: string; requester_name?: string;
  deadline?: string | null; credit_type?: string; pay_amount_minor?: number | null; currency?: string;
  can_submit?: boolean; resubmit_until?: string | null; submission?: Submission; credit_recorded?: boolean;
}
export interface Offer {
  id: string; user_id: string | null; display_name: string; status: string; note: string; tier: string | null;
  region: string; equipment: string[]; escrow_deal_id: string | null;
}
export interface Sent extends Submission {
  claim_id: string; user_id: string; display_name: string; credit: { recorded: boolean; note: string } | null;
}
export interface Match { user_id: string; display_name: string; equipment: string[]; region: string }
export interface Filters { region?: string; equipment?: string; kind?: string; q?: string }

const e = encodeURIComponent;
export const proam = {
  open: (f: Filters, offset = 0) => http.get<ProamRequestView[]>("/proam/requests",
    { ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)), limit: PAGE, offset }),
  request: (id: string) => http.get<ProamRequestView>(`/proam/requests/${e(id)}`),
  mine: (limit = PAGE) => http.get<ProamRequestView[]>("/proam/requests/mine", { limit }),
  create: (b: RequestInput) => http.post<ProamRequestView>("/proam/requests", b),
  edit: (id: string, b: RequestInput) => http.put<ProamRequestView>(`/proam/requests/${e(id)}`, b),
  close: (id: string) => http.post<{ status: string }>(`/proam/requests/${e(id)}/close`),
  deadline: (id: string, deadline: string) => http.post<{ status: string }>(`/proam/requests/${e(id)}/deadline`, { deadline }),
  matches: (id: string) => http.get<Match[]>(`/proam/requests/${e(id)}/matches`),
  offers: (id: string) => http.get<Offer[]>(`/proam/requests/${e(id)}/claims`, { limit: 200 }),
  submissions: (id: string) => http.get<Sent[]>(`/proam/requests/${e(id)}/submissions`, { limit: 200 }),
  claim: (id: string, note: string) => http.post<{ claim_id: string }>(`/proam/requests/${e(id)}/claim`, { note }),
  myClaims: (limit = PAGE) => http.get<MyClaim[]>("/proam/claims/mine", { limit }),
  choose: (claimId: string, accept: boolean) => http.post<{ status: string }>(`/proam/claims/${e(claimId)}/decide`, { accept, note: "" }),
  paymentDraft: (claimId: string) => http.post<unknown>(`/proam/claims/${e(claimId)}/payment-draft`),
  release: (claimId: string) => http.post<unknown>(`/proam/claims/${e(claimId)}/release`),
  withdraw: (claimId: string) => http.post<unknown>(`/proam/claims/${e(claimId)}/withdraw`),
  submit: (claimId: string, metadata: Record<string, unknown>, notes: string, links: string[]) =>
    http.post<unknown>(`/proam/claims/${e(claimId)}/submissions`, { metadata, notes, links }),
  decide: (id: string, accept: boolean, note: string) => http.post<unknown>(`/proam/submissions/${e(id)}/decide`, { accept, note }),
  takeBack: (id: string) => http.post<unknown>(`/proam/submissions/${e(id)}/withdraw`),
  retryCredit: (id: string) => http.post<{ recorded: boolean; note: string }>(`/proam/submissions/${e(id)}/credit`),
  profile: () => http.get<AmateurProfile>("/proam/profile"),
  profileOf: (userId: string) => http.get<AmateurProfile>(`/proam/profiles/${e(userId)}`),
  saveProfile: (b: ProfileInput) => http.put<AmateurProfile>("/proam/profile", b),
};

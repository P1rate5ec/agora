// Matches services/agora/modules/overmyshoulder/router.py. Session URLs carry a short-lived token: hand them to the
// browser's location only; never log, store or render them.
import { http } from "./http";

export type RequestState = "dispatching" | "matched" | "completed" | "unanswered" | "cancelled";
export type Urgency = "low" | "normal" | "high";

export interface HelpRequest {
  id: string;
  state: RequestState;
  instrument: string;
  problem: string;
  urgency: Urgency;
  wave: number;
  role: "requester" | "helper" | "pinged";
  requester_id: string | null;
  helper_id: string | null;
  requester_name: string | null;
  helper_name: string | null;
  helper_rating: number | null;
  rated: boolean;
  my_ping: string | null;
  ping_status?: string;
  my_camera_ack: boolean;
  my_recording_consent: boolean;
  recording_allowed: boolean;
  fallback: { secondopinion?: string };
  notices: Record<string, string>;
  created_at: string | null;
}
export interface Window { days: number[]; start: string; end: string }
export interface HelperProfile {
  skills_text: string;
  instruments: string[];
  languages: string[];
  timezone: string;
  windows: Window[];
  active: boolean;
  on_call: boolean;
  on_call_until: string | null;
  sessions: number;
  rating: number | null;
}
export type HelperInput = Pick<HelperProfile, "skills_text" | "languages" | "timezone" | "windows" | "active">;
export interface RatingResult { rated: boolean; thanks: "sent" | "unavailable" | "failed" | null }

const base = "/overmyshoulder";
const req = (id: string) => `${base}/requests/${encodeURIComponent(id)}`;

export const overmyshoulder = {
  notices: () => http.get<Record<string, string>>(`${base}/notices`),
  helper: () => http.get<HelperProfile>(`${base}/helper`),
  saveHelper: (body: HelperInput) => http.put<HelperProfile>(`${base}/helper`, body),
  removeHelper: () => http.del<void>(`${base}/helper`),
  onCall: (minutes: number) => http.post<HelperProfile>(`${base}/helper/on-call`, { minutes }),
  ask: (instrument: string, problem: string, urgency: Urgency) =>
    http.post<HelpRequest>(`${base}/requests`, { instrument, problem, urgency }),
  mine: () => http.get<HelpRequest[]>(`${base}/requests/mine`),
  pings: () => http.get<HelpRequest[]>(`${base}/pings`),
  helped: () => http.get<HelpRequest[]>(`${base}/helped`),
  accept: (id: string) => http.post<HelpRequest>(`${req(id)}/accept`, { camera_notice: true }),
  decline: (id: string) => http.post<unknown>(`${req(id)}/decline`),
  leave: (id: string) => http.post<unknown>(`${req(id)}/leave`),
  agreeCamera: (id: string) => http.post<HelpRequest>(`${req(id)}/camera-notice`),
  session: (id: string) => http.get<{ url: string }>(`${req(id)}/session`),
  recording: (id: string, consent: boolean) => http.post<{ recording_allowed: boolean }>(`${req(id)}/recording-consent`, { consent }),
  complete: (id: string) => http.post<HelpRequest>(`${req(id)}/complete`),
  noShow: (id: string) => http.post<HelpRequest>(`${req(id)}/no-show`),
  cancel: (id: string) => http.post<HelpRequest>(`${req(id)}/cancel`),
  rate: (id: string, stars: number, note: string, give_assist: boolean) =>
    http.post<RatingResult>(`${req(id)}/rate`, { stars, note, give_assist }),
  report: (id: string, reason: string, details: string) => http.post<unknown>(`${req(id)}/report`, { reason, details }),
  secondOpinion: (id: string) => http.post<unknown>(`${req(id)}/fallback/secondopinion`),
};

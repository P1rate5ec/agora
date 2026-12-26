// Matches services/agora/modules/labrefs/router.py (Two-Way References). Nobody's identity is ever in these answers:
// people appear under one-off names, times as days.
import { http } from "./http";

const e = encodeURIComponent;
const L = "/labrefs";

export interface Lab { id: string; name: string; institution: string; institution_domain: string; open_for_questions: boolean }
export interface LabInput { name: string; pi_orcid: string; institution?: string; institution_domain?: string }
export type Evidence = "coauthorship" | "orcid_employment";
export type LabStatus = "former" | "current";
export interface Affiliation { id: string; lab_id: string; lab_name: string; status: LabStatus; evidence: Evidence; open_to_questions: boolean; verified: boolean }
export interface Asker { pen_name: string; orcid_confirmed: boolean; same_institution: boolean }
export interface Ask { invite_id: string; lab: Lab; candidate: Asker; title: string; status: string; answer_by: string }
export interface Inquiry { id: string; lab: Lab | null; lab_name: string; your_name: string; status: "open" | "closed"; ends_on: string;
  threads: { id: string; name: string; status: "open" | "closed"; answered: boolean }[] }
export interface MyThread { id: string; lab_name: string; title: string; status: "open" | "closed"; answered: boolean; ends_on: string }
export const SCALES = ["mentoring", "hours", "authorship_fairness", "funding_stability"] as const;
export type Scale = (typeof SCALES)[number];
export type Answers = Partial<Record<Scale, number | null>> & { would_join_again?: "yes" | "no" | "unsure" | null };
export interface Thread {
  id: string; lab: Lab | null; you: { pid: string; role: "candidate" | "member" }; your_name: string; title: string;
  counterpart: { role: "candidate" | "member"; pen_name: string; verified?: string; orcid_confirmed?: boolean; same_institution?: boolean };
  answers: Answers | null; answers_editable: boolean; answers_passed_on: string | null; taken_back: boolean; free_text_open: boolean;
  status: "open" | "closed"; ends_on: string; disclaimer: string;
  messages: { id: string; role: "candidate" | "member"; mine: boolean; body: string; day: string; waiting: boolean }[];
}
export interface ReportedThread { id: string; reported_on: string; status: string }
export interface StaffThread { id: string; lab_name: string; lab_id: string | null; status: string; answers: Answers | null;
  messages: { role: "candidate" | "member"; body: string; day: string }[] }

export const labrefs = {
  labs: (q = "") => http.get<Lab[]>(`${L}/labs`, { q: q || undefined }),
  lab: (id: string) => http.get<Lab>(`${L}/labs/${e(id)}`),
  addLab: (body: LabInput) => http.post<Lab>(`${L}/labs`, body),
  availability: (id: string) => http.get<{ inquiry_allowed: boolean; reason: string }>(`${L}/labs/${e(id)}/availability`),
  claim: (id: string, body: { status: LabStatus; evidence: Evidence; open_to_questions?: boolean }) => http.post<Affiliation>(`${L}/labs/${e(id)}/affiliations`, body),
  affiliations: () => http.get<Affiliation[]>(`${L}/affiliations/me`),
  setOpen: (id: string, open_to_questions: boolean) => http.patch<Affiliation>(`${L}/affiliations/${e(id)}`, { open_to_questions }),
  removeAffiliation: (id: string) => http.del(`${L}/affiliations/${e(id)}`),
  ask: (lab_id: string) => http.post<Inquiry>(`${L}/inquiries`, { lab_id, understood: true }),
  inquiries: () => http.get<Inquiry[]>(`${L}/inquiries`),
  closeInquiry: (id: string) => http.post(`${L}/inquiries/${e(id)}/close`),
  inbox: () => http.get<Ask[]>(`${L}/inbox`),
  respond: (inviteId: string, accept: boolean) => http.post<{ status: string; thread_id?: string }>(`${L}/invites/${e(inviteId)}/respond`, { accept, understood: accept }),
  threads: () => http.get<MyThread[]>(`${L}/threads`),
  thread: (id: string) => http.get<Thread>(`${L}/threads/${e(id)}`),
  answer: (id: string, answers: Answers) => http.post<Thread>(`${L}/threads/${e(id)}/answers`, answers),
  write: (id: string, body: string) => http.post(`${L}/threads/${e(id)}/messages`, { body }),
  end: (id: string, take_back = false) => http.post(`${L}/threads/${e(id)}/end`, { take_back }),
  report: (id: string, body: { reason: string; details: string; close: boolean }) => http.post(`${L}/threads/${e(id)}/report`, body),
  staffReported: () => http.get<ReportedThread[]>(`${L}/admin/threads`),
  staffRead: (id: string, reason: string) => http.get<StaffThread>(`${L}/admin/threads/${e(id)}`, { reason }),
  staffClose: (id: string, reason: string, bar: "candidate" | "member" | null) => http.post(`${L}/admin/threads/${e(id)}/close`, { reason, bar }),
};

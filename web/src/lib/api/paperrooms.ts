// Matches services/agora/modules/paperrooms/router.py: rooms about one paper, journal clubs, translation, reading map.
import { http } from "./http";

const e = encodeURIComponent;
const R = "/paperrooms";
const C = `${R}/clubs`;

export type Audience = "mine" | "network";
export type Cadence = "weekly" | "biweekly" | "monthly";
export const CADENCE: Record<Cadence, string> = { weekly: "Every week", biweekly: "Every two weeks", monthly: "Every month" };

export interface PaperDetails { title: string; authors?: string[]; year?: number | null; abstract?: string; url?: string }
export interface RoomRow {
  id: string; group_id: string; title: string; doi: string | null; arxiv_id: string | null; year: number | null;
  authors: string[]; people: number; audience: Audience; archived: boolean;
}
export interface RoomPerson { user_id: string; is_agent: boolean; host: boolean; is_me: boolean; display_name: string; linkable: boolean }
export interface Room {
  id: string; group_id: string; audience: Audience; archived: boolean; is_host: boolean;
  paper: { title: string; abstract: string; authors: string[]; year: number | null; doi: string | null; arxiv_id: string | null; url: string;
    details: "found" | "member" | "none"; can_edit: boolean };
  summary: string; summary_is_ai: boolean; summary_state: "ready" | "no_abstract" | "unavailable" | "off"; summary_hidden: boolean;
  member_summary: { text: string; by: string; mine: boolean } | null;
  questions: string[]; questions_are_ai: boolean; links: { url: string; label?: string; kind?: string }[]; members: RoomPerson[];
  created?: boolean;
}
/** A connection's room as seen from outside: the paper, the host, how many people. */
export interface Door { id: string; title: string; year: number | null; authors: string[]; host: { user_id: string; display_name: string }; people: number }
export interface Lookup {
  found: boolean; doi: string | null; arxiv_id: string | null;
  paper: { title: string; authors: string[]; year: number | null; url: string; has_abstract: boolean } | null;
  my_room_id: string | null; open_rooms: Door[];
}
export interface NetworkPerson { user_id: string; display_name: string; relation: "wrote" | "cited"; confirmed: boolean }
export interface ClubRow {
  id: string; name: string; group_id: string; group_name: string; cadence: Cadence; active: boolean; auto_schedule: boolean;
  is_organiser: boolean; queued: number; next: { start_at: string; end_at: string; title: string | null } | null;
}
export interface ClubPaper { id: string; title: string; url: string; authors: string[]; year: number | null }
export interface QueuedPaper extends ClubPaper { votes: number; voted: boolean; by: string; can_remove: boolean }
export interface Meeting {
  id: string; start_at: string; end_at: string; status: "scheduled" | "done"; jitsi_url: string | null; paper_id: string | null;
  paper: ClubPaper | null; chosen_by: "auto" | "organiser"; fit: number; missed: number; people: number; suits_me: boolean;
}
export interface Club {
  id: string; group_id: string; group_name: string; name: string; cadence: Cadence; duration_min: number; window_days: number;
  wake_start: number; wake_end: number; timezone: string; auto_schedule: boolean; active: boolean; archived: boolean; is_organiser: boolean;
  people: number; reminders_muted: boolean; queue: QueuedPaper[]; sessions: Meeting[];
}
export interface SuggestedTime { start_at: string; suits: number; people: number; suits_me: boolean }
export interface ClubInput { group_id: string; name: string; cadence: Cadence; duration_min?: number; auto_schedule?: boolean; timezone?: string | null }
export type ClubChange = Partial<Pick<Club, "name" | "cadence" | "duration_min" | "window_days" | "wake_start" | "wake_end" | "auto_schedule" | "timezone" | "active">>;
export interface MapNode { id: string; title: string; url: string; year: number | null; wrote: string[]; read: string[]; proposed_by: string[] }
export interface ReadingMap { group_id: string; me: string; nodes: MapNode[]; edges: { from: string; to: string; kind: string }[]; members: Record<string, string> }
export interface Translation { original: string; translation: string | null; target_language: string; ai_generated: boolean }

export const paperrooms = {
  mine: (offset = 0) => http.get<{ rooms: RoomRow[]; more: boolean }>(R, { limit: 50, offset }),
  open: () => http.get<{ rooms: Door[] }>(`${R}/open`).then((r) => r.rooms),
  lookup: (identifier: string) => http.get<Lookup>(`${R}/lookup`, { identifier }),
  create: (body: { identifier?: string; audience: Audience; details?: PaperDetails; ai_summary?: boolean }) => http.post<Room>(R, body),
  room: (id: string) => http.get<Room>(`${R}/${e(id)}`),
  door: (id: string) => http.get<Door>(`${R}/${e(id)}/door`),
  join: (id: string) => http.post(`${R}/${e(id)}/join`),
  leave: (id: string) => http.post(`${R}/${e(id)}/leave`),
  network: (id: string) => http.get<{ people: NetworkPerson[] }>(`${R}/${e(id)}/network`).then((r) => r.people),
  regenerate: (id: string) => http.post(`${R}/${e(id)}/regenerate`),
  setAudience: (id: string, audience: Audience) => http.put(`${R}/${e(id)}/audience`, { audience }),
  setDetails: (id: string, details: PaperDetails) => http.put(`${R}/${e(id)}/details`, details),
  writeSummary: (id: string, text: string) => http.put(`${R}/${e(id)}/summary`, { text }),
  hideSummary: (id: string, hidden: boolean) => http.put(`${R}/${e(id)}/summary/hidden`, { hidden }),
  translate: (text: string, target_language: string) => http.post<Translation>(`${R}/translate`, { text, target_language }),
  map: (groupId: string) => http.get<ReadingMap>(`${R}/maps/${e(groupId)}`),

  clubs: (groupId?: string) => http.get<{ clubs: ClubRow[]; more: boolean }>(C, { group_id: groupId }).then((r) => r.clubs),
  createClub: (body: ClubInput) => http.post<Club>(C, body),
  club: (id: string) => http.get<Club>(`${C}/${e(id)}`),
  changeClub: (id: string, body: ClubChange) => http.patch<Club>(`${C}/${e(id)}`, body),
  muteReminders: (id: string, muted: boolean) => http.put(`${C}/${e(id)}/reminders`, { muted }),
  suggestPaper: (id: string, body: { identifier?: string; details?: PaperDetails }) => http.post<{ id: string; title: string; found: boolean }>(`${C}/${e(id)}/papers`, body),
  removePaper: (paperId: string) => http.del(`${C}/papers/${e(paperId)}`),
  vote: (paperId: string, on: boolean) => on ? http.post(`${C}/papers/${e(paperId)}/vote`) : http.del(`${C}/papers/${e(paperId)}/vote`),
  times: (id: string) => http.get<{ times: SuggestedTime[] }>(`${C}/${e(id)}/times`).then((r) => r.times),
  setMeeting: (id: string, start_at: string, paper_id?: string) => http.post(`${C}/${e(id)}/sessions`, { start_at, ...(paper_id ? { paper_id } : {}) }),
  scheduleFair: (id: string) => http.post<{ session_id: string | null }>(`${C}/${e(id)}/schedule`),
  changeMeeting: (sessionId: string, body: { start_at?: string; paper_id?: string }) => http.patch(`${C}/sessions/${e(sessionId)}`, body),
  cancelMeeting: (sessionId: string) => http.post(`${C}/sessions/${e(sessionId)}/cancel`),
};

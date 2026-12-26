// Matches services/agora/modules/tally/router.py (API prefix /v1).
import { http } from "@/lib/api/http";

export type QuestionState = "waiting" | "released" | "closing" | "closed" | "no_tally";
export type Outcome = "worked" | "could_not_reproduce" | "mixed";
export interface Question {
  id: string; text: string; tags: string[]; k: number; status: "open" | "closed"; state: QuestionState; message: string;
  released: boolean; created_at: string; ends_on: string | null; updated_on: string | null;
  /** Only once released. */
  responded?: number; tried?: number; not_tried?: number; just_counted?: number; outcomes?: Record<Outcome, number>;
  notes?: string[]; summary?: string;
}
export interface Warning { code: string; message: string }
export interface MyGroup { group_id: string; name: string; is_admin: boolean; opted_out: boolean; ai_reads: boolean; waiting: number }
export interface InboxItem {
  id: string; group_id: string; question: string; tags: string[]; k: number; status: "pending" | "answered" | "counted" | "silent";
  open: boolean; can_decide: boolean; received_on: string; ends_on: string | null; ai_draft: string | null; ai_label: string | null;
}
export interface DraftResult extends InboxItem { draft_state: string; draft_message: string }
export interface GroupSettings { group_id: string; opted_out: boolean; topics: string[]; topics_only: boolean; can_edit: boolean; ai_reads: boolean }
export interface GroupNote {
  id: string; group_id: string; text: string; author_name: string | null; ai_ok: boolean; mine: boolean; can_edit: boolean;
  can_delete: boolean; created_at: string; updated_at: string;
}
export interface AskBody { text: string; tags: string[]; k: number; wording_ok: boolean; replaces?: string }
export interface RespondBody { choice: "answer" | "count" | "silent"; tried?: boolean; outcome?: Outcome; note?: string; wording_ok?: boolean }

export const PAGE = 20;
const e = encodeURIComponent;
const page = (offset: number) => ({ limit: PAGE, offset });

export const tally = {
  ask: (body: AskBody) => http.post<Question>("/tally/questions", body),
  checkQuestion: async (text: string) => (await http.post<{ warnings: Warning[] }>("/tally/questions/check-wording", { text })).warnings,
  mine: (offset = 0) => http.get<Question[]>("/tally/questions", page(offset)),
  close: (id: string) => http.post<Question>(`/tally/questions/${e(id)}/close`),
  remove: (id: string) => http.del<unknown>(`/tally/questions/${e(id)}`),
  groups: () => http.get<MyGroup[]>("/tally/groups"),
  inbox: (group: string, offset = 0) => http.get<InboxItem[]>(`/tally/groups/${e(group)}/inbox`, page(offset)),
  draft: (id: string) => http.post<DraftResult>(`/tally/inbox/${e(id)}/draft`),
  checkNote: async (id: string, text: string) => (await http.post<{ warnings: Warning[] }>(`/tally/inbox/${e(id)}/check-wording`, { text })).warnings,
  respond: (id: string, body: RespondBody) => http.post<InboxItem>(`/tally/inbox/${e(id)}/respond`, body),
  report: (id: string, reason: string, details: string) => http.post<unknown>(`/tally/inbox/${e(id)}/report`, { reason, details }),
  settings: (group: string) => http.get<GroupSettings>(`/tally/groups/${e(group)}/settings`),
  saveSettings: (group: string, body: Pick<GroupSettings, "opted_out" | "topics" | "topics_only">) =>
    http.put<GroupSettings>(`/tally/groups/${e(group)}/settings`, body),
  notes: (group: string, offset = 0) => http.get<GroupNote[]>(`/tally/groups/${e(group)}/notes`, page(offset)),
  addNote: (group: string, text: string, ai_ok: boolean) => http.post<GroupNote>(`/tally/groups/${e(group)}/notes`, { text, ai_ok }),
  editNote: (id: string, text: string, ai_ok: boolean) => http.put<GroupNote>(`/tally/notes/${e(id)}`, { text, ai_ok }),
  removeNote: (id: string) => http.del<unknown>(`/tally/notes/${e(id)}`),
};

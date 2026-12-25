// Matches services/agora/modules/makingof/router.py (The Making Of). The evidence pickers read the publishing, feed
// and vault modules; each may be switched off, and then offers nothing.
import { http } from "./http";

export type StoryStatus = "draft" | "approved" | "published" | "private" | "retracted";
export interface TimelineItem { ref: string; id: string; at: string; kind: string; label: string; who: string | null; private: boolean }
export interface Claim { text: string; refs: string[] }
export interface Approver { user_id: string; name: string; me: boolean; approved: boolean; declined: boolean; note: string }
export type StoryAction = "edit" | "redraft" | "approve" | "decline" | "publish" | "keep_private" | "reopen" | "unpublish" | "delete";
export interface Story {
  id: string; group_id: string; group_name: string; title: string; status: StoryStatus; draft_source: "llm" | "template";
  ai_note: "" | "group_no_ai" | "no_opt_in" | "ai_unavailable"; missing_sources: string[]; version: string;
  claims: Claim[]; timeline: TimelineItem[]; rejected_claims: { text: string; why: string }[]; people: Approver[];
  notice: string; preview: string; can: Record<StoryAction, boolean>;
}
export interface StorySummary {
  id: string; group_id: string; group_name: string; title: string; status: StoryStatus; waiting_count: number;
  waiting_for_me: boolean; created_at: string | null;
}
export type ItemKind = "deadend" | "vault";
export interface OptInRow { item_kind: ItemKind; item_id: string; group_id: string }
export interface PrivateItem { kind: ItemKind; id: string; label: string }
export interface PaperRef { id: string; title: string }

const e = encodeURIComponent;
const story = (id: string) => `/makingof/stories/${e(id)}`;

export const makingof = {
  list: (groupId?: string) => http.get<StorySummary[]>("/makingof/stories", { group_id: groupId }),
  get: (id: string) => http.get<Story>(story(id)),
  create: (group_id: string, manuscript_id?: string) =>
    http.post<Story>("/makingof/stories", manuscript_id ? { group_id, manuscript_id } : { group_id }),
  edit: (id: string, claims: Claim[], title: string, version: string) =>
    http.put<Story>(`${story(id)}/claims`, { claims, title, version }),
  redraft: (id: string) => http.post<Story>(`${story(id)}/redraft`),
  approve: (id: string, version: string) => http.post<Story>(`${story(id)}/approve`, { version }),
  decline: (id: string, note: string) => http.post<Story>(`${story(id)}/decline`, { note }),
  publish: (id: string, version: string) => http.post<Story>(`${story(id)}/publish`, { version }),
  unpublish: (id: string) => http.post<Story>(`${story(id)}/unpublish`),
  keepPrivate: (id: string) => http.post<Story>(`${story(id)}/keep-private`),
  reopen: (id: string) => http.post<Story>(`${story(id)}/reopen`),
  remove: (id: string) => http.del<{ deleted: boolean }>(story(id)),
  optins: () => http.get<OptInRow[]>("/makingof/optins"),
  optIn: (row: OptInRow) => http.put<unknown>("/makingof/optins", row),
  optOut: (row: OptInRow) => http.post<{ removed: number }>("/makingof/optins/revoke", row),
  papers: (groupId: string): Promise<PaperRef[]> =>
    http.get<PaperRef[]>("/publishing/manuscripts", { group_id: groupId })
      .then((rows) => rows.map((r) => ({ id: r.id, title: r.title }))).catch(() => []),
  /** The member's own dead ends and vault entries, the only things they can offer to a story. */
  async privateItems(myId: string): Promise<PrivateItem[]> {
    const ends = await http.get<{ items: { id: string; title: string; author_id: string }[] }>("/feed/dead-ends", { limit: 50 })
      .then((r) => r.items.filter((d) => d.author_id === myId)
        .map((d) => ({ kind: "deadend" as const, id: d.id, label: `Dead end: ${d.title}` })))
      .catch(() => []);
    const vault = await http.get<{ id: string; created_at: string }[]>("/vault/entries")
      .then((rows) => rows.map((v) => ({ kind: "vault" as const, id: v.id, label: `Vault entry from ${v.created_at.slice(0, 10)} (only its date is used)` })))
      .catch(() => []);
    return [...ends, ...vault];
  },
};

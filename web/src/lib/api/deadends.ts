// The Dead ends board (services/agora/modules/feed/deadends.py). `private` means "my connections": the server shows it
// to them as well as to the author.
import { http } from "./http";

export type DeadEndVisibility = "private" | "public";
export interface DeadEnd { id: string; author_id: string; title: string; body: string; methods: string[]; visibility: DeadEndVisibility; created_at: string }
export interface DeadEndIn { title: string; body: string; methods: string[]; visibility: DeadEndVisibility }

const one = (id: string) => `/feed/dead-ends/${encodeURIComponent(id)}`;
export const deadends = {
  search: (q: string) => http.get<{ items: DeadEnd[] }>("/feed/dead-ends", { q, limit: 50 }).then((r) => r.items),
  create: (body: DeadEndIn) => http.post<DeadEnd>("/feed/dead-ends", body),
  update: (id: string, body: DeadEndIn) => http.patch<DeadEnd>(one(id), body),
  remove: (id: string) => http.del<unknown>(one(id)),
};

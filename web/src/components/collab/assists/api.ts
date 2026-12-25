// Matches services/agora/modules/assists/router.py.
import { http } from "@/lib/api/http";

export type Status = "pending" | "accepted" | "declined" | "withdrawn";

/** One thank-you as its writer or receiver sees it. */
export interface Mine {
  id: string; giver_id: string; receiver_id: string; giver_name: string; receiver_name: string;
  text: string; context_kind: string | null; link: string | null; status: Status; edited: boolean;
  created_at: string; accepted_at: string | null; sha256: string;
  /** Receiver only. */
  visible?: boolean;
  /** Writer only, while unanswered. */
  edits_left?: number;
}

/** One thank-you on a profile. `giver_id` is null when the writer is not named there. */
export interface Shown {
  id: string; giver_id: string | null; giver_name: string; text: string; context_kind: string | null;
  link: string | null; created_at: string; can_verify: boolean;
}

export interface Summary {
  count: number; by_kind: Record<string, number>; by_giver_field: Record<string, number>; recent: Shown[];
}

export interface Limits { min_text: number; max_text: number; per_day: number; left_today: number; pair_cooldown_days: number }

export interface Proof {
  ok: boolean; hash_ok: boolean; text_ok: boolean; seal_ok: boolean | null; sha256: string; sealed_at: string | null;
  canonical: string; statement: string; giver_name: string; receiver_name: string;
}

export const PAGE = 20;
const e = encodeURIComponent;

export const assists = {
  limits: () => http.get<Limits>("/assists/limits"),
  received: (offset = 0) => http.get<Mine[]>("/assists/received", { limit: PAGE, offset }),
  given: (offset = 0) => http.get<Mine[]>("/assists/given", { limit: PAGE, offset }),
  give: (body: { receiver_id: string; text: string; context_kind?: string; link?: string }) => http.post<Mine>("/assists", body),
  edit: (id: string, body: { text: string; context_kind: string | null; link: string | null }) => http.patch<Mine>(`/assists/${e(id)}`, body),
  withdraw: (id: string) => http.post<Mine>(`/assists/${e(id)}/withdraw`),
  respond: (id: string, body: { accept: boolean; visible?: boolean; sha256?: string }) => http.post<Mine>(`/assists/${e(id)}/respond`, body),
  setVisible: (id: string, visible: boolean) => http.post<Mine>(`/assists/${e(id)}/visibility`, { visible }),
  profile: (userId: string, offset = 0) => http.get<Summary>(`/assists/user/${e(userId)}`, { limit: 5, offset }),
  verify: (id: string) => http.get<Proof>(`/assists/${e(id)}/verify`),
  check: (id: string, text: string) => http.post<{ matches: boolean }>(`/assists/${e(id)}/check`, { text }),
  exportMine: () => http.get<unknown>("/assists/me/export"),
};

/** What the help was for, in plain words. Kinds the writer can pick; the rest are set by other parts of Agora. */
export const PICKABLE = [
  { value: "other", label: "Something else" },
  { value: "paper", label: "A paper" },
  { value: "project", label: "A project" },
];
const LABELS: Record<string, string> = {
  paper: "A paper", project: "A project", other: "Other help", missingpiece: "Missing Piece", secondopinion: "Second Opinion",
  favorloops: "Favor Loops", coldread: "Cold Read", overmyshoulder: "Over My Shoulder", outside_ear: "Outside Ear",
  grantshelf: "Grant Shelf", proam_request: "Pro-Am request", general: "Other help",
};
export const kindLabel = (k: string | null | undefined) => LABELS[k ?? "general"] ?? "Other help";

/** The address a stored link may open: web pages and DOIs only, else nothing. */
export function linkHref(link: string | null | undefined): string | null {
  if (!link) return null;
  const doi = link.replace(/^doi:/i, "");
  if (/^10\.\d+(\.\d+)*\/\S+$/.test(doi)) return `https://doi.org/${encodeURI(doi)}`;
  return /^https?:\/\/[^\s/?#@]+\.[^\s/?#@]+([/?#]\S*)?$/i.test(link) ? link : null;
}

/** The server's sentence, as a sentence. */
export function problem(x: unknown): string {
  const m = x instanceof Error ? x.message : "";
  if (!m) return "Something went wrong. Try again.";
  const s = m.charAt(0).toUpperCase() + m.slice(1);
  return /[.!?]$/.test(s) ? s : `${s}.`;
}

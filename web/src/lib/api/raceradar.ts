// Matches services/agora/modules/raceradar/router.py.
import { http } from "./http";

export interface RadarConfig {
  min_words: number; min_matched_words: number; max_words: number; max_pairs: number; max_drafts: number;
  max_matched_drafts: number; match_after_days: number; consent_days: number; preprints_live: boolean; disclaimer: string;
}
export interface Draft {
  id: string; group_id: string; label: string; categories: string[]; blind: boolean; active: boolean; keyword_count: number;
  created_at: string;
  /** The server's secret changed: this draft can no longer be compared. */
  needs_adding_again?: boolean;
}
export interface Alert {
  id: string; draft_label: string; label: string; why: string[]; dismissed: boolean; created_at: string;
  unreadable?: boolean;
  paper: { title?: string; authors?: string[]; url?: string | null; year?: number | null };
}
export interface Match {
  id: string; status: "pending" | "revealed" | "declined" | "closed"; detected_at: string; window_ends_at: string;
  draft_label: string; your_consent: boolean | null;
  other_group?: { id: string; name: string; admins: { user_id: string; display_name: string }[] };
}
export interface NewDraft {
  keyword_hashes: string[]; phrase_hashes: string[]; categories: string[]; label: string; blind: boolean;
}

const e = encodeURIComponent;
const base = (g: string) => `/raceradar/groups/${e(g)}`;

export const raceradar = {
  config: () => http.get<RadarConfig>("/raceradar/config"),
  drafts: (g: string) => http.get<Draft[]>(`${base(g)}/fingerprints`),
  add: (g: string, body: NewDraft) => http.post<Draft>(`${base(g)}/fingerprints`, body),
  remove: (id: string) => http.del<Draft>(`/raceradar/fingerprints/${e(id)}`),
  alerts: (g: string, dismissed = false, offset = 0) =>
    http.get<{ alerts: Alert[]; total: number; disclaimer: string }>(`${base(g)}/alerts`, { dismissed, offset, limit: 20 }),
  dismiss: (id: string, dismissed: boolean) => http.post<Alert>(`/raceradar/alerts/${e(id)}/dismiss`, { dismissed }),
  matches: (g: string, offset = 0, limit = 20) => http.get<Match[]>(`${base(g)}/overlaps`, { offset, limit }),
  consent: (g: string, id: string, agree: boolean) => http.post<Match>(`${base(g)}/overlaps/${e(id)}/consent`, { agree }),
};

/** arXiv subject areas offered in the form; the API accepts any arXiv area. */
export const SUBJECT_AREAS: [string, string][] = [
  ["cs.LG", "Machine learning"], ["cs.AI", "Artificial intelligence"], ["cs.CL", "Language"], ["cs.CV", "Vision"],
  ["cs.RO", "Robotics"], ["stat.ML", "Statistical learning"], ["stat.ME", "Statistical methods"],
  ["math.OC", "Optimisation"], ["math.PR", "Probability"], ["q-bio.BM", "Biomolecules"], ["q-bio.GN", "Genomics"],
  ["q-bio.NC", "Neuroscience"], ["q-bio.PE", "Ecology and evolution"], ["physics.ao-ph", "Atmosphere and ocean"],
  ["cond-mat.mtrl-sci", "Materials"], ["quant-ph", "Quantum physics"], ["astro-ph.CO", "Cosmology"],
  ["hep-th", "High-energy theory"], ["econ.GN", "Economics"], ["eess.SP", "Signal processing"],
];
export const areaName = (code: string) => SUBJECT_AREAS.find(([c]) => c === code)?.[1] ?? code;

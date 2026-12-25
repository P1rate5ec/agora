// Matches services/agora/modules/rosetta/router.py (the Blind Spot Report).
import { http } from "./http";

export type Verdict = "useful" | "not_new" | "wrong";
export const VERDICTS: { value: Verdict; label: string }[] = [
  { value: "useful", label: "Useful" }, { value: "not_new", label: "Not new to me" }, { value: "wrong", label: "Wrong" },
];
export type Person =
  | { kind: "member"; user_id: string; display_name: string }
  | { kind: "author"; name: string; orcid_url: string | null; openalex_url: string | null };
export interface Bridge {
  key: string; problem: string; explanation: string; your_term: string; their_term: string;
  paper: { title: string; year: number | null; field: string; doi: string | null; url: string | null };
  person: Person | null; feedback: Verdict | null;
}
export interface Report {
  report_id: string | null; items: Bridge[]; stale: boolean; generated_at: string | null;
  state: "none" | "ok" | "no_matches"; sent_queries: string[]; needs_ai_opt_in: boolean; needs_search_consent: boolean;
  search_consent: boolean; search_notice: string; search_available: boolean; generating: boolean; runs_left: number;
  error: string | null; notice: string;
}

export const rosetta = {
  report: () => http.get<Report>("/rosetta/report"),
  consent: (search: boolean) => http.put<Report>("/rosetta/consent", { search }),
  regenerate: () => http.post<Report>("/rosetta/report/regenerate"),
  remove: () => http.del<Report>("/rosetta/report"),
  feedback: (item_key: string, verdict: Verdict) => http.post<{ ok: boolean }>("/rosetta/feedback", { item_key, verdict }),
};

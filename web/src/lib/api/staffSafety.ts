// Emergency freeze and kept evidence (staff). Matches services/agora/modules/moderation/staff_routes.py.
import { http } from "./http";

const e = encodeURIComponent;

/** May this staff member freeze an account alone, for how long, and how many times more today. */
export interface FreezeStatus { allowed: boolean; who: "off" | "admin" | "moderator"; hours: number; left_today: number }
export interface Frozen { user_id: string; status: "frozen"; until: string; content: "hidden"; report_id: string | null }

export type EvidenceTrigger = "content_removed" | "account_erased" | "member_deleted" | "auto_hidden" | "moderator" | "image_match";
export interface EvidenceItem {
  id: string; report_id: string; kind: string; target_id: string; user_id: string | null; trigger: EvidenceTrigger;
  item_state: "kept" | "gone" | "unreachable" | "not_supported"; created_at: string; expires_at: string; extended: boolean;
}
export interface EvidenceRecord extends EvidenceItem {
  record: {
    report: { reason: string; details: string; reported_at: string | null };
    account: { user_id: string; name: string; email: string | null } | null;
    item: { title?: string | null; text?: string; written_at?: string | number | null };
    /** A held picture is never sent to the browser. */
    image?: { type: string; size: number; sha256: string };
  };
}

export const staffSafety = {
  freezeStatus: () => http.get<FreezeStatus>("/moderation/freeze"),
  freeze: (userId: string, reason: string) => http.post<Frozen>(`/moderation/users/${e(userId)}/freeze`, { reason }),
  unfreeze: (userId: string, note = "") => http.post<{ user_id: string; status: "active" }>(`/moderation/users/${e(userId)}/unfreeze`, { note }),
  keepCopy: (reportId: string, reason: string) => http.post<EvidenceItem>(`/moderation/queue/${e(reportId)}/keep`, { reason }),
  evidence: () => http.get<EvidenceItem[]>("/moderation/evidence"),
  readEvidence: (id: string, reason: string, grantId?: string) =>
    http.post<EvidenceRecord>(`/moderation/evidence/${e(id)}/read`, grantId ? { reason, grant_id: grantId } : { reason }),
  extendEvidence: (id: string, days: number, reason: string) =>
    http.post<EvidenceItem>(`/moderation/evidence/${e(id)}/extend`, { days, reason }),
};

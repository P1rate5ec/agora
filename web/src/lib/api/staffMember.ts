// Staff tools for one member, by member id (moderators; each call is written to the staff audit trail):
// account/router.py (/account/admin/users/{id}/ban), avatars/router.py (/avatars/staff/{id}/remove-photo),
// reputation/router.py (/reputation/admin/...) and profile/router.py (/profile/persona/{id}/verify-career).
import { http, request } from "./http";

const e = encodeURIComponent;
export interface StaffCredit { id: string; amount: number; requested: number; source_event: string; source_id: string | null; reversal: boolean; reason: string; created_at: string | null }
export interface TwoPerson { user_id: string; status: "awaiting_second" | "banned" | "active"; report_id: string }

export const staffMember = {
  /** Two staff members: the first call proposes ("awaiting_second"), a different one applies it ("banned"). */
  ban: (userId: string, reason: string) => http.post<TwoPerson>(`/account/admin/users/${e(userId)}/ban`, { reason }),
  /** Deletes the picture's bytes; the member falls back to their drawn avatar and is told why. */
  removePhoto: (userId: string, reason: string) => http.post<{ user_id: string; removed: boolean }>(`/avatars/staff/${e(userId)}/remove-photo`, { reason }),
  credits: (userId: string) => http.get<StaffCredit[]>(`/reputation/admin/users/${e(userId)}/credits`),
  reverseCredit: (creditId: string, reason: string) => http.post<StaffCredit>(`/reputation/admin/credits/${e(creditId)}/reverse`, { reason }),
  /** While under review a member's rank is hidden from others. */
  setUnderReview: (userId: string, value: boolean) => http.post<{ under_review: boolean }>(`/reputation/admin/users/${e(userId)}/review`, { value }),
  setCareerVerified: (userId: string, verified: boolean) =>
    request<{ ok: boolean }>("POST", `/profile/persona/${e(userId)}/verify-career`, { query: { verified } }),
};

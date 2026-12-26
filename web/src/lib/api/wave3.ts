/** True when an error only says that a feature is off or closed to this member. Kept for screens that still import it. */
export function notEnabled(err: string | null): boolean {
  return !!err && /feature not enabled|not found|forbidden|403|404/i.test(err);
}

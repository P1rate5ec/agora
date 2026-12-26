"use client";

/** True for 403/404 style responses that mean the feature is off or not available to this user. */
export function notEnabled(err: string | null): boolean {
  return !!err && /feature not enabled|not found|forbidden|403|404/i.test(err);
}

/** Shows a friendly state for feature-off / 403 / 404 errors, else the raw error. */
export function ApiProblem({ error, what }: { error: string; what: string }) {
  if (notEnabled(error)) return <p className="notice" role="status">{what} is not enabled yet, or you do not have access to it.</p>;
  return <p role="alert" className="alert alert-error">{error}</p>;
}

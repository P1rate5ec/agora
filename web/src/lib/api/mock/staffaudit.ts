/** Mock of GET /staffaudit/outbox/dead (services/agora/modules/staffaudit/router.py): counts by kind only. */
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };

export function staffauditMock(method: string, path: string): Res {
  if (method === "GET" && path === "/staffaudit/outbox/dead") {
    const kinds = [
      { kind: "notify.push", dead: 2, oldest_at: new Date(Date.now() - 5 * 3600_000).toISOString(), replayable: true },
      { kind: "payments.payout", dead: 1, oldest_at: new Date(Date.now() - 26 * 3600_000).toISOString(), replayable: false },
    ];
    return { hit: true, out: { total: kinds.reduce((n, k) => n + k.dead, 0), kinds } };
  }
  if (method === "POST" && /^\/staffaudit\/outbox\/dead\/[^/]+\/replay$/.test(path)) return { hit: true, out: null, status: 404, error: "not found" };
  return { hit: false };
}

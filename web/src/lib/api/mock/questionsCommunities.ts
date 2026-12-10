/** Mock of the Questions communities routes (services/agora/modules/questions/community_routes.py): requests that
 * wait for staff review, join/leave, admins, removals and bans. `ME` in seeded data stands for the signed-in member. */
import type { CommunityCard, CommunityFull, CommunityStatus } from "../questions";

type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });

export interface MC {
  slug: string; name: string; description: string; rules: string; fields: string[]; status: CommunityStatus;
  createdBy: string; members: Set<string>; admins: Map<string, "owner" | "admin">; bans: { id: string; user: string; anonymous: boolean; reason: string }[];
  note: string; created: number;
}
const ME = "ME";
const NAMES: Record<string, string> = { u_ada: "Ada Okafor", u_lin: "Lin Haoran", u_sofia: "Sofía Ramírez", u_kwame: "Kwame Mensah", u_mira: "Mira Castell" };
export let communities: MC[] = [];
let n = 0;
const who = (id: string, me: string) => (id === ME ? me : id);

export function resetCommunities(): void {
  n = 0;
  const now = Date.now();
  const mk = (slug: string, name: string, description: string, owner: string, members: string[], extra: Partial<MC> = {}): MC => ({
    slug, name, description, rules: "1. Stay on topic.\n2. Cite sources when you can.", fields: [], status: "approved", createdBy: owner,
    members: new Set([owner, ...members]), admins: new Map([[owner, "owner"]]), bans: [], note: "", created: now - 30 * 86400_000, ...extra });
  communities = [
    mk("ocean-color", "Ocean colour", "Satellite ocean colour, blooms and sensor calibration.", "u_mira", ["u_kwame", "u_sofia"], { fields: ["Marine biology", "Remote sensing"] }),
    mk("julia-numerics", "Julia numerics", "Solvers, stiffness and performance in Julia.", "u_lin", ["u_kwame"], { fields: ["Applied mathematics"] }),
    mk("replication", "Replication help", "When results don't replicate: methods, people and next steps.", ME, ["u_sofia", "u_kwame"]),
  ];
}
resetCommunities();

export const communityOf = (slug: string | null | undefined) => communities.find((c) => c.slug === slug);
export const isAdmin = (c: MC | undefined, me: string) => !!c && [...c.admins.keys()].some((k) => who(k, me) === me);
export const isBanned = (c: MC | undefined, me: string) => !!c && c.bans.some((b) => who(b.user, me) === me);
const role = (c: MC, me: string) => [...c.admins.entries()].find(([k]) => who(k, me) === me)?.[1] ?? null;
export const joined = (c: MC, me: string) => [...c.members].some((k) => who(k, me) === me);

function card(c: MC, me: string, counts: Map<string, number>): CommunityCard {
  const out: CommunityCard = { slug: c.slug, name: c.name, description: c.description, fields: c.fields, status: c.status, members: c.members.size,
    joined: joined(c, me), questions: counts.get(c.slug) ?? 0, role: role(c, me), from_profile: false };
  if (who(c.createdBy, me) === me && c.status !== "approved") out.review_note = c.note;
  return out;
}
function fullOf(c: MC, me: string, counts: Map<string, number>): CommunityFull {
  const out: CommunityFull = { ...card(c, me, counts), rules: c.rules, created_at: new Date(c.created).toISOString(), banned: isBanned(c, me) };
  if (out.role) out.admins = [...c.admins.entries()].map(([k, r]) => ({ user_id: who(k, me), role: r, display_name: k === ME ? "You" : NAMES[k] ?? "Member" }));
  return out;
}

/** `counts`: questions per community the viewer can see. `authorOf(kind, id)` finds a post's writer (for bans). */
export function communitiesMock(method: string, path: string, body: unknown, query: Record<string, unknown>, me: string, counts: Map<string, number>,
  authorOf: (kind: string, id: string) => { author: string; anonymous: boolean; community: string | null } | null,
  setRemoved: (kind: string, id: string, removed: boolean, reason: string) => void): Res {
  const b = (body ?? {}) as Record<string, unknown>;
  let r: RegExpMatchArray | null;
  if (path === "/questions/communities") {
    if (method === "GET") {
      const mine = communities.filter((c) => (c.status === "approved" && (joined(c, me) || role(c, me)))
        || (who(c.createdBy, me) === me && (c.status === "pending" || c.status === "rejected")));
      const popular = communities.filter((c) => c.status === "approved" && !mine.includes(c)).sort((a, c) => c.members.size - a.members.size);
      return ok({ home: mine.map((c) => card(c, me, counts)), popular: popular.map((c) => card(c, me, counts)),
        fields: [{ slug: "marine-biology", name: "Marine biology", from_profile: true }], tags: ["chlorophyll", "julia", "replication"] });
    }
    if (method === "POST") {
      const slug = String(b.slug ?? "");
      if (!/^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$/.test(slug)) return err(400, "the address must be 3 to 40 lower-case letters, digits or single hyphens");
      if (communityOf(slug)) return err(409, "that address is taken");
      const c: MC = { slug, name: String(b.name ?? ""), description: String(b.description ?? ""), rules: String(b.rules ?? ""), fields: (b.fields as string[]) ?? [],
        status: "pending", createdBy: me, members: new Set(), admins: new Map([[me, "owner"]]), bans: [], note: "", created: Date.now() };
      communities.push(c);
      return ok(fullOf(c, me, counts));
    }
  }
  if (path === "/questions/staff/communities" && method === "GET") {
    return ok({ items: communities.filter((c) => c.status === String(query.status ?? "pending")).map(staffCard) });
  }
  if ((r = path.match(/^\/questions\/staff\/communities\/([^/]+)\/(review|suspend)$/)) && method === "POST") {
    const c = communityOf(decodeURIComponent(r[1]!));
    if (!c) return err(404, "community not found");
    if (r[2] === "review") { c.status = b.approve ? "approved" : "rejected"; if (b.approve) c.members.add(c.createdBy); }
    else c.status = b.on ? "suspended" : "approved";
    c.note = String(b.note ?? "");
    return ok(staffCard(c));
  }
  if (!(r = path.match(/^\/questions\/communities\/([^/]+)(?:\/(join|admins|moderate|bans))?(?:\/([^/]+))?$/))) return { hit: false };
  const c = communityOf(decodeURIComponent(r[1]!));
  const visible = c && (c.status === "approved" || who(c.createdBy, me) === me);
  if (!c || !visible) return err(404, "community not found");
  const admin = isAdmin(c, me);
  switch (`${method} ${r[2] ?? ""}`) {
    case "GET ": return ok(fullOf(c, me, counts));
    case "PATCH ":
      if (!admin) return err(403, "community admins only");
      Object.assign(c, { name: b.name ?? c.name, description: b.description ?? c.description, rules: b.rules ?? c.rules });
      return ok(fullOf(c, me, counts));
    case "PUT join":
      if (c.status !== "approved") return err(404, "community not found");
      for (const k of [...c.members]) if (who(k, me) === me) c.members.delete(k);
      if (b.on) c.members.add(me);
      return ok({ slug: c.slug, joined: !!b.on, members: c.members.size });
    case "POST admins":
      if (!admin) return err(403, "community admins only");
      if (!c.members.has(String(b.user_id))) return err(400, "only members who joined the community can become its admins");
      c.admins.set(String(b.user_id), "admin");
      return ok(fullOf(c, me, counts));
    case "DELETE admins":
      if (!admin) return err(403, "community admins only");
      for (const k of [...c.admins.keys()]) if (who(k, me) === r[3]) c.admins.delete(k);
      if (![...c.admins.values()].includes("owner")) { const next = [...c.admins.keys()][0]; if (next) c.admins.set(next, "owner"); }
      return ok(fullOf(c, me, counts));
    case "POST moderate": {
      if (!admin) return err(403, "community admins only");
      const t = authorOf(String(b.kind), String(b.target_id));
      if (!t || t.community !== c.slug) return err(404, "not found");
      setRemoved(String(b.kind), String(b.target_id), !!b.removed, `Removed by a/${c.slug} admins: ${String(b.reason ?? "")}`);
      return ok({ id: b.target_id, kind: b.kind, status: b.removed ? "removed" : "visible" });
    }
    case "GET bans":
      if (!admin) return err(403, "community admins only");
      return ok({ items: c.bans.map((x) => ({ ban_id: x.id, display_name: x.anonymous ? "Anonymous member" : NAMES[x.user] ?? "Member", reason: x.reason, created_at: new Date().toISOString() })) });
    case "POST bans": {
      if (!admin) return err(403, "community admins only");
      const t = authorOf(String(b.kind), String(b.target_id));
      if (!t || t.community !== c.slug) return err(404, "not found");
      if (t.author === me || c.admins.has(t.author)) return err(403, "admins can't ban themselves or other admins");
      const ban = { id: `ban_${++n}`, user: t.author, anonymous: t.anonymous, reason: String(b.reason ?? "") };
      c.bans.push(ban);
      return ok({ ban_id: ban.id, slug: c.slug });
    }
    case "DELETE bans":
      if (!admin) return err(403, "community admins only");
      c.bans = c.bans.filter((x) => x.id !== r[3]);
      return ok(null);
  }
  return { hit: false };
}

function staffCard(c: MC) {
  return { slug: c.slug, name: c.name, description: c.description, rules: c.rules, fields: c.fields, status: c.status, created_by: c.createdBy,
    requester_name: NAMES[c.createdBy] ?? "Member", created_at: new Date(c.created).toISOString(), review_note: c.note };
}

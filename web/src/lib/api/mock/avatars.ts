/** Mock of services/agora/modules/avatars/router.py (catalogue copied from its data/catalogue.json). */
import catalogueJson from "./avatarCatalogue.json";  // copy of the services catalogue (a test keeps them equal)

type Obj = Record<string, unknown>;
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });

interface Opt { id: string; label: string; color?: string; min_step?: number }
interface Slot { id: string; label: string; options: Opt[] }
const CAT = catalogueJson as unknown as { slots: Slot[]; default: Record<string, string> };
const MY_STEP = 7; // the mock member is Encyclopedist · Delta-V

const STARTERS: Record<string, Record<string, string>> = {
  u_lin: { bg: "sky", skin: "s3", hair: "short", hair_color: "black", eyes: "square_glasses", top: "collar", top_color: "white", cosmos: "planet" },
  u_sofia: { bg: "sunset", skin: "s2", hair: "long", hair_color: "brown", eyes: "happy", top: "labcoat", top_color: "pink", cosmos: "moon" },
  u_mara: { bg: "moss", skin: "s5", hair: "curly", hair_color: "black", eyes: "dots", mouth: "grin", top: "hoodie", top_color: "orange", extra: "headphones", cosmos: "star" },
};
interface State { mode: "builder" | "photo"; spec: Record<string, string>; photo: Blob | null; version: number; vis: string }
const fresh = (): State => ({ mode: "builder", spec: { ...CAT.default, hair: "bun", hair_color: "violet", eyes: "round_glasses", top_color: "green", cosmos: "planet" }, photo: null, version: 0, vis: "matches" });
let st = fresh();
export function resetAvatars(): void { st = fresh(); }

/** The mock picture as a blob (photoBlob in mock mode). */
export function mockPhoto(): Blob | null { return st.photo; }

const own = (me: string) => ({ user_id: me, mode: st.mode, spec: st.spec, has_photo: !!st.photo,
  photo_url: st.photo ? `/v1/avatars/user/${me}/photo?v=${st.version}` : null, photo_removed_reason: null, step: MY_STEP, photo_visibility: st.vis });
const pub = (id: string, me: string) => id === me
  ? { user_id: id, mode: st.mode, spec: st.spec, photo_url: st.mode === "photo" && st.photo ? own(me).photo_url : null }
  : { user_id: id, mode: "builder", spec: { ...CAT.default, ...(STARTERS[id] ?? { skin: "lilac" }) }, photo_url: null };

export function avatarsMock(method: string, path: string, body: unknown, me: string, query?: Record<string, unknown>): Res {
  if (!path.startsWith("/avatars/")) return { hit: false };
  const b = (body ?? {}) as Obj;
  if (method === "GET" && path === "/avatars/catalogue") {
    return ok({ default: CAT.default, slots: CAT.slots.map((s) => ({ ...s, options: s.options.map((o) => ({ ...o, locked: (o.min_step ?? 1) > MY_STEP })) })) });
  }
  if (method === "GET" && path === "/avatars/me") return ok(own(me));
  if (path === "/avatars/me/photo-visibility" && (method === "GET" || method === "PUT")) {
    const levels = ["public", "followers", "matches", "private"];
    if (method === "PUT") {
      if (!levels.includes(String(b.photo_visibility))) return err(422, "photo_visibility: input should be 'public', 'followers', 'matches' or 'private'");
      // Like the server (avatars README): changing the level bumps `?v=` in photo_url, so cached copies are not reused.
      if (st.vis !== String(b.photo_visibility)) st.version += 1;
      st.vis = String(b.photo_visibility);
    }
    return ok({ photo_visibility: st.vis, levels, default: "matches" });
  }
  if (method === "PUT" && path === "/avatars/me/builder") {
    const spec = { ...st.spec, ...((b.spec ?? {}) as Record<string, string>) };
    for (const [k, v] of Object.entries(spec)) {
      const opt = CAT.slots.find((s) => s.id === k)?.options.find((o) => o.id === v);
      if (!opt) return err(400, `unknown option for ${k}`);
      if ((opt.min_step ?? 1) > MY_STEP) return err(400, `${opt.label} unlocks at a higher rank`);
    }
    st.spec = spec;
    if (b.use !== false) st.mode = "builder";
    return ok(own(me));
  }
  if (method === "PUT" && path === "/avatars/me/mode") {
    if (b.mode === "photo" && !st.photo) return err(400, "upload a picture first");
    st.mode = b.mode === "photo" ? "photo" : "builder";
    return ok(own(me));
  }
  if (method === "POST" && path === "/avatars/me/photo") {
    const f = b.file;
    if (!(f instanceof Blob)) return err(400, "the file is empty");
    st.photo = f;
    st.version += 1;
    st.mode = "photo";
    return ok(own(me));
  }
  if (method === "DELETE" && path === "/avatars/me/photo") {
    st.photo = null;
    st.mode = "builder";
    st.version += 1;
    return ok(own(me));
  }
  if (method === "GET" && path === "/avatars/batch") {
    const ids = String((query ?? {}).ids ?? "").split(",").filter(Boolean).slice(0, 100);
    return ok({ items: Object.fromEntries(ids.map((id) => [id, pub(id, me)])) });
  }
  const u = /^\/avatars\/user\/([^/]+)$/.exec(path);
  if (u && method === "GET") return ok(pub(u[1]!, me));
  return { hit: false };
}

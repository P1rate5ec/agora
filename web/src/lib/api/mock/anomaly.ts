/** Mock of the Anomaly Drawer routes (services/agora/modules/anomaly/router.py). "Matches" are fixed samples: the mock
 * compares nothing. */
import type { AnomalyEntry, AnomalyInput, AnomalyMatch, AnomalyOptions } from "../anomaly";

type Obj = Record<string, unknown>;
type Res = { hit: false } | { hit: true; out: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, out: null, status, error });
const day = (offset: number) => new Date(Date.now() + offset * 86_400_000).toISOString();

type MockMatch = AnomalyMatch & { theirYes: boolean; theirName: boolean };
const base: Omit<AnomalyEntry, "id" | "created_at" | "updated_at"> = {
  mine: true, group_id: null, mode: "server", label: null, system: null, method: null, quantity: null, other_names: null, conditions: null,
  expected: null, observed: null, magnitude: null, direction: null, free_text: null, tags: [], sha256: "0".repeat(64), sealed_at: null,
  author_name: null, seek_match: true, compare_meaning: false, hints: [], comparing: "waiting",
};
const entry = (id: string, ago: number, more: Partial<AnomalyEntry>): AnomalyEntry => ({ ...base, id, created_at: day(-ago), updated_at: day(-ago), ...more });

interface State { entries: AnomalyEntry[]; matches: MockMatch[]; next: number }
const match = (id: string, more: Partial<MockMatch>): MockMatch => ({
  match_id: id, my_entry_id: "an_1", my_entry_label: "Cold water puzzle", my_consent: null, my_name_shared: null, status: "pending",
  same: ["system", "quantity", "direction", "size"], message: "Someone else has logged a similar anomaly.", created_on: day(-2).slice(0, 10),
  ends_on: day(58).slice(0, 10), theirYes: true, theirName: true, ...more,
});
const fresh = (): State => ({
  next: 10,
  entries: [
    entry("an_1", 20, { label: "Cold water puzzle", system: "Zebrafish embryos, 2 days old", method: "Counting beats in microscope videos", quantity: "Heart rate",
      direction: "up", expected: "The heart slows down in cold water", observed: "The heart sped up within a minute and stayed fast", magnitude: "30%",
      conditions: "Water at 18 °C, in the dark", comparing: "on", sealed_at: day(-20) }),
    entry("an_2", 1, { system: "Sourdough starter", method: "pH strips", quantity: "Acidity", direction: "down", expected: "More acid every day",
      observed: "Acidity rose for two days", magnitude: "a lot", conditions: "Kitchen shelf",
      hints: ["You chose \"lower\", but the description sounds like \"higher\". We compare using your choice.",
        "We could not read the size. Write it like \"2 times\", \"30%\" or \"15 mmHg\" and it will be compared too."] }),
    entry("an_3", 9, { mode: "hash_only", label: "Notebook 4, page 12", comparing: "on" }),
    entry("an_4", 30, { mine: false, author_name: "Grace Lee", group_id: "g_plankton", system: "Diatom culture", method: "Cell counter", quantity: "Growth",
      direction: "flat", expected: "Slower growth without light", observed: "Growth did not change", conditions: "Dark for 3 days" }),
  ],
  matches: [match("am_1", {}), match("am_2", { my_entry_id: "an_3", my_entry_label: "Notebook 4, page 12", my_consent: true, theirYes: false, same: ["system", "quantity", "direction"] })],
});
let st = fresh();
export function resetAnomaly(): void { st = fresh(); }

function view(m: MockMatch): AnomalyMatch {
  const { theirYes: _y, theirName: _n, ...out } = m;
  void _y; void _n;
  if (m.status === "introduced" || m.status === "connected") out.introduction = { handle: "h_7f3a", persona: { pen_name: "Curious Heron", badges: [] }, their_logged_on: day(-40).slice(0, 10) };
  if (m.status === "connected") out.person = { user_id: "u_grace", display_name: "Grace Lee", request: "pending" };
  return out;
}

const OPTIONS: AnomalyOptions = { directions: ["up", "down", "appeared", "missing", "flat", "shifted", "unstable", "other"], meaning: false, wait_days: [3, 7],
  max_per_day: 5, signature_version: 1 };
const VOCABULARY = { version: 1, stop: ["the", "a"], generic: [], negation: ["not"], up: ["higher"], down: ["lower"], speed: ["fast"], flat_words: ["unchanged"], sizes: {},
  fractions: {}, numbers: {}, fixed_conditions: [], units: { temperature: { c: [1, 273.15] } }, names: [], attached_ok: ["c"], inverse: [], synonyms: [["zebrafish", "danio rerio"]] };

export function anomalyMock(method: string, path: string, body: unknown, _me?: string): Res {
  void _me;
  if (!path.startsWith("/anomaly/") || path.startsWith("/anomaly/jobs")) return { hit: false };
  const b = (body ?? {}) as Obj;
  if (path === "/anomaly/options") return ok(OPTIONS);
  if (path === "/anomaly/vocabulary") return ok(VOCABULARY);
  if (path === "/anomaly/entries") {
    if (method === "GET") return ok(st.entries);
    const { signature: _s, ...rest } = b as AnomalyInput;
    void _s;
    const e = entry(`an_${st.next++}`, 0, { ...rest, comparing: rest.seek_match === false ? "off" : "waiting" });
    st.entries.unshift(e);
    return ok(e);
  }
  if (path === "/anomaly/matches") return ok(st.matches.map(view));
  const one = /^\/anomaly\/(entries|matches)\/([^/]+)(?:\/([a-z-]+))?$/.exec(path);
  if (!one) return { hit: false };
  if (one[1] === "entries") {
    const e = st.entries.find((x) => x.id === one[2]);
    if (!e) return err(404, "entry not found");
    if (method === "DELETE") {
      st.entries = st.entries.filter((x) => x !== e);
      st.matches = st.matches.filter((m) => m.my_entry_id !== e.id);
      return ok({ ok: true });
    }
    if (method === "PATCH") {
      const { signature: _s, ...rest } = b as AnomalyInput;
      void _s;
      Object.assign(e, rest, { hints: [], updated_at: day(0), comparing: rest.seek_match === false ? "off" : "waiting" });
    }
    return ok(e);
  }
  const m = st.matches.find((x) => x.match_id === one[2]);
  if (!m) return err(404, "match not found");
  if (one[3] === "consent") {
    m.my_consent = Boolean(b.consent);
    m.status = !m.my_consent ? "declined" : m.theirYes ? "introduced" : "pending";
  } else if (one[3] === "share-name") {
    if (m.status !== "introduced") return err(409, "This match has ended.");
    m.my_name_shared = Boolean(b.share);
    if (m.my_name_shared && m.theirName) Object.assign(m, { status: "connected", ends_on: null });
  } else if (one[3] === "end") Object.assign(m, { status: "closed", ends_on: null });
  else if (one[3] === "report") return ok({ ok: true });
  return ok(view(m));
}

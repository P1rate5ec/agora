/** In-memory mock of /v1/pilotmatch: the member makes one tool and runs one lab. Payment is off, like the server while
 * escrow is off; makers see a lab's name only once it accepted. */
type Obj = Record<string, unknown>;
type Res = { hit: boolean; out?: unknown; status?: number; error?: string };
const ok = (out: unknown): Res => ({ hit: true, out });
const err = (status: number, error: string): Res => ({ hit: true, status, error });
const HOUR = 3_600_000;
const at = (h: number) => new Date(Date.now() + h * HOUR).toISOString();
const STATEMENT = "Pilot terms are an agreement between the maker and the lab. This is not legal advice.";
type Pilot = Obj & { id: string; status: string; title: string; labs: Obj[] };
type Inv = Obj & { invite_id: string; status: string; pilot: Obj; checkins: Obj[]; feedback: Obj | null };

const pilot = (o: Obj): Obj => ({ field: "", method: "", requirements: "", time_needed: "", offers: {}, data_terms: { where_data_stays: "", evaluation: "none" }, target_labs: 3,
  window_start: null, window_end: null, statement: STATEMENT, created_at: at(-60), ...o });
const agree = (p: Obj, lab: string): Obj => ({ title: p.title, tool: p.tool_description, requirements: p.requirements, offers: p.offers, data_terms: p.data_terms, time_needed: p.time_needed,
  window: [p.window_start, p.window_end], lab_name: lab, statement: STATEMENT, sha256: "3f79bb7b435b05321651daefd374cdc681dc06faa65e374e38337b88ca046dea", accepted_at: at(-20) });

function seed() {
  const bloom = pilot({ id: "pl_1", status: "open", title: "BloomWatch: bloom alerts from satellite images", tool_description: "Sends an alert when chlorophyll rises faster than the season explains.",
    field: "Ecology", method: "Remote sensing", requirements: "One monitoring site with weekly samples.", time_needed: "About 2 hours a week for 6 weeks",
    offers: { free_access: true, coauthorship: true, payment_minor: 0, support: "A weekly call" }, data_terms: { where_data_stays: "On your own computers. We only see the alert log.", evaluation: "none" }, window_end: at(24 * 40) });
  const segment = pilot({ id: "pl_9", status: "open", title: "CellTrace: cell segmentation in the browser", tool_description: "Outlines cells in microscope images, with no install.", field: "Cell biology", method: "Microscopy",
    requirements: "100 images you may share with us.", time_needed: "3 hours in total", offers: { free_access: true, coauthorship: false, payment_minor: 0, support: "" },
    data_terms: { where_data_stays: "Images are deleted from our server after 30 days.", evaluation: "none" }, window_end: at(24 * 21) });
  const notes = pilot({ id: "pl_8", status: "open", title: "FieldNotes: voice notes for transects", tool_description: "Turns spoken field notes into tidy tables.", field: "Ecology", time_needed: "One field day",
    offers: { free_access: true }, data_terms: { where_data_stays: "On the phone.", evaluation: "none" } });
  return {
    n: 0,
    pilots: [
      { ...bloom, labs: [
        { invite_id: "pi_a", status: "accepted", lab_name: "Coastal Monitoring Lab", escrow_deal_id: null, agreement: agree(bloom, "Coastal Monitoring Lab"), feedback: null,
          checkins: [{ status: "on_track", hours_spent: 2, note: "Installed; first alert came on day three.", at: at(-10) }] },
        { invite_id: "pi_b", status: "invited" },
      ] },
      { ...pilot({ id: "pl_2", status: "draft", title: "TideTable for small estuaries", tool_description: "Tide predictions corrected with a cheap pressure sensor.", field: "Oceanography", offers: { free_access: true }, target_labs: 5 }), labs: [] },
    ] as unknown as Pilot[],
    invites: [
      { invite_id: "pi_1", group_id: "g_bayes", group_name: "Bayesian Methods Reading Group", status: "invited", i_can_answer: true, maker_id: "u_sofia", maker_name: "Sofía Ramírez", created_at: at(-6), pilot: segment, agreement: null, checkins: [], feedback: null },
      { invite_id: "pi_2", group_id: "g_bayes", group_name: "Bayesian Methods Reading Group", status: "accepted", i_can_answer: true, maker_id: "u_kwame", maker_name: "Kwame Mensah", created_at: at(-200), pilot: notes, agreement: agree(notes, "Bayesian Methods Reading Group"),
        checkins: [{ status: "on_track", hours_spent: 3, note: "Works in wind up to 20 km/h.", at: at(-30) }], feedback: null },
    ] as Inv[],
    labs: [{ group_id: "g_bayes", name: "Bayesian Methods Reading Group", enabled: true, monthly_cap: 2 }] as Obj[],
    verdicts: [{ id: "pv_1", title: "TideTable for harbours", field: "Oceanography", outcome: "partly", verdict: "Good within a kilometre of the sensor, not beyond.", lab: "Harbour Observatory", at: at(-300) }] as Obj[],
  };
}
let st = seed();
export function resetPilotmatch(): void { st = seed(); }

const makerView = (p: Pilot) => ({ ...p, counts: Object.fromEntries(["invited", "accepted", "declined", "completed", "expired"].map((s) => [s, p.labs.filter((l) => l.status === s).length])) });

export function pilotmatchMock(method: string, path: string, body: unknown, _me: string, query: Obj = {}): Res {
  if (!path.startsWith("/pilotmatch/")) return { hit: false };
  const b = (body ?? {}) as Obj;
  const [area, id, action] = path.split("/").slice(2).map(decodeURIComponent);
  const page = (rows: unknown[]) => ok(rows.slice(Number(query.offset ?? 0), Number(query.offset ?? 0) + Number(query.limit ?? 50)));
  if (area === "options") return ok({ payment_available: false, evaluations: ["none", "score"] });
  if (area === "verdicts") return page(st.verdicts);
  if (area === "inbox") return page(st.invites.map((i) => ({ ...i, title: i.pilot.title })));
  if (area === "groups") {
    if (!id) return ok(st.labs);
    const lab = st.labs.find((l) => l.group_id === id);
    if (!lab) return err(403, "group admins only");
    if (method === "PUT") Object.assign(lab, { enabled: b.enabled, monthly_cap: b.monthly_cap });
    return ok(lab);
  }
  if (area === "pilots") {
    if (id === "mine") return page(st.pilots.map(makerView));
    if (!id) {
      const p = { ...pilot({ ...b, id: `pl_new${++st.n}`, status: "draft", created_at: at(0) }), labs: [] } as unknown as Pilot;
      st.pilots = [p, ...st.pilots];
      return ok(makerView(p));
    }
    const p = st.pilots.find((x) => x.id === id);
    if (!p) return err(404, "pilot not found");
    if (action === "verdicts") return ok([]);
    if (method === "PUT") {
      if (p.status !== "draft") return err(409, "only a draft can be edited");
      Object.assign(p, b);
    }
    if (action === "open") {
      if (p.status === "draft") p.labs = [{ invite_id: `pi_new${++st.n}`, status: "invited" }];
      p.status = "open";
    }
    if (action === "close") {
      p.status = "closed";
      for (const l of p.labs) if (l.status === "invited") l.status = "expired";
    }
    return ok(makerView(p));
  }
  const inv = area === "invites" ? st.invites.find((i) => i.invite_id === id) : undefined;
  if (!inv) return err(404, "invite not found");
  if (action === "accept" || action === "decline") {
    if (inv.status !== "invited") return err(409, "invite is not open");
    inv.status = action === "accept" ? "accepted" : "declined";
    if (action === "accept") inv.agreement = agree(inv.pilot, String(inv.group_name));
    return ok({ invite_id: id, status: inv.status });
  }
  if (action === "checkins") {
    if (method === "GET") return ok(inv.checkins);
    inv.checkins = [...inv.checkins, { ...b, at: at(0) }];
    return ok({ id: `ck_${++st.n}`, status: b.status });
  }
  if (action === "feedback") {
    if (method === "GET") return ok(inv.feedback);
    if (b.publish_verdict && !b.verdict_text) return err(400, "a verdict text is needed to publish");
    inv.feedback = { ...b, invite_id: id };
    inv.status = "completed";
    return ok(inv.feedback);
  }
  const { checkins: _c, feedback: _f, ...rest } = inv;
  void [_c, _f];
  return ok({ ...rest, escrow_deal_id: null, payment_set_up: null });
}

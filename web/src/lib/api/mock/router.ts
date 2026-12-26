/** In-memory mock of the Agora API + Mastodon timeline. State resets on page reload (or resetMock()). */
import { mockEmptyState } from "./emptystate";
import { config } from "@/lib/config";
import { makeFixtures, type Fixtures } from "./fixtures";
import type { Group } from "../groups";
import { genericMock, resetGeneric } from "./generic";
import { assistsMock, resetAssists } from "./assists";
import { overmyshoulderMock, resetOvermyshoulder } from "./overmyshoulder";
import { notifyprefsMock, resetNotifyprefs } from "./notifyprefs";
import { privacyMock, resetPrivacy } from "./privacy";
import { resetVault, vaultMock } from "./vault";
import { resetVaultBackup, vaultBackupMock } from "./vaultbackup";
import { escrowMock, resetEscrow } from "./escrow";
import { ideaMarketMock, resetIdeaMarket } from "./ideamarket";
import { lookThenPayMock, resetLookThenPay } from "./lookthenpay";
import { resetSettleit, settleitMock } from "./settleit";
import { resetTickles, ticklesMock } from "./tickles";
import { passportMock, resetPassport } from "./passport";
import { resetRulebooks, rulebooksMock } from "./rulebooks";
import { resetSignedSkills, signedskillsMock } from "./signedskills";
import { launchMock } from "./launch";
import { ifwevanishMock, resetIfwevanish } from "./ifwevanish";
import { staffauditMock } from "./staffaudit";
import { resetStaffops, staffopsMock } from "./staffops";
import { resetStaffSafety, staffSafetyMock } from "./staffsafety";
import { resetStaffqueues, staffqueuesMock } from "./staffqueues";
import { resetWorkspaces, workspacesMock } from "./workspaces";
import { ftlabsMock, resetFtlabs } from "./ftlabs";
import { anomalyMock, resetAnomaly } from "./anomaly";
import { FEED_RECONNECT_DETAIL, feedReconnectGate, feedlinkMock, resetFeedlink } from "./feedlink";
import { feedSocialMock, mockCompose, resetFeedSocial } from "./feedsocial";
import { businessMock, resetBusiness } from "./business";
import { manyhandsMock, resetManyhands } from "./manyhands";
import { handoverMock, resetHandover } from "./handover";
import { agentsMock, resetAgents } from "./agents";
import { botsMock, resetBots } from "./bots";
import { resetSurveys, surveysMock } from "./surveys";
import { paymentsMock, resetPayments } from "./payments";
import { resetSecuremsg, securemsgMock, setSecuremsgPeople } from "./securemsg";
import { humanhandMock, resetHumanhand } from "./humanhand";
import { publishingMock, resetPublishing } from "./publishing";
import { houseExamMock, resetHouseExam } from "./houseExam";
import { fieldVerdictMock, resetFieldVerdict } from "./fieldVerdict";
import { blindValidationMock, resetBlindValidation } from "./blindvalidation";
import { outsideTestersMock, resetOutsideTesters } from "./outsidetesters";
import { resetRosetta, rosettaMock } from "./rosetta";
import { makingofMock, resetMakingof } from "./makingof";
import { folkloreMock, resetFolklore } from "./folklore";
import { missingpieceMock, resetMissingpiece } from "./missingpiece";
import { pilotmatchMock, resetPilotmatch } from "./pilotmatch";
import { paperroomsMock, resetPaperrooms } from "./paperrooms";
import { labrefsMock, resetLabrefs } from "./labrefs";
import { grantshelfMock, resetGrantshelf } from "./grantshelf";
import { resetSecondOpinion, secondOpinionMock } from "./secondopinion";
import { datafinderMock, resetDatafinder } from "./datafinder";
import { raceradarMock, resetRaceradar } from "./raceradar";
import { nearmissMock, resetNearmiss } from "./nearmiss";
import { resetTally, tallyMock } from "./tally";
import { coopmodelMock, resetCoopmodel } from "./coopmodel";
import { favorloopsMock, resetFavorloops } from "./favorloops";
import { proamMock, resetProam } from "./proam";
import { neutralgroundMock, resetNeutralground } from "./neutralground";
import { reputationMock, resetReputation } from "./reputation";
import { avatarsMock, resetAvatars } from "./avatars";
import { searchMock } from "./search";
import { userPostsMock } from "./profileposts";
import { questionsMock, resetQuestions } from "./questions";
import { refereeMock, resetReferee } from "./referee";
import { resetScore, scoreMock } from "./score";
import { resetTraveling, travelingMock } from "./traveling";
import { frontdeskMock, resetFrontdesk } from "./frontdesk";
import { coldreadMock, resetColdread } from "./coldread";
import { resetSecurity, securityMock } from "./security";
import { resetSupport, supportMock } from "./support";
import { resetWaitlist, waitlistMock } from "./waitlist";
import { admit, doorCheck, doorMock, resetDoor, withDoor } from "./door";
import { resetSafety, safetyMock } from "./safety";
import { outsideEarMock, resetOutsideEar } from "./outsideear";
import { mockAdmin, mockFeatures, resetFeatures } from "./features";
import { chatMock, resetChat } from "./chat";
import * as ob from "./onboarding";
import { groupsJoinMock, resetGroupsJoin } from "./groupsjoin";
import * as idn from "./identity";
import { ledgerMock, resetLedger } from "./ledger";
import { ipregistryMock, resetIpregistry } from "./ipregistry";
import { cleantitleMock, resetCleantitle } from "./cleantitle";
import { resetSeals, sealsMock } from "./seals";
import { QA_SLOW_MS, emptied, qaApplies, qaState } from "./qaState";

/** The fixture world; `?mock=new` and `?mock=firstday` (see ./onboarding) start as a brand-new member and survive reloads. */
function initDb(): Fixtures {
  if (!ob.newMemberScenario()) return makeFixtures();
  return ob.loadSaved<Fixtures>() ?? (ob.firstDayScenario() ? ob.asFirstDay(makeFixtures()) : ob.asNewMember(makeFixtures()));
}
let db: Fixtures = initDb();
const freshAppeals = () => [
  { id: "ap_1", action_id: "act_9", user_id: "u_lin", text: "The post was a quote from the paper, not an insult.", status: "open", decision_note: "",
    action: "remove_content", reason: "harassment", label: "Post", created_at: new Date(Date.now() - 72_000_000).toISOString(), needs_other: false },
];
let staffAppeals = freshAppeals();
let groupInterviews: { id: string; kind: string; conversation_id: string | null; jitsi_url: string; status: string; group_id: string;
  newcomer_id: string; decision: string | null; other_display_name: null }[] = [];
let savedMock: Fixtures["suggestions"] = [];
let matchChoice = { recognised: true, shown: true };
let handledMock: Record<string, { s: Fixtures["suggestions"][number]; kind: "save" | "skip" }> = {};
export function resetMock(): void {
  db = initDb();
  staffAppeals = freshAppeals();
  groupInterviews = [];
  savedMock = [];
  handledMock = {};
  matchChoice = { recognised: true, shown: true };
  resetGeneric();
  resetAssists();
  resetOvermyshoulder();
  resetFeedSocial();
  resetNotifyprefs();
  resetPrivacy();
  resetVault();
  resetVaultBackup();
  resetEscrow();
  resetIdeaMarket();
  resetLookThenPay();
  resetSettleit();
  resetTickles();
  resetSignedSkills();
  resetPassport();
  resetRulebooks();
  resetStaffops();
  resetStaffSafety();
  resetStaffqueues();
  resetWorkspaces();
  resetFtlabs();
  resetFeedlink();
  resetAnomaly();
  resetBusiness();
  resetManyhands();
  resetHandover();
  resetSurveys();
  resetPublishing();
  resetHouseExam();
  resetFieldVerdict();
  resetBlindValidation();
  resetOutsideTesters();
  resetRosetta();
  resetMakingof();
  resetFolklore();
  resetMissingpiece(); resetPilotmatch();
  resetPaperrooms(); resetLabrefs();
  resetGrantshelf();
  resetSecondOpinion();
  resetDatafinder();
  resetRaceradar();
  resetNearmiss();
  resetTally();
  resetCoopmodel();
  resetFavorloops();
  resetProam();
  resetNeutralground();
  setSecuremsgPeople({ names: (u) => db.profiles[u]?.display_name ?? u, people: (m) => (m === me() ? db.connections : null) });
  resetHumanhand();
  resetPayments();
  resetSecuremsg();
  resetReputation();
  resetAvatars();
  resetSecurity();
  resetSupport();
  resetWaitlist();
  resetDoor();
  resetAgents();
  resetBots();
  resetSafety();
  resetFeatures();
  resetChat();
  resetGroupsJoin();
  resetQuestions();
  resetReferee();
  resetScore();
  resetTraveling();
  resetFrontdesk();
  resetColdread();
  resetOutsideEar();
  resetSeals();
  resetLedger();
  resetIpregistry();
  resetCleantitle();
  idn.resetIdentity();
  resetIfwevanish();
}
export function mockDb(): Fixtures {
  return db;
}

class MockError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

type Handler = (m: string[], body: unknown, query: Record<string, unknown>) => unknown;
const me = () => db.me.user_id;
const onboardingState = () => ob.onboardingState(db);

const routes: [string, RegExp, Handler][] = [
  ["GET", /^\/account\/me$/, () => withDoor(mockAdmin() ? { ...db.me, is_admin: true } : db.me)],
  ["GET", /^\/features$/, () => mockFeatures()],
  ["POST", /^\/account\/confirm-age$/, (_m, body) => {
    const b = (body as { birth_date?: string }).birth_date;
    const d = b ? new Date(`${b}T00:00:00Z`) : null;
    if (!d || Number.isNaN(d.getTime()) || d > new Date()) throw new MockError(400, "enter a real date of birth");
    doorCheck(body as { invite_code?: string; terms_version?: string });
    const now = new Date();
    const age = now.getUTCFullYear() - d.getUTCFullYear()
      - (now.getUTCMonth() * 100 + now.getUTCDate() < d.getUTCMonth() * 100 + d.getUTCDate() ? 1 : 0);
    if (age < config.minAge) throw new MockError(403, "We can't create an Agora account for you right now.");
    db.me = { ...db.me, age_checked: true, adult_confirmed: age >= 18 };
    admit();
    return { age_checked: true, adult_confirmed: age >= 18 };
  }],
  ["POST", /^\/account\/export$/, () => ({ user: db.me, profile: db.profiles[me()], requests: db.requests, exported_at: new Date().toISOString() })],
  ["GET", /^\/profile\/persona$/, () => notFound()],
  ["PUT", /^\/profile\/persona$/, (_m, body) => ({ ...(body as object), enabled: true })],
  ["GET", /^\/profile\/me$/, () => ({ ...db.profiles[me()], onboarding: onboardingState() })],
  ["PATCH", /^\/profile\/me$/, (_m, body) => ({ ...updateMe(body), onboarding: onboardingState() })],
  ["GET", /^\/profile\/onboarding$/, () => onboardingState()],
  ["PUT", /^\/profile\/onboarding$/, (_m, body) => {
    updateMe((body as { data?: object }).data ?? {});
    return onboardingState();
  }],
  ["PUT", /^\/profile\/onboarding\/chapter\/([^/]+)$/, ([c], body) => ob.saveChapter(db, c!, body as { data?: Record<string, unknown> }, updateMe)],
  ["POST", /^\/profile\/onboarding\/finish$/, () => { db.onboarding = { ...db.onboarding, finished: true, deferred: false }; return onboardingState(); }],
  ["POST", /^\/profile\/onboarding\/later$/, () => { db.onboarding = { ...db.onboarding, deferred: true }; return onboardingState(); }],
  ["POST", /^\/profile\/onboarding\/preview$/, (_m, body) => ob.preview(db, (body as { visibility?: Record<string, string> } | undefined)?.visibility)],
  ["GET", /^\/profile\/taxonomy$/, (_m, _b, q) => ({ kind: q.kind, items: ["Ecology", "Mathematics", "Cell biology", "Physics"] })],
  ["GET", /^\/profile\/([^/]+)$/, ([id]) => {
    if (db.blocks.includes(id!)) notFound();
    return db.profiles[id!] ?? notFound();
  }],
  // meet: known kinds, any ref but "nope" (stands for a call the member may not join: same 404 as the API)
  ["GET", /^\/meet\/([^/]+)\/([^/]+)$/, ([kind, ref]) => {
    if (!["interview", "skillswap", "readinggroup", "journalclub"].includes(kind!) || ref === "nope") notFound();
    return { url: `/home?meet=${encodeURIComponent(kind!)}`, room: `agora-mock-${kind}`, signed: false, expires_in_s: 1200, moderator: false, kind };
  }],
  ["GET", /^\/integrations$/, () => ({ sources: ["openalex", "orcid"], connections: [] })],
  ["POST", /^\/integrations\/([^/]+)\/connect$/, ([source]) => ({ source, status: "connected" })],
  ["POST", /^\/integrations\/([^/]+)\/sync$/, ([source]) => ({ source, count: source === "orcid" ? (db.works[me()]?.length ?? 0) : 0 })],
  ["GET", /^\/integrations\/identity\/search$/, (_m, _b, q) => idn.identitySearch(String(q.q ?? ""))],
  ["GET", /^\/integrations\/identity$/, () => idn.identityGet()],
  ["POST", /^\/integrations\/identity\/claim$/, (_m, body) => idn.identityClaim(db, body as Parameters<typeof idn.identityClaim>[1])],
  ["DELETE", /^\/integrations\/identity$/, () => idn.identityRemove(db)],
  ["GET", /^\/integrations\/works$/, () => db.works[me()] ?? []],
  ["GET", /^\/integrations\/verified$/, () => ({ available: Boolean(db.me.orcid), orcid: db.me.orcid ?? null, sources: ["orcid", "openalex"] })],
  ["POST", /^\/integrations\/verified-import$/, (_m, body) => ob.verifiedImport(db, (body as { sources?: string[] }).sources ?? ["orcid"])],
  ["GET", /^\/matching\/suggestions$/, () => ({ items: db.suggestions.filter((s) => !db.blocks.includes(s.user_id)) })],
  ["GET", /^\/matching\/saved$/, () => ({ items: savedMock })],
  ["GET", /^\/matching\/colleagues$/, () => ({ items: [] })],  // network ranker only: empty in the mock, as by default
  ["GET", /^\/matching\/answers$/, () => ({ enabled: false })],  // the matching questions are off by default
  ["GET", /^\/matching\/recognition$/, () => ({ enabled: true, recognised: matchChoice.recognised })],
  ["PUT", /^\/matching\/recognition$/, (_m, b) => {
    matchChoice.recognised = (b as { recognised: boolean }).recognised;
    return { enabled: true, recognised: matchChoice.recognised };
  }],
  ["GET", /^\/matching\/overlap$/, () => ({ enabled: true, shown: matchChoice.shown })],
  ["PUT", /^\/matching\/overlap$/, (_m, b) => {
    matchChoice.shown = (b as { shown: boolean }).shown;
    return { enabled: true, shown: matchChoice.shown };
  }],
  ["GET", /^\/matching\/new-fit$/, () => ({ enabled: false })],  // the notice is not offered by default
  ["GET", /^\/matching\/empty-state$/, (_m, _b, q) => mockEmptyState(q.lang === "fr" ? "fr" : "en", db.suggestions.length > 0,
    Object.values(handledMock).filter((h) => h.kind === "skip").length)],
  ["DELETE", /^\/matching\/skips$/, () => {
    const back = Object.entries(handledMock).filter(([, h]) => h.kind === "skip");
    for (const [id, h] of back) {
      delete handledMock[id];
      if (!db.suggestions.some((x) => x.user_id === id)) db.suggestions = [...db.suggestions, h.s];
    }
    return { ok: true, restored: back.length };
  }],
  ["POST", /^\/matching\/suggestions\/([^/]+)\/(save|skip)$/, ([id, kind]) => {
    const s = db.suggestions.find((x) => x.user_id === id);
    if (s && id) handledMock[id] = { s, kind: kind as "save" | "skip" };
    if (s && kind === "save") savedMock = [s, ...savedMock];
    db.suggestions = db.suggestions.filter((s) => s.user_id !== id);
    return { ok: true };
  }],
  // Undo a save or skip: the person comes back to the suggestions (idempotent, like the server).
  ["DELETE", /^\/matching\/suggestions\/([^/]+)\/(save|skip)$/, ([uid, kind]) => {
    const id = uid ?? "";
    const h = handledMock[id];
    if (kind === "save") savedMock = savedMock.filter((x) => x.user_id !== id);
    if (h && h.kind === kind) {
      delete handledMock[id];
      if (!db.suggestions.some((x) => x.user_id === id)) db.suggestions = [h.s, ...db.suggestions];
    }
    return kind === "save" ? { ok: true, saved: false } : { ok: true, skipped: false };
  }],
  // Like the server: no card for someone the member skipped.
  ["GET", /^\/matching\/collision\/current$/, () => (!db.collision.opted_in ? { opted_in: false, collision: null }
    : handledMock[db.collision.collision?.user_id ?? ""]?.kind === "skip" ? { ...db.collision, collision: null } : db.collision)],
  ["POST", /^\/matching\/collision\/(opt-in|opt-out)$/, ([which]) => {
    db.collision = { ...db.collision, opted_in: which === "opt-in" };
    return { opted_in: db.collision.opted_in };
  }],
  ["GET", /^\/requests\/(incoming|outgoing)$/, ([box], _b, q) => q.folder === "filtered" ? (safetyMock("GET", "/requests/incoming", null, me(), q) as { out: unknown }).out :
    db.requests.filter((r) => (box === "outgoing" ? r.from_user_id === me() : r.to_user_id === me()))],
  ["POST", /^\/requests$/, (_m, body) => {
    const b = body as { to_user_id: string; note: string };
    if (db.blocks.includes(b.to_user_id)) throw new MockError(403, "blocked");
    // The server's waiting period: asking again after a no, or after taking the request back.
    if (db.requests.some((r) => r.from_user_id === me() && r.to_user_id === b.to_user_id && ["declined", "withdrawn"].includes(r.status)))
      throw new MockError(429, "You can ask again on 4 January 2027.");
    const r = { id: `r${db.requests.length + 1}`, from_user_id: me(), to_user_id: b.to_user_id, note: b.note, proposed_time: (b as { proposed_time?: string }).proposed_time ?? null,
      status: "pending", created_at: new Date().toISOString() };
    db.requests = [...db.requests, r];
    return r;
  }],
  ["GET", /^\/requests\/connections$/, (_m, _b, q) => (q.detail ? db.connections.map((id) => ({
    user_id: id, display_name: db.profiles[id]?.display_name ?? id, conversation_id: "dm:12,31,99" })) : db.connections)],
  ["DELETE", /^\/requests\/connections\/([^/]+)$/, ([id]) => { db.connections = db.connections.filter((x) => x !== id); return null; }],
  ["POST", /^\/requests\/([^/]+)\/(accept|decline|withdraw)$/, ([id, action]) => {
    const r = db.requests.find((x) => x.id === id) ?? notFound();
    r.status = action === "accept" ? "accepted" : action === "decline" ? "declined" : "withdrawn";
    if (action === "accept") {
      const other = r.from_user_id === me() ? r.to_user_id : r.from_user_id;
      if (!db.connections.includes(other)) db.connections = [...db.connections, other];
      return { request: r, interview: { id: "iv1", kind: "pair", conversation_id: "dm:12,31,99", jitsi_url: "https://meet.jit.si/agora-demo", status: "open" } };
    }
    return r;
  }],
  ["POST", /^\/moderation\/blocks\/([^/]+)$/, ([id]) => {
    db.blocks = [...db.blocks, id!];
    return { blocked_id: id, created_at: new Date().toISOString() };
  }],
  ["DELETE", /^\/moderation\/blocks\/([^/]+)$/, ([id]) => {
    db.blocks = db.blocks.filter((b) => b !== id);
    return { removed: true };
  }],
  ["GET", /^\/moderation\/blocks$/, () => db.blocks.map((b) => ({ blocked_id: b, created_at: new Date().toISOString() }))],
  ["GET", /^\/moderation\/policy$/, () => ({ minimum_age: 18, summary: ["Agora is for people doing research and study together."], contact_email: "", contact_page: "/contact" })],
  ["POST", /^\/moderation\/reports$/, (_m, body) => ({ id: "rep_new", status: "open", created_at: new Date().toISOString(), resolution: null, ...(body as object) })],
  ["GET", /^\/moderation\/queue$/, () => db.reports.filter((r) => r.status !== "resolved")],
  ["GET", /^\/moderation\/queue\/([^/]+)\/content$/, ([id]) => {
    const r = db.reports.find((x) => x.id === id) ?? notFound();
    return { label: "Post", state: "shown", text: [{ name: "text", text: "Every paper of 2026 for a small fee: write to me." }], author_id: r.target_user_id, author_hidden: false, written_at: r.created_at, pictures: 0, parts: [] };
  }],
  ["POST", /^\/moderation\/queue\/([^/]+)\/part$/, ([id], body) => {
    const r = db.reports.find((x) => x.id === id) ?? notFound();
    return Object.assign(r, { kind: "content", target_id: (body as { target_id: string }).target_id });
  }],
  ["POST", /^\/moderation\/queue\/([^/]+)\/assign$/, ([id]) => {
    const r = db.reports.find((x) => x.id === id) ?? notFound();
    return Object.assign(r, { assigned_to: me() });
  }],
  ["POST", /^\/account\/admin\/users\/([^/]+)\/ban$/, ([id]) => ({ user_id: id, status: "awaiting_second", report_id: "rep_ban" })],
  ["POST", /^\/avatars\/staff\/([^/]+)\/remove-photo$/, ([id]) => ({ user_id: id, removed: true })],
  ["GET", /^\/reputation\/admin\/users\/([^/]+)\/credits$/, () => [
    { id: "cr_1", amount: 5, requested: 5, source_event: "question.answer_accepted", source_id: "p1", reversal: false, reason: "", created_at: new Date(Date.now() - 86_400_000).toISOString() }]],
  ["POST", /^\/reputation\/admin\/credits\/([^/]+)\/reverse$/, ([id], body) => ({ id: `${id}_rev`, amount: -5, requested: -5, source_event: "reversal", source_id: id, reversal: true,
    reason: (body as { reason?: string }).reason ?? "", created_at: new Date().toISOString() })],
  ["POST", /^\/reputation\/admin\/users\/([^/]+)\/review$/, (_m, body) => ({ rank_visibility: "public", under_review: (body as { value: boolean }).value, visibility_levels: [] })],
  ["POST", /^\/profile\/persona\/([^/]+)\/verify-career$/, () => ({ ok: true })],
  ["GET", /^\/moderation\/appeals$/, () => staffAppeals.filter((a) => a.status === "open")],
  ["POST", /^\/moderation\/appeals\/([^/]+)\/decide$/, ([id], body) => {
    const a = staffAppeals.find((x) => x.id === id) ?? notFound();
    const b = body as { overturn: boolean; note?: string };
    a.status = b.overturn ? "overturned" : "upheld";
    a.decision_note = b.note ?? "";
    return a;
  }],
  ["GET", /^\/moderation\/audit$/, () => [
    { id: "au_2", actor_id: "u_mod", action: "report.resolve", subject_type: "report", subject_id: "rep_1", detail: null, created_at: new Date(Date.now() - 3_600_000).toISOString() },
    { id: "au_1", actor_id: "u_mod", action: "report.assign", subject_type: "report", subject_id: "rep_1", detail: null, created_at: new Date(Date.now() - 7_200_000).toISOString() },
  ]],
  ["POST", /^\/moderation\/users\/([^/]+)\/unban$/, ([id]) => ({ user_id: id, status: "awaiting_second", report_id: "rep_unban" })],
  ["POST", /^\/moderation\/queue\/([^/]+)\/resolve$/, ([id], body) => {
    const r = db.reports.find((x) => x.id === id) ?? notFound();
    r.status = "resolved";
    r.resolution = (body as { action: string }).action;
    return r;
  }],
  ["POST", /^\/feed\/groups\/([^/]+)\/share-summary$/, (_m, body) => {
    const text = String((body as { text?: string }).text ?? "").trim();
    if (!text || text.length > 2000) throw new MockError(400, "summary must be 1-2000 characters");
    return { status_id: "st_summary" };
  }],
  ["POST", /^\/feed\/posts\/([^/]+)\/discuss$/, () => ({ group_id: "g_bayes" })],
  ["POST", /^\/feed\/posts$/, (_m, body) => {
    try {
      return mockCompose(db.timeline, body, me(), { user_id: me(), display_name: db.profiles[me()]?.display_name ?? me() });
    } catch (e) {
      throw new MockError((e as { status?: number }).status ?? 500, (e as Error).message);
    }
  }],
  ["GET", /^\/requests\/interviews$/, () => [...(db.requests.some((r) => r.status === "accepted")
    ? [{ id: "iv1", kind: "pair", conversation_id: "dm:12,31,99", jitsi_url: "/meet/interview/iv1", status: "open",
      other_display_name: "Ada Lovelace" }] : []), ...groupInterviews]],
  ["POST", /^\/requests\/group-interviews$/, (_m, body) => {
    const b = body as { group_id: string; newcomer_id: string };
    const open = groupInterviews.find((x) => x.group_id === b.group_id && x.newcomer_id === b.newcomer_id && x.status === "open");
    if (open) return open; // like the API: one open interview per person and group
    const iv = { id: `giv${groupInterviews.length + 1}`, kind: "group", conversation_id: `${900 + groupInterviews.length}`, jitsi_url: `/meet/interview/giv${groupInterviews.length + 1}`,
      status: "open", group_id: b.group_id, newcomer_id: b.newcomer_id, decision: null as string | null, other_display_name: null };
    groupInterviews.push(iv);
    return iv;
  }],
  ["GET", /^\/requests\/group-interviews\/([^/]+)\/ratings$/, () => ({ yes: 2, no: 1 })],
  ["POST", /^\/requests\/group-interviews\/([^/]+)\/decide$/, ([id], body) => {
    const iv = groupInterviews.find((x) => x.id === id) ?? notFound();
    iv.status = "closed";
    iv.decision = (body as { admit: boolean }).admit ? "admitted" : "declined";
    return iv;
  }],
  ["POST", /^\/requests\/interviews\/([^/]+)\/rate$/, () => ({ ok: true })],
  ["GET", /^\/feed\/suggestions$/, () => db.feedSuggestions],
  ["GET", /^\/feed\/users\/([^/]+)\/posts$/, ([uid], _b, q) => userPostsMock(db, uid!, q, me())],
  ["GET", /^\/timelines\/home$/, () => []],
  ["GET", /^\/notifications$/, (_m, _b, q) => {
    const items = q.unread_only ? db.notifications.filter((n) => !n.read) : db.notifications;
    return { items, unread_count: db.notifications.filter((n) => !n.read).length, next_before: null };
  }],
  ["GET", /^\/notifications\/unread-count$/, () => ({ unread_count: db.notifications.filter((n) => !n.read).length })],
  ["POST", /^\/notifications\/read-all$/, () => {
    db.notifications = db.notifications.map((n) => ({ ...n, read: true }));
    return { marked: 1, unread_count: 0 };
  }],
  ["POST", /^\/notifications\/([^/]+)\/read$/, ([id]) => {
    db.notifications = db.notifications.map((n) => (n.id === id ? { ...n, read: true } : n));
    return db.notifications.find((n) => n.id === id) ?? { ok: true };
  }],
  ["GET", /^\/notifications\/preferences$/, () => db.prefs],
  ["PUT", /^\/notifications\/preferences$/, (_m, body) => {
    // Like the API: `clear_quiet` turns quiet hours off (it is a command, not a stored field).
    const { clear_quiet: clear, ...rest } = body as { clear_quiet?: boolean };
    return (db.prefs = { ...db.prefs, ...rest, ...(clear ? { quiet_start: null, quiet_end: null } : {}) });
  }],
  ["GET", /^\/groups$/, () => db.groups],
  ["POST", /^\/groups$/, (_m, body) => {
    const b = body as { name: string; description?: string; ai_policy?: Group["ai_policy"]; member_ids?: string[]; confirm_post?: boolean };
    if (b.ai_policy === "post" && b.confirm_post !== true) throw new MockError(422, "allowing AI posting needs confirm_post=true (it is a separate opt-in)");
    const g: Group = { id: `g_${db.groups.length + 1}`, name: b.name, description: b.description ?? "", kind: "study",
      ai_policy: b.ai_policy ?? "humans_only", status: "open", member_count: 1 + (b.member_ids?.length ?? 0), max_members: 12,
      my_role: "admin", size_note: null, chat_channel_id: String(40 + db.groups.length) };
    db.groups = [...db.groups, g];
    const ref = (uid: string) => ({ user_id: uid, display_name: db.profiles[uid]?.display_name ?? uid });
    db.members = { ...db.members, [g.id]: [{ ...ref(me()), role: "admin" as const }, ...(b.member_ids ?? []).map((uid) => ({ ...ref(uid), role: "member" as const }))] };
    return g;
  }],
  ["GET", /^\/groups\/invites\/mine$/, () => []],
  ["POST", /^\/groups\/invites\/([^/]+)\/(accept|decline)$/, ([, a]) => ({ status: a === "accept" ? "accepted" : "declined" })],
  ["POST", /^\/groups\/([^/]+)\/invites$/, () => ({ status: "pending" })],
  ["POST", /^\/groups\/([^/]+)\/join-requests$/, () => ({ status: "pending" })],
  ["GET", /^\/groups\/([^/]+)\/join-requests$/, () => []],
  ["POST", /^\/groups\/([^/]+)\/join-requests\/([^/]+)\/(approve|decline)$/, () => ({ status: "ok" })],
  ["GET", /^\/groups\/([^/]+)$/, ([id]) => db.groups.find((g) => g.id === id) ?? notFound()],
  ["GET", /^\/groups\/([^/]+)\/members$/, ([id]) => db.members[id!] ?? []],
  ["PUT", /^\/groups\/([^/]+)\/ai-policy$/, ([id], body) => {
    const g = db.groups.find((x) => x.id === id) ?? notFound();
    if (g.my_role !== "admin") throw new MockError(403, "group admins only");
    const b = body as { ai_policy: typeof g.ai_policy; confirm_post?: boolean };
    // Same rule as the API: posting is a separate opt-in.
    if (b.ai_policy === "post" && b.confirm_post !== true) throw new MockError(422, "allowing AI posting needs confirm_post=true (it is a separate opt-in)");
    g.ai_policy = b.ai_policy;
    return g;
  }],
  ["POST", /^\/bots\/([^/]+)\/dm$/, ([id]) => {
    const bot = Object.values(db.bots).flat().find((b) => b.id === id) ?? notFound();
    return { conversation_id: "dm:1,2,3", bot, created: false };
  }],
];

function notFound(): never {
  throw new MockError(404, "Not found");
}

function updateMe(body: unknown) {
  const id = db.me.user_id;
  const cur = db.profiles[id]!;
  const next = { ...cur, ...(body as object) };
  db.profiles[id] = next;
  if ((body as { display_name?: string }).display_name) db.me = { ...db.me, display_name: next.display_name };
  db.profiles[id] = next;
  return next;
}

export async function mockHandle<T>(method: string, path: string, body?: unknown, query?: Record<string, unknown>, boot = false): Promise<T> {
  const { ApiError, reportApiError } = await import("../http");
  // Design QA (?mockState=error|slow|empty, mock mode only; see ./qaState).
  const qa = !boot && qaApplies(method, path) ? qaState() : "off";
  if (qa === "slow") await new Promise((r) => setTimeout(r, QA_SLOW_MS));
  if (qa === "error") {
    const e = new ApiError(503, "Agora is not reachable right now. Try again in a moment.");
    reportApiError(e, method);
    throw e;
  }
  if (qa === "empty") return emptied(await answer<T>(method, path, body, query));
  return answer<T>(method, path, body, query);
}

/** One mock per module, asked in this order; each answers only its own paths (src/lib/__tests__/client-routes.test.ts). */
export const featureMocks = [
  launchMock, staffSafetyMock, staffopsMock, publishingMock, rosettaMock, makingofMock, folkloreMock,
  blindValidationMock, outsideTestersMock, houseExamMock, fieldVerdictMock, refereeMock, scoreMock, travelingMock,
  staffqueuesMock, staffauditMock, notifyprefsMock, privacyMock, vaultMock, vaultBackupMock, escrowMock, feedlinkMock,
  businessMock, surveysMock, missingpieceMock, pilotmatchMock, securemsgMock, reputationMock, avatarsMock,
  supportMock, waitlistMock, securityMock, safetyMock, searchMock, chatMock, questionsMock, frontdeskMock,
  coldreadMock, paperroomsMock, labrefsMock, grantshelfMock, secondOpinionMock, datafinderMock, raceradarMock,
  nearmissMock, tallyMock, coopmodelMock, passportMock, favorloopsMock, proamMock, manyhandsMock, rulebooksMock,
  assistsMock, neutralgroundMock, workspacesMock, ftlabsMock, signedskillsMock, humanhandMock, outsideEarMock,
  overmyshoulderMock, handoverMock, anomalyMock, botsMock, paymentsMock, sealsMock, ledgerMock, ipregistryMock,
  cleantitleMock, ideaMarketMock, lookThenPayMock, settleitMock, ticklesMock,
];

async function answer<T>(method: string, path: string, body?: unknown, query?: Record<string, unknown>): Promise<T> {
  const { ApiError, reportApiError } = await import("../http");
  const rc = feedReconnectGate(method, path);
  if (rc) {
    if (rc.read) return structuredClone(rc.read) as T;
    const d = rc.detail ?? FEED_RECONNECT_DETAIL;
    const e = new ApiError(409, d, d, { detail: d, code: "feed_reconnect", feed_linked: false });
    reportApiError(e, method);
    throw e;
  }
  // Literal group paths (/groups/explore, /groups/links/...) first: the generic /groups/<id> route would take them.
  const gj = groupsJoinMock(method, path, body, me(), query ?? {});
  if (gj.hit) {
    if (gj.status) throw new ApiError(gj.status, gj.error ?? "Error");
    return structuredClone(gj.out) as T;
  }
  for (const [m, re, h] of routes) {
    if (m !== method) continue;
    const match = re.exec(path);
    if (!match) continue;
    try {
      const out = h(match.slice(1).map(decodeURIComponent), body, query ?? {});
      if (method !== "GET") ob.persist(db);
      return structuredClone(out) as T;
    } catch (e) {
      if (e instanceof ApiError) throw e; // already whole (e.g. with a `code` beside the detail)
      if (e instanceof MockError) throw new ApiError(e.status, e.message);
      const status = (e as { status?: unknown }).status;
      if (typeof status === "number") throw new ApiError(status, (e as Error).message);
      throw e;
    }
  }
  const fs = feedSocialMock(db, method, path, body, me(), { user_id: me(), display_name: db.profiles[me()]?.display_name ?? me() }, query ?? {});
  if (fs.hit) {
    if (fs.status) throw new ApiError(fs.status, fs.error ?? "Error");
    return structuredClone(fs.out) as T;
  }
  const dm = doorMock(method, path, body, query ?? {});
  if (dm.hit) return structuredClone(dm.out) as T;
  const iwv = await ifwevanishMock(method, path, body, me(), query ?? {});
  if (iwv.hit) {
    if (iwv.status) throw new ApiError(iwv.status, iwv.error ?? "Error");
    return structuredClone(iwv.out) as T;
  }
  for (const special of featureMocks) {
    const r = await special(method, path, body, me(), query ?? {});
    if (r.hit) {
      if (r.status) throw new ApiError(r.status, r.error ?? "Error", "detail" in r ? r.detail : undefined);
      return structuredClone(r.out) as T;
    }
  }
  const ai = agentsMock(method, path, body, query ?? {}, db.groups);
  if (ai.hit) {
    if (ai.status) throw new ApiError(ai.status, ai.error ?? "Error");
    return structuredClone(ai.out) as T;
  }
  const g = genericMock(method, path, body, me());
  if (g.hit) return structuredClone(g.out) as T;
  throw new ApiError(404, `Mock: no route for ${method} ${path}`);
}

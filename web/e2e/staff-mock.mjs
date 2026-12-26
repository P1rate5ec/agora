// The staff screens in the MOCK walks: their routes (one per tab), and the two browser settings that switch every
// feature with a staff queue on and show the admin parts (web/src/lib/api/mock/features.ts; read in mock mode only).
export const QUEUES = ["business", "surveys", "frontdesk", "folklore", "favorloops", "proam", "payments", "workspaces", "agents", "outsideear",
  "signedskills", "publishing", "ftlabs", "fieldverdict", "raceradar", "escrow"];
export const STAFF_ROUTES = [
  "/moderation?tab=member", ...["accounts", "delivery", "safety", "alarms", "access", "launch"].map((t) => `/operations?tab=${t}`), "/escrow-staff",
  ...QUEUES.slice(0, 14).map((t) => `/feature-queues?tab=${t}`), "/feature-queues?tab=jobs",
];
/** The ones the responsive and accessibility gate walks at every width (one of each kind of staff screen; all of
 * STAFF_ROUTES: AGORA_VIEWPORT_ROUTES). */
export const STAFF_GATES = ["/moderation?tab=member", "/operations?tab=accounts", "/operations?tab=safety", "/escrow-staff",
  "/feature-queues?tab=business", "/feature-queues?tab=workspaces", "/feature-queues?tab=agents"];
/** Call before the first goto. The settings stay in the browser context, so walk these routes last. */
export async function staffOn(page) {
  await page.addInitScript((mods) => {
    try {
      window.localStorage.setItem("agora.mockFeatures", JSON.stringify(Object.fromEntries(mods.map((m) => [m, "ga"]))));
      window.localStorage.setItem("agora.mockAdmin", "1");
    } catch { /* storage off */ }
  }, QUEUES);
}

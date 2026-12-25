// The features that are switched off today, walked in a real browser against a REAL Agora API, worker and Postgres
// (scripts/live_hidden.sh): several members (ada: adult and group admin; bea and dana: group members; cyrus: arbiter;
// oskar: outsider; stella: staff) do each feature's whole flow on the real screens. Money, chat, feed and AI are the
// code's development stand-ins. Every step also fails on a page or console error, an unexpected 4xx/5xx answer or a
// failed request on anybody's screen (web/e2e/hidden/lib.mjs). Exit code = number of failed steps.
//   AGORA_LIVE_WEB_URL, AGORA_LIVE_API_URL, LIVE_HIDDEN_PY, LIVE_HIDDEN_HELPER; LIVE_HIDDEN_ONLY=payments,escrow
import { API, launch, member, must, results, signIn, step, WEB } from "./hidden/lib.mjs";

if (!(WEB && API && process.env.LIVE_HIDDEN_PY && process.env.LIVE_HIDDEN_HELPER)) {
  console.log("SKIP: needs the local stack of scripts/live_hidden.sh");
  process.exit(0);
}
const FEATURES = ["payments", "escrow", "lookthenpay", "ideamarket", "ipregistry", "cleantitle", "seal", "ledger", "settleit", "tickles", "business", "surveys"];
const only = (process.env.LIVE_HIDDEN_ONLY ?? "").split(",").map((x) => x.trim()).filter(Boolean);
const unknown = only.filter((x) => !FEATURES.includes(x));
if (unknown.length) {
  console.log(`unknown feature in LIVE_HIDDEN_ONLY: ${unknown.join(", ")}`);
  process.exit(2);
}

const browser = await launch();
const w = {
  ada: await member(browser, "ada", "Ada Quill"),
  bea: await member(browser, "bea", "Bea Marsh"),
  dana: await member(browser, "dana", "Dana Holt"),
  cyrus: await member(browser, "cyrus", "Cyrus Vale"),
  oskar: await member(browser, "oskar", "Oskar Flint"),
  stella: await member(browser, "stella", "Stella Reyes", "admin,moderator"),
};
const ready = await step("six members sign in, confirm their age and finish onboarding", async () => {
  for (const m of [w.ada, w.bea, w.dana, w.cyrus, w.oskar, w.stella]) await signIn(m);
}) && await step("setup: ada connects with bea and dana; both join ada's group", async () => {
  w.group = await must(w.ada, "POST", "/groups", { name: "Quill soil lab" });
  for (const m of [w.bea, w.dana]) {
    const r = await must(m, "POST", "/requests", { to_user_id: w.ada.id, note: "Hello Ada, shall we work together on soils?" });
    await must(w.ada, "POST", `/requests/${r.id}/accept`, {});
    const j = await must(m, "POST", `/groups/${w.group.id}/join-requests`, {});
    await must(w.ada, "POST", `/groups/${w.group.id}/join-requests/${j.id}/approve`, {});
  }
});
if (ready) {
  for (const f of FEATURES.filter((x) => !only.length || only.includes(x))) {
    console.log(`\n-- ${f}`);
    await (await import(`./hidden/${f}.mjs`)).default(w);
  }
}
await browser.close();
const failed = results.filter((r) => !r.ok && !r.skipped), skipped = results.filter((r) => r.skipped);
console.log(`\n${results.length - failed.length - skipped.length}/${results.length - skipped.length} passed, ${skipped.length} skipped`);
for (const r of skipped) console.log(`  SKIP ${r.name}: ${r.why[0]}`);
for (const r of failed) console.log(`  FAIL ${r.name}: ${r.why[0]}`);
process.exit(Math.min(failed.length, 100));

// Launch walk, part 2: Discover, connect requests with a note, accept, decline, withdraw, the waiting period, two people
// (or one person in two tabs) answering at once, and the private chat of a new connection.
import { API, at, check, expectStatus, job, must, noOverflow, open, press, sees, settle, sheet, sql, step, tab, toast } from "./lib.mjs";

export const NOTE = "Your drought work fits my root data. Shall we compare? 🌱\nשלום";
const card = (m, p) => m.page.locator("article.dc-card").filter({ hasText: p.name });
const request = (m, p) => m.page.locator("article.rq-card").filter({ hasText: p.name });

/** The connect form on someone's profile. */
export async function ask(m, p, note) {
  await open(m, `/profile/${p.uid}`);
  await press(m, "Connect");
  if (note !== undefined) await m.page.locator(`#note-${p.uid}`).fill(note);
  await press(m, "Send request", sheet(m));
}
async function requestsPage(m, name) {
  await open(m, "/requests");
  if (name) await tab(m, name);
}

export async function people(w) {
  const { ada, bea, cyr, dana, eli } = w;
  await step("Discover: suggestions with a reason, skip and undo, save", async () => {
    await job("matching.reindex_stale");
    await open(ada, "/discover");
    for (const p of [bea, cyr, dana, eli]) await card(ada, p).waitFor();
    await sees(ada, /Why you match/, card(ada, dana));
    await press(ada, "Skip", card(ada, dana));
    await toast(ada, `Skipped ${dana.name}`);
    await press(ada, "Undo");
    await card(ada, dana).waitFor();
    await press(ada, "Save", card(ada, eli));
    await toast(ada, `Saved ${eli.name}`);
    await ada.page.getByRole("button", { name: "Saved for later, 1" }).waitFor();
    await settle(ada);
    await open(bea, "/discover");
    await noOverflow(bea);
  });

  await step("a connect request that fails keeps the note; the second try arrives once", async () => {
    await ada.page.route(`${API}/v1/requests`, (r) => (r.request().method() === "POST" ? r.fulfill({ status: 503, contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: "{}" }) : r.continue()));
    expectStatus(ada, 503, "/requests");
    await press(ada, "Connect", card(ada, bea));
    await ada.page.locator(`#note-${bea.uid}`).fill(NOTE);
    await press(ada, "Send request", sheet(ada));
    await toast(ada, "Agora had a problem on its side");
    await ada.page.unroute(`${API}/v1/requests`);
    await card(ada, bea).waitFor();
    await press(ada, "Connect", card(ada, bea));
    check((await ada.page.locator(`#note-${bea.uid}`).inputValue()) === NOTE, "the note is lost after a failed send");
    await sheet(ada).getByRole("button", { name: "Send request" }).dblclick();
    await toast(ada, `Request sent to ${bea.name}`);
    const sent = await must(ada, "GET", "/requests/outgoing");
    check(sent.length === 1 && sent[0].note === NOTE, `${sent.length} requests went out`);
  });

  await step("accept on the phone with a double tap; the same request in a second tab is answered calmly", async () => {
    await requestsPage(bea);
    await sees(bea, /Your drought work fits my root data/);
    await noOverflow(bea);
    const second = await bea.context.newPage();
    const other = { ...bea, page: second };
    await second.goto(bea.page.url());
    await atSso(other);
    await request(other, ada).getByRole("button", { name: "Decline" }).waitFor();
    await request(bea, ada).getByRole("button", { name: "Accept" }).dblclick();
    await toast(bea, `You and ${ada.name} are connected`);
    expectStatus(bea, 409, "/decline");
    await request(other, ada).getByRole("button", { name: "Decline" }).click();
    await toast(other, `Declined ${ada.name}`);
    await second.waitForTimeout(6500);  // the time Undo leaves
    await toast(other, "This request was already answered or withdrawn.");
    await second.close();
    check((await must(bea, "GET", "/requests/connections")).length === 1, "not exactly one connection");
    await requestsPage(ada, "Connections");
    await sees(ada, bea.name);
  });

  await step("message: the private chat of the new connection opens for both", async () => {
    await press(ada, `Message ${bea.name}`, ada.page, "link");
    await ada.page.waitForURL(/\/chats\?c=/);
    const url = await openChat(ada, () => ada.page.getByRole("link", { name: `Open conversation: ${bea.name}` }).click());
    check(/#narrow\/dm\//.test(url), `the private chat opened at ${url}`);
    await requestsPage(bea, "Connections");
    await bea.page.getByRole("link", { name: `Message ${ada.name}` }).waitFor();
  });

  await step("decline with undo, then for good; asking again waits, says until when, and keeps the note", async () => {
    await ask(ada, cyr, "Hello from Toronto");
    await toast(ada, `Request sent to ${cyr.name}`);
    await requestsPage(cyr);
    await press(cyr, "Decline", request(cyr, ada));
    await press(cyr, "Undo");
    await press(cyr, "Decline", request(cyr, ada));
    await open(cyr, "/home");  // leaving the page must not lose the answer
    for (let i = 0; (await must(ada, "GET", "/requests/outgoing")).length && i < 30; i++) await cyr.page.waitForTimeout(300);
    check((await must(ada, "GET", "/requests/outgoing")).length === 0, "the decline never arrived");
    expectStatus(ada, 429, "/requests");
    await ask(ada, cyr, "One more try");
    await sees(ada, /You asked .* not long ago\. You can ask again on \d+ \w+ \d{4}\./);
    await press(ada, "Connect");
    check((await ada.page.locator(`#note-${cyr.uid}`).inputValue()) === "One more try", "the refused note is lost");
    await ada.page.keyboard.press("Escape");
    await sql(`UPDATE requests_requests SET responded_at = responded_at - interval '31 days', created_at = created_at - interval '31 days' WHERE status = 'declined'`);
    await ask(ada, cyr);
    await toast(ada, `Request sent to ${cyr.name}`);
    await requestsPage(cyr);
    await press(cyr, "Accept", request(cyr, ada));
    await toast(cyr, `You and ${ada.name} are connected`);
  });

  await step("withdraw a request; the waiting period holds for that too", async () => {
    await ask(ada, dana, "");
    await toast(ada, "Request sent");
    await requestsPage(ada, "Sent");
    await press(ada, "Withdraw", request(ada, dana));
    await open(ada, "/home");
    for (let i = 0; (await must(ada, "GET", "/requests/outgoing")).length && i < 30; i++) await ada.page.waitForTimeout(300);
    expectStatus(ada, 429, "/requests");
    await ask(ada, dana, "Again");
    await sees(ada, /You can ask again on/);
    await requestsPage(dana);
    await sees(dana, "No requests waiting");
  });

  await step("two people ask each other at the same moment: one request, and the other is told", async () => {
    for (const [m, p] of [[dana, eli], [eli, dana]]) {
      await open(m, `/profile/${p.uid}`);
      await press(m, "Connect");
      expectStatus(m, 409, "/requests");
    }
    await Promise.all([dana, eli].map((m) => press(m, "Send request", sheet(m))));
    await Promise.all([dana, eli].map((m) => m.page.getByText(/^Request sent to|is already waiting for an answer\.$/).first().waitFor()));
    const [d, e] = [await must(dana, "GET", "/requests/outgoing"), await must(eli, "GET", "/requests/outgoing")];
    check(d.length + e.length === 1, `${d.length + e.length} requests between two people`);
    const to = d.length ? eli : dana, from = d.length ? dana : eli;
    await requestsPage(to);
    await press(to, "Accept", request(to, from));
    await toast(to, "are connected");
  });

  await step("Eli and Ada connect", async () => {
    await ask(eli, ada, "Hi Ada");
    await toast(eli, "Request sent");
    await requestsPage(ada);
    await press(ada, "Accept", request(ada, eli));
    await toast(ada, "are connected");
  });
}

/** A second tab is signed out until it is signed in: the sign-in server knows the person already. */
export async function atSso(m) {
  const { page } = m;
  await page.waitForLoadState();
  const button = page.getByRole("button", { name: /^Sign in/ });
  if (await button.first().waitFor({ timeout: 4000 }).then(() => true, () => false)) await button.first().click();
  await page.waitForURL((u) => !/^\/(signin|auth)/.test(u.pathname));
}
/** Chat is its own page of the chat server: whatever opens it, the member's browser ends up there (here or in a new tab). */
export async function openChat(m, act) {
  const popup = m.context.waitForEvent("page", { timeout: 8000 }).catch(() => null);
  const here = m.page.waitForURL((u) => u.pathname.startsWith("/chat") && !u.pathname.startsWith("/chats"), { timeout: 8000 }).then(() => m.page, () => null);
  await act();
  const page = await Promise.race([popup.then((p) => p ?? here), here.then((p) => p ?? popup)]);
  check(page, `${m.key}: the chat did not open (${at(m)})`);
  await page.waitForLoadState();
  const url = page.url();
  if (page !== m.page) await page.close();
  return url;
}

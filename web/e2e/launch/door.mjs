// Launch walk, part 1: waitlist, invites, sign-up, the age step, onboarding with and without papers, the first Home.
import { PHONE, WEB, as, atSignIn, at, check, choose, confirm, expectStatus, job, mailTo, must, noOverflow, open, person, press, sees, settle, shot, sql, step, toast, walk } from "./lib.mjs";

export const REASON = "Launch walk: letting the first people in";

export async function chips(m, id, ...words) {
  for (const x of words) {
    await m.page.locator(`#${id}`).fill(x);
    await m.page.locator(`#${id}`).press("Enter");
  }
}
/** Date of birth and the Terms, on the step after sign-in. */
export async function ageStep(m, born = "1990-04-12") {
  await m.page.locator("#birth-date").fill(born);
  const terms = m.page.locator(".door-terms input");
  if (await terms.count()) await terms.check();
  await press(m, "Continue");
}
/** An invite link opened in a browser that never saw Agora, a new account, the age step: ends in onboarding. */
export async function joinWith(m, link) {
  m.used = true;
  await m.page.goto(link);
  await sees(m, "You are invited");
  await joinAt(m);
  await sees(m, "Your invite is ready.");
  await ageStep(m);
  await m.page.waitForURL(/\/onboarding/);
}
const next = async (m, heading) => {
  await press(m, "Save and continue");
  await m.page.getByRole("heading", { level: 1, name: heading }).waitFor();
};
/** Without papers: the three parts, by hand. */
export async function onboard(m, { fields, methods, topics, bio, question }) {
  await m.page.locator("#ob-name").waitFor();
  check((await m.page.locator("#ob-name").inputValue()) === m.name, `${m.key}: the name from sign-up is not filled in`);
  await m.page.locator("#ob-bio").fill(bio);
  await chips(m, "fields", ...fields);
  await chips(m, "methods", ...methods);
  await chips(m, "topics", ...topics);
  await next(m, "What you are looking for");
  await m.page.locator(".pe-goal input").first().check();
  await chips(m, "questions", question);
  await next(m, "Privacy and papers");
  await press(m, "Finish");
  await m.page.waitForURL((u) => u.pathname !== "/onboarding");
  await settle(m);
}

export async function door(w, browser) {
  const m = w.ada = await person(browser, "ada", "Ada Quill");
  await step("waitlist: join with a double click, one e-mail, confirm once and twice", async () => {
    await open(m, "/");
    const form = m.page.locator("form.waitlist-form"), submit = form.locator("button[type=submit]");
    await submit.click();
    await sees(m, "Enter your e-mail address.");
    await m.page.locator("#wl-email").fill(m.email);
    await choose(m, m.page.locator("#wl-field"), /Biochem/);
    await m.page.locator("#wl-consent").check();
    await submit.dblclick();
    await sees(m, "Check your inbox");
    await job("waitlist.send_confirmations");
    const link = /https?:\/\/\S*confirm\S*/.exec((await mailTo(m.email)).text)?.[0];
    for (let i = 0; i < 2; i++) {
      await m.page.goto("about:blank");
      await m.page.goto(link);
      await press(m, "Confirm my place");
      await sees(m, /^You are on the waitlist/);
    }
    check((await walk(`mail?to=${m.email}`)).length === 1, "more than one e-mail for one sign-up");
  });

  await step("staff: sign in, invite from the waitlist, make links, withdraw one", async () => {
    const s = w.stella = await person(browser, "stella", "Stella Reyes");
    await walk("staff", { email: s.email });
    await open(s, "/signin");
    await press(s, /^Sign in/);
    await atSignIn(s);
    await press(s, "Continue");
    await sees(s, "Enter your date of birth.");
    await s.page.locator("#birth-date").fill("1980-02-29");
    await press(s, "Continue");
    await sees(s, "Tick the box to accept the Terms and the Privacy policy.");
    await ageStep(s, "1980-02-29");
    await s.page.waitForURL(/\/onboarding/);
    await s.page.locator("#ob-name").waitFor();
    await press(s, "I'll finish this later");
    await s.page.waitForURL((u) => u.pathname !== "/onboarding");
    await open(s, "/waitlist-staff");
    await s.page.locator("#iv-batch-reason").fill(REASON);
    await press(s, "See who gets one");
    await press(s, "Invite 1 person");
    await sees(s, /will get an invite e-mail in the next few minutes/);
    w.links = [];
    const box = s.page.locator("#iv-link");
    for (let i = 0; i < 7; i++) {
      await s.page.locator("#iv-one-reason").fill(REASON);
      await press(s, "Make a link instead");
      await s.page.waitForFunction((last) => { const v = document.querySelector("#iv-link")?.value; return v && v !== last; }, w.links.at(-1) ?? "");
      w.links.push(await box.inputValue());
      await settle(s);
    }
    await press(s, "Copy link");
    await sees(s, "Copied.");
    const newest = s.page.getByRole("list", { name: "Invites" }).getByRole("listitem").filter({ hasText: "Hand-over link" }).first();
    await confirm(s, "Withdraw", "Yes, withdraw", undefined, newest);
    await sees(s, "Withdrawn");
    // one more that ran out by itself
    await sql(`UPDATE waitlist_invites SET expires_at = now() - interval '1 day' WHERE entry_id IS NULL AND revoked_at IS NULL AND created_at = (SELECT max(created_at) FROM waitlist_invites WHERE entry_id IS NULL AND revoked_at IS NULL)`);
    w.dead = w.links.splice(5, 2);
  });

  await step("invite links that ran out, were withdrawn or are not links say so and offer a way on", async () => {
    // one after the other in one tab: only the #fragment changes, and the page must still look at the new code
    await m.page.goto(w.links[4]);
    await sees(m, "You are invited");
    for (const link of [...w.dead, `${WEB}/invite#code=AGORA-22222-22222-22222-22222`, `${WEB}/invite#code=hello`]) {
      await m.page.goto(link);
      await m.page.getByRole("heading", { name: "This invite does not work" }).waitFor();
      await m.page.getByRole("main").getByRole("link", { name: "Join the waitlist" }).waitFor();
    }
  });

  await step("sign-up from the invite e-mail; Back after sign-in is not an error; a short profile survives a reload", async () => {
    await job("waitlist.send_invites");
    const link = /https?:\/\/\S*invite\S*/.exec((await mailTo(m.email, /invite/i)).text)?.[0];
    await joinWith(m, link);
    await m.page.locator("#ob-name").waitFor();
    await settle(m);
    await m.page.goBack();
    await m.page.waitForURL(/\/onboarding/);
    await m.page.locator("#ob-bio").fill(ADA.bio);
    await m.page.locator("#topics").fill("Soil fungi");
    await m.page.waitForTimeout(400);
    await m.page.reload();
    await m.page.locator("#ob-name").waitFor();
    check((await m.page.locator("#ob-bio").inputValue()) === ADA.bio, "the text typed before the reload is gone");
    await chips(m, "fields", ...ADA.fields);
    await chips(m, "methods", ...ADA.methods);
    await m.page.locator("#topics").fill("Soil fungi");  // left without pressing Enter: still counts
    await m.page.getByRole("button", { name: "Save and continue" }).dblclick();
    await m.page.getByRole("heading", { level: 1, name: "What you are looking for" }).waitFor();
    await m.page.locator(".pe-goal input").first().check();
    await chips(m, "questions", ADA.question);
    await press(m, "Save and continue");
    await m.page.getByRole("heading", { level: 1, name: "Privacy and papers" }).waitFor();
    const saved = await must(m, "GET", "/profile/me");
    check(JSON.stringify(saved).includes("Soil fungi"), "a topic typed without Enter was lost");
  });

  await step("onboarding with papers: import by name, refuse the feed connection, then finish", async () => {
    const box = m.page.getByRole("region", { name: "Import your papers" });
    await box.getByRole("radio", { name: /name/i }).or(box.getByRole("button", { name: /By name/ })).first().click();
    await box.getByLabel("Your name").fill("Ada Quill");
    await press(m, "Search", box);
    await press(m, /This is me/, box);
    await sees(m, /A5000000001/);
    await settle(m);
    await press(m, "Connect your feed");
    await m.page.getByText("Deny").click();
    await sees(m, "You chose not to connect your feed. You can connect any time.");
    check(at(m) === "/onboarding", `ended on ${at(m)} after refusing`);
    await press(m, "Finish");
    await m.page.waitForURL((u) => u.pathname !== "/onboarding");
    await settle(m);
    await shot(m, "after-onboarding");
  });

  await step("the first Home: connect the feed from there and come back to it", async () => {
    await open(m, "/home");
    await press(m, "Connect your feed");
    await m.page.getByText("Allow", { exact: true }).click();
    await toast(m, "Your feed is connected");
    check(at(m) === "/home", `ended on ${at(m)}`);
    await m.page.locator(".cmp-text").first().waitFor();
  });

  await step("under 18: refused, and another date does not help", async () => {
    const k = w.kid = await person(browser, "kid", "Kim Young");
    k.used = true;
    await k.page.goto(w.links[0]);
    await joinAt(k);
    expectStatus(k, 403, "/account");
    await ageStep(k, "2012-01-01");
    await k.page.locator(".entry-panel").getByText(/cannot|can't|not able|18/i).first().waitFor();
    await k.page.reload();
    await k.page.locator(".entry-panel").first().waitFor();
    await settle(k);
    const r = await as(k, "GET", "/profile/me");
    check(r.status === 403, `someone refused can still use the API: ${r.status}`);
    await k.context.close();
  });

  await step("four more members, on desktop and phone, in other time zones and scripts, without papers", async () => {
    const people = [["bea", "Bea Tanaka", 1, { ...PHONE, timezoneId: "Asia/Tokyo" }], ["cyr", "سيرين حداد", 2, { timezoneId: "Pacific/Auckland" }],
      ["dana", "Dana O’Neil 🌿", 3, { ...PHONE, timezoneId: "America/St_Johns" }], ["eli", "Eli Marsh", 4, {}]];
    await Promise.all(people.map(async ([key, name, i, options]) => {
      const p = w[key] = await person(browser, key, name, options);
      await joinWith(p, w.links[i]);
      if (p.phone) await noOverflow(p, "/onboarding");
      await onboard(p, { ...ADA, bio: `${name}: soils, water and roots.`, question: `What does ${key} still not know about roots?` });
      await linkFeed(p);
      p.uid = (await must(p, "GET", "/account/me")).user_id;
    }));
    for (const p of [m, w.stella]) p.uid = (await must(p, "GET", "/account/me")).user_id;
  });

  await step("an invite works once", async () => {
    await w.dana.page.goto("about:blank");
    const x = await person(browser, "late", "Lee Late");
    x.used = true;
    await x.page.goto(w.links[1]);
    await x.page.getByRole("heading", { name: "This invite does not work" }).waitFor();
    await x.context.close();
  });
}

export const ADA = { bio: "I study how fungal networks in soil respond to drought. 🌱", fields: ["Ecology"], methods: ["Network analysis"], topics: ["Soil fungi"],
  question: "When does a fungal network stop carrying water?" };

async function joinAt(m) {
  await m.page.getByRole("link", { name: "Join Agora" }).click();
  await press(m, /^Sign in/);
  await atSignIn(m, "register");
}
/** The feed connected from Home. */
export async function linkFeed(m) {
  await open(m, "/home");
  await press(m, "Connect your feed");
  await m.page.getByText("Allow", { exact: true }).click();
  await m.page.waitForURL((u) => u.pathname === "/home");
  await m.page.locator(".cmp-text, .home-fab").filter({ visible: true }).first().waitFor();
  await settle(m);
}

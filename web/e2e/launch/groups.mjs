// Launch walk, part 3: create a group, invite links (single use, revoked, expired, full), joining, roles, removing and
// banning, leaving, the last admin, the last person, the directory, and opening the group's chat.
import { at, check, expectStatus, must, noOverflow, open, press, sees, settle, sheet, sql, step, toast, walk } from "./lib.mjs";
import { openChat } from "./people.mjs";

export const NAME = "Roots & water 🌿 قراءة";
const manage = (w) => `/chats/${w.group}/manage`;

export async function newGroup(m, name, picks = []) {
  await open(m, "/chats");
  await press(m, "New group");
  await m.page.locator("#ng-name").fill(name);
  await m.page.locator("#ng-desc").fill("We compare notes on roots.");
  await press(m, "Next", sheet(m));
  for (const p of picks) await sheet(m).getByRole("checkbox", { name: p.name }).check();
  await sheet(m).getByRole("button", { name: "Create group" }).dblclick();
  await m.page.waitForURL(/\/chats\/[0-9a-f]{8,}/);
  await m.page.getByRole("heading", { level: 1, name }).waitFor();
  await settle(m);
  return at(m).split("/")[2];
}
/** An invite link made on the manage page; returns its address. */
async function newLink(m, w, uses) {
  await open(m, `${manage(w)}?open=links`);
  if (uses) {
    const combo = sheet(m).getByRole("combobox", { name: "Uses" });
    await combo.click();
    await m.page.getByRole("option", { name: uses }).click();
  }
  const before = await sheet(m).locator(".glink-url code").count();
  await press(m, "Create link", sheet(m));
  await m.page.waitForFunction((n) => document.querySelectorAll(".glink-url code").length > n, before);
  const all = await must(m, "GET", `/groups/${w.group}/links`);
  const newest = all.sort((a, b) => (a.created_at < b.created_at ? 1 : -1))[0];
  return new URL(newest.path, m.page.url()).href;
}
async function member(m, w, p, ...presses) {
  await open(m, `${manage(w)}?open=members`);
  await press(m, `Actions for ${p.name}`);
  for (const x of presses) await press(m, x, sheet(m));
}
const roles = async (m, w) => Object.fromEntries((await must(m, "GET", `/groups/${w.group}/members`)).map((x) => [x.display_name, x.role]));

export async function groups(w) {
  const { ada, bea, cyr, dana, eli } = w;
  await step("create a group with a double click and one connection: one group, and she is told", async () => {
    w.group = await newGroup(ada, NAME, [bea]);
    const mine = (await must(ada, "GET", "/groups")).filter((g) => g.name === NAME);
    check(mine.length === 1, `${mine.length} groups were made`);
    await open(bea, "/chats");
    await sees(bea, NAME);
    await noOverflow(bea);
  });

  await step("open the group's chat", async () => {
    await open(ada, `/chats/${w.group}`);
    const url = await openChat(ada, () => ada.page.getByRole("link", { name: /^Open chat/ }).click());
    const g = await must(ada, "GET", `/groups/${w.group}`);
    check(url.includes(encodeURIComponent(g.chat_channel_id)), `the chat opened somewhere else: ${url}`);
    check((await walk(`chat?name=${encodeURIComponent(g.chat_channel_id)}`)).members.length >= 2, "not everybody is in the chat");
  });

  await step("a single-use link: join with a double click; the next person reads that it was used", async () => {
    const link = await newLink(ada, w);
    await open(cyr, new URL(link).pathname);
    await cyr.page.getByRole("button", { name: `Join ${NAME}` }).dblclick();
    await sees(cyr, "Member");
    await cyr.page.reload();
    await sees(cyr, "Member");
    await open(dana, new URL(link).pathname);
    await sees(dana, "This invite link has already been used. Ask the person who sent it for a new one.");
    await noOverflow(dana);
  });

  await step("two people join with the last place of a link at once: one gets in, the other is told why", async () => {
    const link = new URL(await newLink(ada, w)).pathname;
    for (const m of [dana, eli]) { await open(m, link); expectStatus(m, 409, "/accept"); }
    await Promise.all([dana, eli].map((m) => press(m, `Join ${NAME}`)));
    await Promise.all([dana, eli].map((m) => m.page.getByText(/^Member$|invite link/).first().waitFor()));
    const names = Object.keys(await roles(ada, w));
    check([dana, eli].filter((m) => names.includes(m.name)).length === 1, `members now: ${names}`);
    w.inGroup = names.includes(dana.name) ? dana : eli;
    w.outside = w.inGroup === dana ? eli : dana;
  });

  await step("links that were revoked or ran out say so", async () => {
    const revoked = new URL(await newLink(ada, w, "Up to 5 people")).pathname;
    await press(ada, /^Revoke invite link/, sheet(ada));
    await sees(ada, "Link revoked. It no longer works.");
    await open(w.outside, revoked);
    await sees(w.outside, "This invite link was turned off by a group admin. Ask for a new one.");
    await newLink(ada, w, "Up to 5 people");
    await sql(`UPDATE groups_invite_links SET expires_at = now() - interval '1 minute' WHERE revoked_at IS NULL AND uses < max_uses`);
    const old = (await must(ada, "GET", `/groups/${w.group}/links`)).find((l) => l.status === "expired").path;  // the address holds the date
    await open(w.outside, old);
    await sees(w.outside, "This invite link has expired. Ask the person who sent it for a new one.");
  });

  await step("a full group: the link says so and nobody gets in", async () => {
    const link = new URL(await newLink(ada, w, "Up to 5 people")).pathname;
    await sql(`UPDATE groups SET meta = jsonb_set(meta::jsonb, '{max_members}', '4') WHERE id = '${w.group}'`);
    await open(w.outside, link);
    expectStatus(w.outside, 409, "/accept");
    await press(w.outside, `Join ${NAME}`);
    await sees(w.outside, /full/i);
    await sql(`UPDATE groups SET meta = jsonb_set(meta::jsonb, '{max_members}', '12') WHERE id = '${w.group}'`);
    await press(w.outside, `Join ${NAME}`);
    await sees(w.outside, "Member");
  });

  await step("roles: the only admin cannot leave, makes another admin, takes it back", async () => {
    await open(ada, `/chats/${w.group}`);
    await press(ada, "More for this group");
    await press(ada, "Leave group", sheet(ada));
    expectStatus(ada, 409, "/leave");
    await press(ada, "Leave group", sheet(ada));
    await sees(ada, /only admin/i);
    await press(ada, "Stay", sheet(ada));
    await member(ada, w, bea, "Make admin", "Make admin");
    await toast(ada, `${bea.name} is now an admin.`);
    check((await roles(ada, w))[bea.name] === "admin", "the role did not change");
    await member(ada, w, bea, "Remove as admin", "Remove as admin");
    await toast(ada, `${bea.name} is no longer an admin.`);
    await open(bea, manage(w));
    await sees(bea, "Only group admins can manage this group");
  });

  await step("remove one member while they leave in another browser; ban another; both read why they are out", async () => {
    await open(cyr, `/chats/${w.group}`);
    await member(ada, w, cyr, "Remove from group");
    await press(cyr, "More for this group");
    await press(cyr, "Leave group", sheet(cyr));
    await press(cyr, "Leave group", sheet(cyr));
    await toast(cyr, `You left ${NAME}`);
    expectStatus(ada, 404, "/members");
    await press(ada, "Remove", sheet(ada));
    await sees(ada, "This person is no longer in the group.");
    await member(ada, w, w.inGroup, "Ban from group", "Ban");
    await toast(ada, `${w.inGroup.name} is banned and cannot rejoin.`);
    expectStatus(w.inGroup, 403, `/groups/${w.group}`);
    expectStatus(w.inGroup, 404, `/groups/${w.group}`);
    await w.inGroup.page.goto(ada.page.url().replace(/\/manage.*/, ""));
    await sees(w.inGroup, /Could not open this group/);
    const link = new URL(await newLink(ada, w, "Up to 5 people")).pathname;
    await open(w.inGroup, link);
    await sees(w.inGroup, "You cannot join this group.");
  });

  await step("a public group: found in the directory, asked for, approved", async () => {
    await open(ada, `${manage(w)}?open=privacy`);
    await sheet(ada).getByRole("radio", { name: /^Public/ }).click();
    await sees(ada, "The group is now listed in the public directory.");
    await open(cyr, "/groups/explore");
    await press(cyr, `Ask to join ${NAME}`);
    await settle(cyr);
    await cyr.page.reload();
    await sees(cyr, NAME);
    check(await cyr.page.getByRole("button", { name: `Ask to join ${NAME}` }).count() === 0, "asking twice is offered");
    await open(ada, `${manage(w)}?open=requests`);
    await press(ada, /^(Approve|Accept|Let in)/, sheet(ada));
    await settle(ada);
    check(cyr.name in (await roles(ada, w)), "the approved person is not a member");
  });

  await step("the last person out: the group closes and its page and links end", async () => {
    const small = await newGroup(eli, "Two weeks only");
    const l = (await must(eli, "POST", `/groups/${small}/links`, { max_uses: 5, expires_in_hours: 24 })).path;
    await open(eli, `/chats/${small}`);
    await press(eli, "More for this group");
    await press(eli, "Leave group", sheet(eli));
    await press(eli, "Leave group", sheet(eli));
    await toast(eli, "You left Two weeks only");
    await open(dana, l);
    await sees(dana, "This invite link does not work");
  });
}


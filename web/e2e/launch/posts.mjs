// Launch walk, part 4: posts with a photo, a content warning and every kind of text; reply, like, repost, save, audience,
// delete, a failing send, a draft over a reload, and what other people see of all that.
import { API, at, check, expectStatus, must, noOverflow, open, press, sees, settle, sheet, shot, step, tab, toast, gone } from "./lib.mjs";

export const FIRST = "First field day! شبكة الفطريات 🌧️🌱\nSoil at 12 % water, and still conducting.";
export const LONG = "Donaudampfschifffahrtsgesellschaft".repeat(8) + " https://example.org/" + "a".repeat(120);
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAIAAAACUFjqAAAAEklEQVR4nGP4z8CAB+GTG8HSALfKY52fTcuYAAAAAElFTkSuQmCC", "base64");
export const post = (m, text) => m.page.locator("article.pc").filter({ hasText: text });
const act = (m, text, name) => post(m, text).first().getByRole("button", { name }).first();

/** Opens Home's composer (a sheet on phones) and returns it. */
export async function composer(m) {
  await open(m, "/home");
  if (m.phone) await press(m, "Write a post");
  const c = m.phone ? sheet(m) : m.page.locator(".home-compose");
  await c.locator(".cmp-text").waitFor();
  return c;
}
export async function write(m, text) {
  const c = await composer(m);
  await c.locator(".cmp-text").fill(text);
  await press(m, "Post", c);
  await toast(m, "Posted to your feed.");
  await settle(m);
}
async function menu(m, text, ...presses) {
  await act(m, text, "More options for this post").click();
  for (const x of presses) await press(m, x, sheet(m));
}

export async function posts(w) {
  const { ada, bea, cyr, dana } = w;
  await step("follow people from their profile", async () => {
    for (const [m, p] of [[bea, ada], [cyr, ada], [ada, bea]]) {
      await open(m, `/profile/${p.uid}`);
      await press(m, /^Follow/);
      await m.page.getByRole("button", { name: /^(Following|Unfollow)/ }).first().waitFor();
    }
  });

  await step("a post that cannot be sent stays, survives a reload, and then goes out once", async () => {
    const c = await composer(ada);
    await c.locator(".cmp-text").fill(FIRST);
    await ada.page.route(`${API}/v1/feed/posts`, (r) => (r.request().method() === "POST" ? r.abort("internetdisconnected") : r.continue()));
    await press(ada, "Post", c);
    await c.getByRole("alert").waitFor();
    ada.issues.length = 0;  // the cut connection is the test
    await ada.page.unroute(`${API}/v1/feed/posts`);
    await ada.page.reload();
    await sees(ada, "Your unsent draft is back. It is kept only in this tab.");
    check((await c.locator(".cmp-text").inputValue()) === FIRST, "the draft changed");
    await c.locator("input[type=file]").setInputFiles({ name: "field.png", mimeType: "image/png", buffer: PNG });
    check(await c.getByRole("button", { name: "Post", exact: true }).isDisabled(), "a photo without a description can be posted");
    await sees(ada, /Every photo needs a description/);
    await c.getByLabel(/Describe photo 1/).fill("A muddy field under rain");
    await c.getByRole("button", { name: "Post", exact: true }).dblclick();
    await toast(ada, "Posted to your feed.");
    await post(ada, "First field day!").first().waitFor();
    await settle(ada);
    await ada.page.reload();
    await post(ada, "First field day!").first().waitFor();
    await settle(ada);
    check((await post(ada, "First field day!").count()) === 1, "the post is there twice");
    check(await ada.page.getByRole("img", { name: "A muddy field under rain" }).count() > 0, "the photo is not shown with its description");
  });

  await step("a follower reads it on the phone: like, repost, save, reply, each once and still there after a reload", async () => {
    await open(bea, "/home");
    await post(bea, "First field day!").first().waitFor();
    await act(bea, "First field day!", /^Like/).click();
    await act(bea, "First field day!", /^Repost/).click();
    await press(bea, "Repost", sheet(bea));
    await toast(bea, "Reposted to your followers.");
    await act(bea, "First field day!", /^Save/).click();
    await toast(bea, "Saved. Only you can see it.");
    await act(bea, "First field day!", /^Reply/).click();
    await sheet(bea).locator(".cmp-text").fill("At which depth? 🕳️");
    await press(bea, "Reply", sheet(bea));
    await toast(bea, "Reply posted.");
    await settle(bea);
    await bea.page.reload();
    await post(bea, "First field day!").first().waitFor();
    await settle(bea);
    for (const x of [/^Like/, /^Repost/, /^Save/]) check((await act(bea, "First field day!", x).getAttribute("aria-pressed")) === "true", `${x} is lost after a reload`);
    await tab(bea, "Saved");
    await post(bea, "First field day!").first().waitFor();
    await noOverflow(bea);
  });

  await step("the conversation: reply under the post, counts right, answer back, delete the reply", async () => {
    await open(ada, "/home");
    await post(ada, "First field day!").first().locator(".pc-time").click();
    await ada.page.waitForURL(/\/home\/post\//);
    w.post = at(ada);
    await sees(ada, "At which depth? 🕳️");
    await ada.page.locator(".thr-prompt").click();
    await sheet(ada).locator(".cmp-text").fill("Forty centimetres");
    await press(ada, "Reply", sheet(ada));
    await sees(ada, "Forty centimetres");
    await settle(ada);
    await menu(ada, "Forty centimetres", "Delete post", "Delete");
    await toast(ada, "Post deleted.");
    await gone(ada, "Forty centimetres");
  });

  await step("audience, content warning, very long words: nothing sticks out, nobody else sees more than they should", async () => {
    const c = await composer(ada);
    await c.locator(".cmp-text").fill("Only for people who follow me");
    await c.getByRole("combobox", { name: /./ }).first().click();
    await ada.page.getByRole("option", { name: "Followers only" }).click();
    await press(ada, "Post", c);
    await toast(ada, "Posted to your feed.");
    await post(ada, "Only for people who follow me").first().waitFor();
    await write(dana, LONG.slice(0, 480));
    await noOverflow(dana);
    const d = await composer(ada);
    await d.locator(".cmp-text").fill("x".repeat(520));
    check(await d.getByRole("button", { name: "Post", exact: true }).isDisabled(), "a post over the limit can be sent");
    await press(ada, "Discard", d);
    await d.locator(".cmp-text").fill("The dead beetles");
    await press(ada, "Content warning", d);
    await d.getByLabel("Warning shown before the post").fill("insects");
    await press(ada, "Post", d);
    await toast(ada, "Posted to your feed.");
    await open(cyr, "/home");
    await sees(cyr, "insects");
    check(await cyr.page.getByText("The dead beetles").filter({ visible: true }).count() === 0, "the warning does not cover the post");
    await press(cyr, "Show post");
    await sees(cyr, "The dead beetles");
    await open(dana, `/profile/${ada.uid}`);
    await settle(dana);
    check(await dana.page.getByText("Only for people who follow me").count() === 0, "someone who does not follow sees a followers-only post");
    await noOverflow(dana);
  });

  await step("a post opened in two places: deleted here, calm there; its own page leads home", async () => {
    await write(ada, "A short life");
    const id = (await must(ada, "GET", "/feed/home")).items.find((s) => s.text === "A short life").id;
    await open(cyr, "/home");
    await post(cyr, "A short life").first().waitFor();
    await open(ada, `/home/post/${id}`);
    await menu(ada, "A short life", "Delete post", "Delete");
    await toast(ada, "Post deleted.");
    await ada.page.waitForURL(/\/home$/);
    for (const p of ["/favourite", "/like", "/feed/posts"]) expectStatus(cyr, 404, p);
    await act(cyr, "A short life", /^Like/).click();
    await toast(cyr, /post not found|no longer/i);
    await open(cyr, "/home");
    check(await cyr.page.getByText("A short life").count() === 0, "a deleted post is still in the feed");
    expectStatus(cyr, 404, `/feed/posts/${id}`);
    await open(cyr, `/home/post/${id}`);
    await sees(cyr, /not found|no longer/i);
    await shot(cyr, "deleted-post");
  });

  await step("discuss a post in a group", async () => {
    await open(bea, "/home");
    await menu(bea, "First field day!", /Discuss in a group/);
    await bea.page.waitForURL(/\/chats\/[0-9a-f]{8,}/);
    await sees(bea, /^Discuss: First field day/);
    await noOverflow(bea);
  });
}

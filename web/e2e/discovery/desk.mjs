// Front Desk: a desk waits for a moderator, a visitor without an account asks, the owner answers and publishes.
const flows = {
  async "Front Desk"(h) {
    const ada = await h.member("ada");
    const tag = h.seed.tag;
    const title = `How soil fungi move carbon, study u${tag}`;
    const question = "Which soil depth did you sample for the carbon measurements?";
    let slug = "";
    await h.step("owner opens a desk that cannot be checked by itself", async () => {
      await h.go(ada, "/front-desk");
      await h.fill(ada, /your paper/i, `10.5555/walk.u${tag}`);
      await h.click(ada, /^open the desk$/i);
      await h.see(ada, /not public yet/i);
      await h.see(ada, title);
    });
    await h.step("moderator verifies it", async () => {
      const mod = await h.member("fay", "moderator");
      await h.go(mod, "/feature-queues");
      await h.tab(mod, /^desks$/i);
      await h.click(mod, `Verify ${title}`);
      await mod.getByRole("dialog").getByRole("button", { name: /^verify$/i }).click();
      await h.see(mod, /verified\./i);
    });
    await h.step("desk is public; a visitor without an account reads it", async () => {
      await h.go(ada, ada.url().replace(h.WEB, ""));
      if (!(await ada.getByRole("link", { name: /see the public page/i }).count())) {
        await h.go(ada, "/front-desk");
        await ada.getByRole("link", { name: new RegExp(title, "i") }).first().click();
        await h.settle(ada);
      }
      slug = await ada.getByRole("link", { name: /see the public page/i }).getAttribute("href");
      const visitor = await h.member(null);
      await h.go(visitor, slug);
      await h.see(visitor, title);
    });
    await h.step("visitor asks", async () => {
      const visitor = await h.member(null);
      await h.fill(visitor, /your question/i, question);
      await h.click(visitor, /^ask$/i);
      await h.see(visitor, /you asked/i);
      await h.see(visitor, question);
    });
    await h.step("owner answers", async () => {
      await h.go(ada, ada.url().replace(h.WEB, ""));
      await h.see(ada, question);
      await h.click(ada, /^answer$/i);
      await h.fill(ada, /your answer/i, "Cores from 0 to 20 centimetres.");
      const show = ada.getByLabel(/show question and answer on the public page/i);
      if (await show.isChecked()) await show.click(); // publish as its own step
      await h.click(ada, /^send answer$/i);
      await h.see(ada, /sent/i);
    });
    await h.step("visitor sees the answer", async () => {
      const visitor = await h.member(null);
      await h.go(visitor, slug);
      const check = h.button(visitor, /check for an answer/i);
      if (await check.count()) await check.click();
      await h.see(visitor, "Cores from 0 to 20 centimetres.");
    });
    await h.step("owner publishes it for everyone", async () => {
      await h.go(ada, ada.url().replace(h.WEB, ""));
      await h.tab(ada, /answered/i).catch(() => undefined);
      await h.click(ada, /show on the page/i);
      await h.see(ada, /on the public page/i);
      const stranger = await h.member("dee");
      // the public page is cached for 60 s and refreshes on the next visit after that
      await stranger.waitForTimeout(62_000);
      await h.go(stranger, slug);
      await stranger.waitForTimeout(3_000);
      await h.go(stranger, slug);
      await h.see(stranger, "Cores from 0 to 20 centimetres.");
    });
  },
};

export default flows;

// Outside Ear, Human Hand Record and Secure messages.
import { readFileSync } from "node:fs";

const SITUATION = "I have finished the work we agreed on, but the plan for who is named first keeps changing. I do not know how to raise it calmly and what is usual in a case like this one.";
const PASS = "seven quiet meadow lanterns glow";

export default {
  async "Outside Ear"(h) {
    const [ada, dee] = [await h.member("ada"), await h.member("dee")];
    let topic = "";
    await h.step("a senior member offers to advise", async () => {
      await h.go(dee, "/outside-ear");
      await dee.getByRole("radio", { name: /i can advise/i }).or(dee.getByRole("button", { name: /i can advise/i })).first().click();
      const form = dee.getByRole("form", { name: /being an adviser/i });
      await form.getByLabel(/^pen name/i).fill(`Quiet Fern ${h.seed.tag}${h.width[0]}`);
      const box = form.getByRole("group", { name: /topics you can help with/i }).getByRole("checkbox").first();
      topic = (await box.locator("xpath=..").innerText()).trim();
      await box.check();
      await h.click(dee, /^offer to advise$/i);
      await h.see(dee, /your adviser settings/i);
    });
    await h.step("a member reads the safety text and asks", async () => {
      await h.go(ada, "/outside-ear");
      await h.click(ada, /i have read it, ask a question/i);
      await ada.getByLabel(topic, { exact: true }).check();
      await h.fill(ada, /what is happening/i, SITUATION);
      await ada.getByLabel(/only advisers whose seniority/i).click();
      await h.click(ada, /^send$/i);
      if (await h.button(ada, /send it anyway/i).count()) await h.click(ada, /send it anyway/i);
      await h.see(ada, /my questions/i);
      await h.gone(ada, h.name("dee"));
    });
    await h.step("the question reaches the adviser later, with no name", async () => {
      h.py("age", "outsideear_requests", "0.3");
      h.py("age", "outsideear_offers", "0.3");
      h.py("job", "outsideear.tick");
      await h.go(dee, "/outside-ear");
      await dee.getByRole("radio", { name: /i can advise/i }).or(dee.getByRole("button", { name: /i can advise/i })).first().click();
      await h.see(dee, /who is named first keeps changing/i);
      await h.gone(dee, h.name("ada"));
      await h.click(dee, /^i can help$/i);
    });
    await h.step("they talk under other names", async () => {
      if (!/outside-ear\/./.test(dee.url())) {
        await h.go(dee, "/outside-ear");
        await dee.locator("a[href*='/outside-ear/']").first().click();
        await h.settle(dee);
      }
      await h.fill(dee, /^message$/i, "Ask for ten minutes and bring one written proposal.");
      await h.click(dee, /^send( it anyway)?$/i);
      h.py("age", "outsideear_requests", "0.1");
      h.py("age", "outsideear_conversations", "0.1");
      h.py("age", "outsideear_messages", "0.1");
      await h.go(ada, "/outside-ear");
      await ada.locator("a[href*='/outside-ear/']").first().click();
      await h.see(ada, "Ask for ten minutes and bring one written proposal.");
      await h.gone(ada, h.name("dee"));
    });
    await h.step("the member says thank you", async () => {
      await h.fill(ada, /^your note$/i, "Thank you, that helped me a lot to start the talk.");
      await h.click(ada, /^send thank-you$/i);
      await h.see(ada, /that helped me a lot/i);
    });
  },

  async "Human Hand Record"(h) {
    const [ada, bea] = [await h.member("ada"), await h.member("bea")];
    const title = `Drought paper ${h.seed.tag}`;
    let path = "";
    await h.step("a member starts a record and says who did what", async () => {
      await h.go(ada, "/human-hand");
      await h.fill(ada, /name of the work/i, title);
      await h.click(ada, /next: add who did what/i);
      await ada.waitForURL(/human-hand\/./);
      path = ada.url().replace(h.WEB, "");
      const form = ada.getByRole("form", { name: /add what a person did/i });
      await h.pick(ada, /^who did it/i, h.name("bea"));
      await h.pick(ada, /what kind of work/i, /interpretation/i);
      await form.getByLabel(/^when/i).fill("2026-01-15");
      await form.getByLabel(/what they did/i).fill("Read the carbon data and explained the drop.");
      await h.click(ada, /add this contribution/i);
      await h.see(ada, "Read the carbon data and explained the drop.");
    });
    await h.step("says how AI was used", async () => {
      await h.fill(ada, /ai tool or assistant/i, "A writing assistant");
      await h.fill(ada, /what it helped with/i, "Wording");
      await h.click(ada, /^add ai use$/i);
      await h.see(ada, "A writing assistant");
    });
    await h.step("the named person confirms their part", async () => {
      await h.go(bea, path);
      await h.click(bea, /yes, that is right/i);
      await h.gone(bea, /yes, that is right/i);
    });
    await h.step("sealed, downloaded and checked", async () => {
      await h.go(ada, path);
      await h.click(ada, /^seal the record$/i);
      await h.click(ada, /^seal it$/i);
      await h.see(ada, /^sealed/i);
      const [file] = await Promise.all([ada.waitForEvent("download"), ada.getByRole("region", { name: /^download$/i }).getByRole("button").first().click()]);
      const text = readFileSync(await file.path(), "utf8");
      await h.go(bea, "/human-hand/verify");
      await bea.getByRole("form", { name: /check a record file/i }).locator("textarea").first().fill(text);
      await h.click(bea, /^check it$/i);
      await bea.getByLabel("Result").waitFor();
      await h.gone(bea, /changed after|not recognised/i);
    });
  },

  async "Secure messages"(h) {
    const [ada, bea] = [await h.member("ada"), await h.member("bea")];
    const words = `The key to the cold room is under the blue pot. ${h.seed.tag}`;
    const setUp = async (p) => {
      await h.go(p, "/secure");
      const form = p.getByRole("form", { name: /make new keys/i });
      await form.getByLabel(/^passphrase \(/i).fill(PASS);
      await form.getByLabel(/^passphrase again/i).fill(PASS);
      await form.getByRole("button", { name: /create keys on this device/i }).click();
      await h.button(p, /^new conversation$/i).waitFor({ timeout: 60_000 });
    };
    await h.step("both members make keys on their devices", async () => { await setUp(bea); await setUp(ada); });
    await h.step("one writes to the other", async () => {
      await h.click(ada, /^new conversation$/i);
      await ada.getByLabel(new RegExp(h.name("bea"), "i")).check();
      await h.click(ada, /^open conversation$/i);
      await h.fill(ada, /^message$/i, words);
      await h.click(ada, /^send encrypted$/i);
      await h.see(ada, words);
    });
    await h.step("the other device opens it", async () => {
      await h.go(bea, "/secure");
      const unlock = bea.getByRole("form", { name: /unlock secure messages/i });
      if (await unlock.count()) {
        await unlock.getByLabel(/^passphrase/i).fill(PASS);
        await unlock.getByRole("button", { name: /^unlock$/i }).click();
      }
      await bea.getByText(h.name("ada")).filter({ visible: true }).first().click({ timeout: 60_000 });
      const accept = h.button(bea, /^accept/i);
      if (await accept.count()) await accept.click();
      await h.see(bea, words, 40_000);
    });
  },
};

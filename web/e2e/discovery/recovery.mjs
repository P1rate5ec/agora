// Idea Vault: a lost device, and getting back in with three trusted contacts. Nothing is faked but the 24 hours.
import { PASS, setUpVault, unlock } from "./private.mjs";

const NEW_PASS = "four patient copper kettles";
const SETTINGS = "/settings/account#vault-recovery";
const CONTACTS = ["bea", "cy", "eve"];

export default {
  async "Vault recovery"(h) {
    const ada = await h.member("ada");
    const title = `Field notebook ${h.seed.tag}`;
    const secret = `The third plot was watered by mistake. ${h.seed.tag}`;
    let code = "";
    const section = (page) => page.locator("#vault-recovery");
    await h.step("owner and three connections have vault keys", async () => {
      for (const key of [...CONTACTS, "ada"]) {
        const p = await h.member(key);
        await h.go(p, "/vault");
        await setUpVault(h, p);
      }
      const form = ada.getByRole("form", { name: /new vault entry/i });
      await form.getByLabel(/^title/i).fill(title);
      await form.getByLabel(/^note/i).last().fill(secret);
      await h.click(ada, /encrypt and save/i);
      await h.see(ada, title, 40_000);
    });
    await h.step("owner makes a recovery key and confirms one group of it", async () => {
      await h.go(ada, SETTINGS);
      await h.fill(ada, /^your vault passphrase/i, PASS);
      await h.click(ada, /^set up a recovery key$/i);
      const key = await ada.getByTestId("recovery-key").innerText({ timeout: 60_000 });
      const label = await ada.getByText(/to confirm you saved it, type group/i).innerText();
      const n = Number(/group (\d+)/i.exec(label)[1]);
      await ada.locator("#vr-group").fill(key.trim().split(/[\s-]+/)[n - 1]);
      await h.click(ada, /i saved it, turn on recovery/i);
      await h.see(ada, /recovery key saved/i, 40_000);
    });
    await h.step("owner chooses three trusted contacts", async () => {
      for (const key of CONTACTS) await ada.getByRole("checkbox", { name: h.name(key), exact: true }).check();
      await ada.getByRole("group", { name: /'s vault key$/i }).nth(2).waitFor();
      await h.shot(ada, "vault-contacts-chosen");
      await h.click(ada, /save trusted contacts/i);
      await h.see(ada, /any 2 of these 3 people/i, 40_000);
    });
    await h.step("on a new device the owner asks them", async () => {
      const lost = await h.member("ada", "", "new");
      await h.go(lost, SETTINGS);
      await lost.getByText(/restore with help from my trusted contacts/i).click();
      await h.click(lost, /ask my trusted contacts/i);
      await h.click(lost, /^start$/i);
      code = (await lost.getByTestId("safety-code").innerText({ timeout: 40_000 })).trim();
      await h.see(lost, /0 of 2 approvals/i);
    });
    await h.step("the old device warns about it", async () => {
      await h.go(ada, SETTINGS);
      await h.see(ada, /a vault recovery request for your account is open/i);
    });
    await h.step("a wrong safety code is refused", async () => {
      const bea = await h.member("bea");
      await h.go(bea, SETTINGS);
      await h.see(bea, /asks for help getting back into their vault/i);
      await bea.getByLabel(/i spoke to .* by phone/i).check();
      await h.fill(bea, /^safety code/i, "11111 22222 33333 44444 55555");
      await section(bea).getByRole("form", { name: /approve recovery/i }).getByLabel(/your vault passphrase/i).fill(PASS);
      await h.click(bea, /^approve$/i);
      await h.see(bea, /the safety code does not match/i);
    });
    await h.step("two contacts approve with the right code", async () => {
      for (const key of ["bea", "cy"]) {
        const p = await h.member(key);
        await h.go(p, SETTINGS);
        await p.getByLabel(/i spoke to .* by phone/i).check();
        await h.fill(p, /^safety code/i, code);
        await section(p).getByRole("form", { name: /approve recovery/i }).getByLabel(/your vault passphrase/i).fill(PASS);
        await h.click(p, /^approve$/i);
        await h.see(p, /your piece was sent/i, 60_000);
      }
    });
    await h.step("nothing is released before a day has passed", async () => {
      const lost = await h.member("ada", "", "new");
      await h.click(lost, /^refresh$/i);
      await h.see(lost, /2 of 2 approvals/i);
      await h.see(lost, /you can finish after/i);
      await h.gone(lost, /finish recovery/i);
    });
    await h.step("after the wait the owner is back in and reads the note", async () => {
      h.py("age", "vault_recovery_requests", "1.1");
      const lost = await h.member("ada", "", "new");
      await h.click(lost, /^refresh$/i);
      const form = lost.getByRole("form", { name: /finish recovery/i });
      await form.getByLabel(/^new passphrase/i).fill(NEW_PASS);
      await form.getByLabel(/^repeat new passphrase/i).fill(NEW_PASS);
      await h.click(lost, /finish recovery/i);
      await h.see(lost, /vault key restored on this device/i, 60_000);
      await h.go(lost, "/vault");
      await unlock(h, lost, NEW_PASS);
      await h.see(lost, title, 40_000);
      await h.button(lost, new RegExp(`^open.*${title}`, "i")).click();
      await h.see(lost, secret, 40_000);
    });
  },
};

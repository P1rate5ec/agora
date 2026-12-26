// The private ones: Two-Way References (three former members, k = 3), Idea Vault and Grant Shelf (both encrypted in
// the browser).
export const PASS = "seven quiet meadow lanterns";

export async function setUpVault(h, page) {
  await h.fill(page, /^passphrase/i, PASS);
  await h.fill(page, /^repeat passphrase/i, PASS);
  await h.click(page, /set up my vault/i);
  await h.see(page, /your vault key is unlocked/i, 60_000);
}

/** The key is locked again after every full page load. */
export async function unlock(h, page, pass = PASS) {
  const button = h.button(page, /^unlock$/i);
  await button.waitFor({ timeout: 15_000 }).catch(() => undefined);
  if (!(await button.count())) return;
  await h.fill(page, /^passphrase$/i, pass);
  await button.click();
  await h.see(page, /your vault key is unlocked/i, 60_000);
}

const flows = {
  async "Two-Way References"(h) {
    const [ada, dee] = [await h.member("ada"), await h.member("dee")];
    const lab = `Meadow Lab ${h.seed.tag}`;
    let labPath = "";
    await h.step("a former member adds the lab", async () => {
      await h.go(dee, "/references");
      await h.click(dee, /^add a lab$/i);
      const form = dee.getByRole("form", { name: /add a lab/i });
      await form.getByLabel(/lab name/i).fill(lab);
      await form.getByLabel(/^institution$/i).fill("Made-up University");
      await form.getByLabel(/orcid id of the head/i).fill(h.seed.pi_orcid);
      await h.click(dee, /^add the lab$/i);
      await dee.waitForURL(/references\/labs\/./);
      labPath = dee.url().replace(h.WEB, "");
      await h.see(dee, lab);
    });
    await h.step("three former members sign up, checked by a shared paper", async () => {
      for (const key of ["dee", "eve", "fay"]) {
        const p = await h.member(key);
        await h.go(p, labPath);
        await p.getByRole("radio", { name: /paper|co-?author|publication/i }).first().check();
        await h.click(p, /check and sign up/i);
        await h.see(p, /agora has checked that you worked with this lab/i);
      }
    });
    await h.step("a newcomer asks them (after the weekly recount)", async () => {
      h.py("job", "labrefs.tick", "8"); // "can this lab be asked" is recounted weekly, never live
      await h.go(ada, labPath);
      await ada.getByLabel(/i have read this and will keep/i).check();
      await ada.getByRole("button", { name: /^ask/i }).filter({ visible: true }).last().click();
      await h.see(ada, lab);
      await ada.waitForURL(/tab=|references/);
    });
    await h.step("one of them answers under a one-off name", async () => {
      await h.go(dee, "/references?tab=asked");
      await h.click(dee, /^answer$/i);
      await dee.getByLabel(/i have read this\./i).check();
      await h.click(dee, /go to the questions/i);
      await dee.waitForURL(/conversations\/./);
      const form = dee.getByRole("form", { name: /your answers/i });
      await form.getByRole("group").first().getByRole("button", { name: /^4$/ }).or(form.getByRole("radio", { name: /^4$/ })).first().click();
      await form.getByRole("button", { name: /save|send/i }).click();
      await h.see(dee, /saved\./i);
    });
    await h.step("after the delay the newcomer reads it, with no real name", async () => {
      h.py("job", "labrefs.tick", "14");
      await h.go(ada, "/references");
      await ada.getByRole("list", { name: /people who answered about/i }).getByRole("link").first().click();
      await ada.waitForURL(/conversations\/./);
      await h.see(ada, /4 of 5/);
      await h.gone(ada, h.name("dee"));
    });
  },

  async "Idea Vault"(h) {
    const [ada, bea] = [await h.member("ada"), await h.member("bea")];
    const title = `Unpublished stain recipe ${h.seed.tag}`;
    const secret = `Two drops of the made-up blue dye, ten minutes. ${h.seed.tag}`;
    await h.step("both members make a vault key", async () => {
      for (const p of [bea, ada]) {
        await h.go(p, "/vault");
        await setUpVault(h, p);
      }
    });
    await h.step("owner saves an encrypted note", async () => {
      const form = ada.getByRole("form", { name: /new vault entry/i });
      await form.getByLabel(/^title/i).fill(title);
      await form.getByLabel(/^note/i).last().fill(secret);
      await h.click(ada, /encrypt and save/i);
      await h.see(ada, title, 40_000);
    });
    await h.step("owner shares it with a connection", async () => {
      await h.click(ada, `Share: ${title}`);
      await h.pick(ada, /^share with/i, h.name("bea"));
      await h.click(ada, `Share with ${h.name("bea")}`);
      await h.see(ada, /who has it/i);
      await h.see(ada, /stop sharing/i);
    });
    await h.step("the other member opens it", async () => {
      await h.go(bea, "/vault");
      await unlock(h, bea);
      await h.tab(bea, /shared with me/i);
      await h.button(bea, `Open what ${h.name("ada")} shared`).click();
      await h.see(bea, secret, 40_000);
    });
    await h.step("owner revokes; it is gone for the other member", async () => {
      await h.click(ada, /^stop sharing$/i);
      await h.click(ada, /^stop$/i);
      await h.gone(ada, /^stop sharing$/i);
      await h.go(bea, "/vault");
      await unlock(h, bea);
      await h.tab(bea, /shared with me/i);
      await h.see(bea, /nothing here|revoked|stopped/i);
      await h.gone(bea, secret);
      if (await bea.getByRole("button", { name: `Open what ${h.name("ada")} shared` }).count()) throw new Error("the revoked entry can still be opened");
    });
  },

  async "Grant Shelf"(h) {
    // eve borrows: a member who has no vault key yet (ada and bea made theirs in the Idea Vault flow)
    const [eve, cy] = [await h.member("eve"), await h.member("cy")];
    const scheme = `Early career meadow grant ${h.seed.tag}`;
    const text = `Aim one: follow carbon through fungal threads. Made-up application ${h.seed.tag}.`;
    await h.step("lender and borrower make vault keys", async () => {
      for (const p of [cy, eve]) {
        await h.go(p, "/grant-shelf?tab=shelf");
        await p.getByLabel(/passphrase/i).first().waitFor();
        if (!(await p.getByLabel(/^repeat passphrase/i).count())) await unlock(h, p);
        else await setUpVault(h, p);
      }
    });
    await h.step("lender describes, redacts and uploads", async () => {
      await h.go(cy, "/grant-shelf?tab=shelf");
      await unlock(h, cy);
      await h.click(cy, /^lend an application$|^lend/i);
      await h.fill(cy, /^funder/i, "Made-up Science Fund");
      await h.fill(cy, /^scheme/i, scheme);
      await h.fill(cy, /^year/i, "2024");
      await cy.getByRole("form", { name: /describe your application/i }).getByLabel(/^field/i).fill("Ecology");
      await h.click(cy, /^continue$/i);
      await h.fill(cy, /text, with private details removed/i, text);
      for (const box of await cy.getByRole("group", { name: /before you lend it/i }).getByRole("checkbox").all()) await box.check();
      await h.click(cy, /encrypt and put on the shelf/i);
      await h.see(cy, scheme, 40_000);
    });
    await h.step("borrower finds it and asks", async () => {
      await h.go(eve, "/grant-shelf");
      await h.see(eve, scheme);
      await eve.getByRole("button", { name: new RegExp(`ask to borrow:.*`, "i") }).first().click();
      await h.click(eve, /^send request$/i);
      await h.see(eve, /what i borrowed/i);
      await h.see(eve, scheme);
    });
    await h.step("lender approves, locking the key to the borrower", async () => {
      await h.go(cy, "/grant-shelf?tab=requests");
      await unlock(h, cy);
      await h.click(cy, /^(approve|lend|answer)/i);
      await cy.getByRole("form", { name: /approve this loan/i }).waitFor();
      const ack = cy.getByRole("form", { name: /approve this loan/i }).getByRole("checkbox");
      if (await ack.count()) await ack.first().check();
      await h.click(cy, /^lend it$/i);
      await h.see(cy, /end the loan/i);
    });
    await h.step("borrower accepts the terms and reads", async () => {
      await h.go(eve, "/grant-shelf?tab=borrowed");
      await unlock(h, eve);
      await h.click(eve, /read the terms/i);
      await h.click(eve, /i accept|accept|agree/i);
      await h.click(eve, /^read it$/i);
      await h.see(eve, "Aim one: follow carbon through fungal threads.", 40_000);
    });
    await h.step("borrower says thanks and gives it back", async () => {
      await h.click(eve, /^say thanks$/i);
      await eve.getByRole("textbox", { name: /thank-you note to the lender/i }).fill("Your aims page showed me how short it can be.");
      await h.click(eve, /^send$/i);
      await h.see(eve, /only the lender sees it/i);
      await h.click(eve, /^return it$/i);
      await h.click(eve, /^return it$/i);
      await h.see(eve, /^returned\.?$/i);
      await h.gone(eve, "Aim one: follow carbon through fungal threads.");
      if (await h.button(eve, /^read it$/i).count()) throw new Error("a returned text can still be opened");
    });
    await h.step("lender reads the thanks, and no name", async () => {
      await h.go(cy, "/grant-shelf?tab=requests");
      await h.see(cy, "Your aims page showed me how short it can be.");
      await h.see(cy, /returned/i);
      await h.gone(cy, h.name("eve"));
    });
  },
};

export default flows;

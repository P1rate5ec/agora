// Anomaly Drawer, Unfinished Business, Over My Shoulder and Fine-tuning labs.
export default {
  async "Anomaly Drawer"(h) {
    // Bea and Dee have no tie to each other: only independent people are ever introduced.
    const [bea, dee] = [await h.member("bea"), await h.member("dee")];
    const log = async (p, words) => {
      await h.go(p, "/anomaly-drawer/new");
      for (const [label, value] of words) await h.fill(p, label, value);
      await p.getByRole("radio").first().check();
      await h.click(p, /put it in the drawer/i);
      await p.waitForURL(/anomaly-drawer\/(?!new)/);
    };
    await h.step("a member logs a result nobody expects", async () => {
      await log(bea, [[/^what you studied/i, "Zebrafish embryos, 2 days old"], [/^what you measured/i, "Heart rate"], [/^how you measured it/i, "Counting beats in microscope videos"],
        [/^what you expected/i, "The heart slows down in cold water"], [/^what you saw/i, "The heart sped up within a minute in cold water and stayed fast"], [/name of this entry/i, "Cold water puzzle"]]);
      await h.see(bea, /only you can see it/i);
      await h.go(bea, "/anomaly-drawer");
      await h.see(bea, "Cold water puzzle");
    });
    await h.step("someone else logs the same thing", async () => {
      await log(dee, [[/^what you studied/i, "Zebrafish embryos, 2 days old"], [/^what you measured/i, "Heart rate"], [/^how you measured it/i, "Counting beats in microscope videos"],
        [/^what you expected/i, "The heart slows down in cold water"], [/^what you saw/i, "In cold water the heart sped up within a minute and stayed fast"]]);
      await h.see(dee, /only you can see it/i);
    });
    await h.step("after the wait both are told, with no names", async () => {
      h.py("age", "anomaly_entries", "20");
      h.py("job", "anomaly.find_matches");
      for (const p of [bea, dee]) {
        await h.go(p, "/anomaly-drawer?tab=matches");
        await h.see(p, /someone logged a similar result/i);
      }
      await h.gone(bea, h.name("dee"));
    });
    await h.step("both say yes, then share names", async () => {
      for (const p of [bea, dee]) {
        await p.locator("a[href*='/anomaly-drawer/matches/']").first().click();
        await h.settle(p);
        await h.click(p, /^yes, introduce us$/i);
      }
      await h.go(bea, bea.url().replace(h.WEB, ""));
      for (const p of [bea, dee]) await h.click(p, /^share my name$/i);
      await h.see(dee, `This is ${h.name("bea")}`);
      await h.go(bea, bea.url().replace(h.WEB, ""));
      await h.see(bea, `This is ${h.name("dee")}`);
    });
  },

  async "Unfinished Business"(h) {
    const [ada, dee] = [await h.member("ada"), await h.member("dee")];
    await h.step("a member starts a handover and answers", async () => {
      await h.go(ada, "/unfinished-business");
      await h.pick(ada, /^group/i, h.group("alpha").name);
      await h.click(ada, /start my handover/i);
      await ada.waitForURL(/interviews\/./);
      await h.fill(ada, /question 1 of/i, "The drought plots need one more harvest in spring.");
      await h.click(ada, /save and continue/i);
      await h.see(ada, /1 of \d answered/i);
    });
    await h.step("makes the draft and files it with the group", async () => {
      await h.click(ada, /make the draft/i);
      await h.click(ada, /file with the group/i);
      await h.click(ada, /yes, file it/i);
      await h.see(ada, /^filed with/i);
    });
    await h.step("a group member reads it", async () => {
      const bea = await h.member("bea");
      await h.go(bea, `/unfinished-business?tab=documents&group=${h.group("alpha").id}`);
      if (!(await bea.getByText(/ada walk/i).count())) await h.tab(bea, /^documents$/i);
      await h.see(bea, /ada walk/i);
    });
    await h.step("a stalled project goes on the open board", async () => {
      await h.go(ada, "/unfinished-business");
      await h.tab(ada, /^projects$/i);
      if (!(await h.button(ada, /list a stalled project/i).count())) await h.pick(ada, /^group/i, h.group("alpha").name);
      await h.click(ada, /list a stalled project/i);
      await h.fill(ada, /^title/i, "Half-finished drought paper");
      await h.fill(ada, /where it stands/i, "All data are in, two figures are missing.");
      await h.fill(ada, /skills needed/i, "statistics");
      await h.fill(ada, /credit offered/i, "Shared first authorship");
      await ada.getByLabel(/on the open board/i).check();
      await ada.getByLabel(/i may offer this work/i).check();
      await h.click(ada, /^list project$/i);
      await h.see(ada, "Half-finished drought paper");
    });
    await h.step("someone offers from the board, without knowing the group", async () => {
      await h.go(dee, "/unfinished-business");
      await h.tab(dee, /^offers$/i);
      await h.see(dee, /shared first authorship/i);
      await h.gone(dee, h.group("alpha").name);
      await h.click(dee, /offer to finish it/i);
      await h.click(dee, /yes, offer/i);
      await h.see(dee, /waiting for the group's terms/i);
    });
    await h.step("the group sends credit terms, they are accepted", async () => {
      await h.go(ada, "/unfinished-business");
      await h.tab(ada, /^projects$/i);
      if (!(await ada.getByText("Half-finished drought paper").count())) await h.pick(ada, /^group/i, h.group("alpha").name);
      await h.click(ada, /^offer terms$/i);
      await h.fill(ada, /credit terms/i, "Shared first authorship on the paper.");
      await h.click(ada, /^send terms$/i);
      await h.go(dee, "/unfinished-business");
      await h.tab(dee, /^offers$/i);
      await h.click(dee, /accept these terms/i);
      await h.click(dee, /yes, accept/i);
      await h.see(dee, "Half-finished drought paper");
      await h.see(dee, /next step: get in touch with/i);
    });
  },

  async "Over My Shoulder"(h) {
    const [ada, bea] = [await h.member("ada"), await h.member("bea")];
    await h.step("a helper signs up and goes on call", async () => {
      await h.go(bea, "/over-my-shoulder");
      await h.click(bea, /^become a helper$/i);
      await h.fill(bea, /instruments and techniques/i, "Zeiss LSM 880, confocal microscopy");
      await h.click(bea, /save helper profile/i);
      await h.click(bea, /on call for 1 hour/i);
      await h.see(bea, /you are on call until/i);
    });
    await h.step("a stuck member asks", async () => {
      await h.go(ada, "/over-my-shoulder");
      await h.fill(ada, /instrument or setup/i, "Zeiss LSM 880");
      await h.fill(ada, /what is wrong/i, "The laser shutter does not open after warm-up.");
      await h.click(ada, /^request help$/i);
      await h.see(ada, "The laser shutter does not open after warm-up.");
    });
    await h.step("the helper gets it and agrees to the camera notice", async () => {
      h.py("job", "overmyshoulder.advance_due");
      await h.go(bea, "/over-my-shoulder");
      await h.see(bea, "The laser shutter does not open after warm-up.");
      await h.click(bea, /^help now$/i);
      const call = bea.context().waitForEvent("page", { timeout: 5000 }).then((p) => p.close(), () => undefined);
      await h.click(bea, /agree and join/i);
      await call;
      await h.go(ada, "/over-my-shoulder");
      await h.see(ada, /join the video call/i);
      await h.see(ada, h.name("bea"));
    });
    await h.step("done, and the helper is thanked with a rating", async () => {
      await h.click(ada, /^mark as done$/i);
      await h.see(ada, /how did it go/i);
      await h.click(ada, /^save rating$/i);
      await h.gone(ada, /how did it go/i);
    });
  },

  async "Fine-tuning labs"(h) {
    const ada = await h.member("ada");
    const lab = `Soil language lab ${h.seed.tag}`;
    await h.step("staff open a lab and add its expert", async () => {
      const staff = await h.member("fay", "admin,moderator");
      await h.go(staff, "/feature-queues?tab=ftlabs");
      await h.click(staff, /^new lab$/i);
      const form = staff.getByRole("dialog");
      await form.getByLabel(/^name/i).fill(lab);
      await form.getByLabel(/^field/i).fill("Ecology");
      await form.getByRole("button", { name: /^open lab$/i }).click();
      await h.see(staff, lab);
      await h.click(staff, `Add expert to ${lab}`);
      await staff.getByRole("dialog").getByLabel(/^name/i).fill("Cy Walk");
      await staff.getByRole("dialog").getByRole("button", { name: /^search$/i }).click();
      await h.click(staff, `Add ${h.name("cy")}`);
      await h.see(staff, /1 expert/i);
    });
    await h.step("a group asks the lab", async () => {
      await h.go(ada, "/fine-tuning-labs");
      await h.click(ada, `Ask ${lab}`);
      const form = ada.getByRole("form", { name: `Ask ${lab}` });
      if (!(await form.getByText(h.group("alpha").name).count())) await h.pick(ada, /^group/i, h.group("alpha").name);
      await form.getByLabel(/what should the model do/i).fill("Read our field notes and suggest a species name.");
      await form.getByRole("button", { name: /^send request$/i }).click();
      await ada.waitForURL(/fine-tuning-labs\/./);
      await h.see(ada, /suggest a species name/i);
    });
    const path = () => ada.url().replace(h.WEB, "");
    await h.step("the expert writes a free plan", async () => {
      const cy = await h.member("cy", "ftlab_staff");
      await h.go(cy, path());
      await h.click(cy, /^write a plan$/i);
      const form = cy.getByRole("form", { name: /plan for the group/i });
      const model = form.getByLabel(/^starting model/i);
      if (await model.getAttribute("role") === "combobox" && !/\w{4}/.test((await model.innerText()).replace(/choose/i, ""))) { await model.click(); await cy.getByRole("option").nth(1).click(); }
      await form.getByLabel(/what you will do/i).fill("We tune a small model on your notes and check it together.");
      await form.getByLabel(/^milestone 1/i).fill("First model");
      await h.click(cy, /^send the plan$/i);
      await h.see(cy, /tune a small model on your notes/i);
    });
    await h.step("the group agrees and registers its data", async () => {
      await h.go(ada, path());
      await h.click(ada, /^agree to this plan$/i);
      await h.click(ada, /^agree$/i);
      await h.click(ada, /^register data$/i);
      const form = ada.getByRole("form", { name: /register data/i });
      await form.getByLabel(/^name/i).fill("Field notes");
      await h.pick(ada, /about people/i, /^no$/i);
      await form.getByLabel(/who gave permission/i).fill("We wrote these notes ourselves and all agreed.");
      const file = form.locator("input[type=file]");
      if (await file.count()) await file.setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("Moss on the north side.\nLichen on the rock.\n") });
      await h.click(ada, /^register$/i);
      await h.see(ada, "Field notes");
    });
  },
};

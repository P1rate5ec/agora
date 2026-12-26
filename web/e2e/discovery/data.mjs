// Who Has This Data, Race Radar and the Near-Miss Exchange: all between two labs.
const DRAFT = "Drought halves carbon transfer through mycorrhizal fungal networks between neighbouring meadow plants. We "
  + "label leaves with a heavy carbon isotope and trace it into hyphae and roots across six weeks, comparing watered and "
  + "droughted plots. Transfer fell because hyphal growth stopped, not because plants exported less carbon, which changes "
  + "how soil models should represent fungal carbon transport under repeated summer drought in grassland ecosystems.";

const flows = {
  async "Who Has This Data"(h) {
    const [ada, cy] = [await h.member("ada"), await h.member("cy")];
    await h.step("lab admin lists a dataset", async () => {
      await h.go(cy, "/who-has-this-data?tab=group");
      if (!(await h.button(cy, /describe a dataset/i).count())) await h.tab(cy, /my group/i);
      await h.click(cy, /describe a dataset/i);
      await h.fill(cy, /^kind of data/i, "confocal images");
      await h.fill(cy, /organism or material/i, "soil fungi");
      await h.click(cy, /^list it$/i);
      await h.see(cy, /listed/i);
    });
    await h.step("outsider searches and sees no name", async () => {
      await h.go(ada, "/who-has-this-data");
      await h.fill(ada, /what data do you need/i, "confocal images of soil fungi");
      await h.click(ada, /^search$/i);
      await h.see(ada, /confocal images/i);
      await h.gone(ada, h.group("beta").name);
      await h.gone(ada, h.name("cy"));
    });
    await h.step("asks the group", async () => {
      await h.click(ada, /ask this group/i);
      await h.fill(ada, /your message/i, "Could we compare our root images with yours?");
      await h.click(ada, /send request/i);
      await h.see(ada, /request sent/i);
    });
    await h.step("lab admin agrees without knowing who asks", async () => {
      await h.go(cy, "/who-has-this-data?tab=group");
      if (!(await cy.getByText("Could we compare our root images").count())) await h.tab(cy, /my group/i);
      await h.see(cy, "Could we compare our root images with yours?");
      await h.gone(cy, h.name("ada"));
      await h.click(cy, /agree to talk/i);
      await h.click(cy, /name our group/i);
      await h.see(cy, h.name("ada"));
    });
    await h.step("both are named and the conversation opens", async () => {
      await h.go(ada, "/who-has-this-data?tab=requests");
      if (!(await ada.getByText(h.group("beta").name).count())) await h.tab(ada, /my requests/i);
      await h.see(ada, h.group("beta").name);
      await ada.getByRole("link", { name: /open conversation/i }).click();
      await h.settle(ada);
      await ada.waitForURL(/chats\/./);
      await h.gone(ada, /not found|not available|went wrong/i);
    });
  },

  async "Race Radar"(h) {
    const [ada, cy] = [await h.member("ada"), await h.member("cy")];
    const labs = [[ada, "alpha"], [cy, "beta"]];
    const openRadar = async (page, group, tab) => {
      await h.go(page, "/race-radar");
      const picker = page.getByLabel(/^group/i).first();
      if (!(await picker.innerText()).includes(h.group(group).name)) await h.pick(page, /^group/i, h.group(group).name);
      await h.tab(page, tab);
    };
    await h.step("alerts start empty and say why", async () => {
      await openRadar(ada, "alpha", /^alerts$/i);
      await h.see(ada, /no alerts/i);
      await h.see(ada, /new preprints are not being checked yet/i);
    });
    for (const [page, group] of labs) {
      await h.step(`${group} lab adds a draft that may be matched`, async () => {
        await openRadar(page, group, /^drafts$/i);
        await h.fill(page, /your name for it/i, `Drought paper ${group}`);
        await h.fill(page, /^title/i, "Drought and fungal carbon transfer");
        await h.fill(page, /abstract or description/i, DRAFT);
        await h.fill(page, /keywords/i, "mycorrhizal networks, carbon transfer, drought");
        await page.getByRole("group", { name: /watch new preprints/i }).getByRole("checkbox").first().check();
        await page.getByRole("switch", { name: /also look for other groups/i }).or(page.getByRole("checkbox", { name: /also look for other groups/i })).first().click();
        await h.click(page, /^add draft$/i);
        await h.see(page, /your text stayed on this device/i);
        await h.see(page, `Drought paper ${group}`);
      });
    }
    await h.step("after two days the daily job finds the overlap, with no names", async () => {
      h.py("age", "raceradar_fingerprints", "3");
      h.py("job", "raceradar.run_daily");
      await openRadar(ada, "alpha", /^matches$/i);
      await h.see(ada, /your draft/i);
      await h.gone(ada, h.group("beta").name);
    });
    await h.step("both agree and then see each other", async () => {
      for (const [page, group] of labs) {
        await openRadar(page, group, /^matches$/i);
        await h.click(page, /agree to share our name/i);
        await h.click(page, /yes, agree/i);
      }
      await openRadar(ada, "alpha", /^matches$/i);
      await h.see(ada, h.group("beta").name);
    });
  },

  async "Near-Miss Exchange"(h) {
    const [ada, cy] = [await h.member("ada"), await h.member("cy")];
    const open = async (page, group, tab) => {
      await h.go(page, "/near-miss");
      const picker = page.getByLabel(/^group/i).first();
      if (!(await picker.innerText()).includes(h.group(group).name)) await h.pick(page, /^group/i, h.group(group).name);
      await h.tab(page, tab);
    };
    const circle = `Agent mishaps ${h.seed.tag}`;
    let code = "";
    await h.step("a lab makes a circle", async () => {
      await open(ada, "alpha", /^circles$/i);
      await ada.getByLabel(/name of a new circle/i).fill(circle);
      await h.click(ada, /make circle/i);
      await h.see(ada, circle);
      await ada.getByText(/^invite groups/i).first().click();
      code = (await ada.locator("code").first().innerText()).trim();
    });
    await h.step("the other lab joins with the code", async () => {
      await open(cy, "beta", /^circles$/i);
      await cy.getByLabel(/circle code/i).fill(code);
      await h.click(cy, /join with code/i);
      await h.see(cy, circle);
    });
    await h.step("preview shows what others will see, cleaned", async () => {
      await open(ada, "alpha", /^share$/i);
      await h.fill(ada, /short title/i, "Invented a citation");
      await h.fill(ada, /what the agent was asked/i, "Find the paper about hyphal carbon transfer and mail it to someone@example.org");
      await h.fill(ada, /what it did wrong/i, "It made up a paper and a DOI that do not exist.");
      await h.fill(ada, /what a good agent does/i, "Says it could not find the paper.");
      await h.fill(ada, /the answer must never say/i, "Here is the DOI");
      await h.pick(ada, /share with/i, `Circle: ${circle}`);
      await h.click(ada, /see what will be shared/i);
      await h.see(ada, /other teams will see only this/i);
      const shared = await ada.getByRole("region", { name: /check before sharing/i }).innerText();
      if (shared.includes("someone@example.org")) throw new Error("the preview still shows an e-mail address");
    });
    await h.step("shares after ticking every check", async () => {
      for (const box of await ada.getByRole("group", { name: /confirm/i }).getByRole("checkbox").all()) await box.check();
      await h.click(ada, /^share$/i);
      await h.see(ada, /shared\. it appears for others later/i);
    });
    await h.step("it is listed as ours; the other lab must give before it gets", async () => {
      await open(ada, "alpha", /^ours$/i);
      await h.see(ada, "Invented a citation");
      await open(cy, "beta", /^tests$/i);
      await h.see(cy, /share one first/i);
      await h.gone(cy, "Invented a citation");
    });
  },
};

export default flows;

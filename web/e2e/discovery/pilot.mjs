// Pilot Match: a lab admin opts in, a maker offers a tool, the lab accepts the terms, checks in and publishes a verdict.
const flows = {
  async "Pilot Match"(h) {
    const [ada, cy] = [await h.member("ada"), await h.member("cy")];
    const title = `Fungi image segmentation tool ${h.width}`;
    await h.step("lab admin turns pilots on", async () => {
      await h.go(cy, "/pilot-match?tab=labs");
      await cy.getByRole("switch", { name: /offer us tools/i }).or(cy.getByRole("checkbox", { name: /offer us tools/i })).first().click();
      await h.see(cy, /at most this many a month/i);
    });
    await h.step("maker saves a draft", async () => {
      await h.go(ada, "/pilot-match/new");
      await h.fill(ada, /name of the tool/i, title);
      await h.fill(ada, /what does it do/i, "Image analysis and segmentation for soil fungi spectroscopy pictures.");
      await h.fill(ada, /^field/i, "Computer science");
      await h.fill(ada, /^method/i, "segmentation");
      await h.fill(ada, /what must the lab have/i, "A folder of images.");
      await h.fill(ada, /how much time/i, "2 hours a week");
      await ada.getByLabel(/free access to the tool/i).check();
      await h.fill(ada, /data stay/i, "On the lab's own computers.");
      await h.click(ada, /save draft/i);
      await h.see(ada, /look for labs/i);
    });
    await h.step("maker looks for labs", async () => {
      await h.click(ada, /^look for labs$/i);
      await h.see(ada, /we asked 1 lab/i);
      await h.gone(ada, h.group("beta").name);
    });
    await h.step("lab reads the terms and accepts", async () => {
      await h.go(cy, "/pilot-match?tab=invites");
      await cy.getByRole("link", { name: new RegExp(title, "i") }).first().click();
      await h.settle(cy);
      await h.see(cy, /on the lab's own computers/i);
      await cy.getByLabel(/i read the terms above/i).check();
      await h.button(cy, /try this tool/i).click();
      await h.see(cy, /you are in/i);
    });
    await h.step("lab checks in", async () => {
      await h.fill(cy, /note \(optional\)/i, "First images processed.");
      await h.click(cy, /^check in$/i);
      await h.see(cy, /the maker can see your check-in/i);
    });
    await h.step("lab gives a public verdict", async () => {
      await h.click(cy, /^finish the pilot$/i);
      await cy.getByRole("switch", { name: /publish a short verdict/i }).or(cy.getByRole("checkbox", { name: /publish a short verdict/i })).first().click();
      await h.fill(cy, /verdict for everyone/i, "Saved us a day of manual outlining.");
      await h.click(cy, /^send the verdict$/i);
      await h.see(cy, "Saved us a day of manual outlining.");
    });
    await h.step("maker sees the lab name, check-in and verdict", async () => {
      await h.go(ada, ada.url().replace(h.WEB, ""));
      await h.see(ada, h.group("beta").name);
      await h.see(ada, "First images processed.");
      await h.go(await h.member("bea"), "/pilot-match?tab=verdicts");
      await h.see(await h.member("bea"), "Saved us a day of manual outlining.");
    });
  },
};

export default flows;

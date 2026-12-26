// Cold Read (submit, volunteer, 60 second read, compare) and Paper Rooms (room, join, club, vote, meeting).
const ABSTRACT = "We ask how drought changes the way soil fungi move carbon between plants. Using isotope labelling in a "
  + "made-up meadow we follow carbon from leaves into fungal threads and neighbouring roots over six weeks. Transfer fell by "
  + "half under drought, mostly because the threads stopped growing.";

const flows = {
  async "Cold Read"(h) {
    const [ada, dee, fay] = [await h.member("ada"), await h.member("dee"), await h.member("fay")];
    const title = `Fungal carbon under drought ${h.seed.tag}`;
    await h.step("two readers volunteer", async () => {
      for (const p of [dee, fay]) {
        await h.go(p, "/cold-read");
        await p.getByRole("switch", { name: /ask me to read/i }).or(p.getByRole("checkbox", { name: /ask me to read/i })).first().click();
        await h.settle(p);
      }
    });
    await h.step("author submits an abstract", async () => {
      await h.go(ada, "/cold-read?tab=mine");
      await h.fill(ada, /^title/i, title);
      await h.fill(ada, /^abstract/i, ABSTRACT);
      await h.click(ada, /ask \d readers|ask for readers/i);
      await h.see(ada, title);
    });
    await h.step("reader opens it once, against a 60 second clock", async () => {
      await h.go(dee, "/cold-read");
      await h.click(dee, /^read it now$/i);
      await h.click(dee, /^start$/i);
      await dee.getByRole("timer").waitFor();
      await h.see(dee, /soil fungi move carbon/i);
      await h.shot(dee, "cold-read-clock");
      await h.check(dee, "cold read clock");
    });
    await h.step("after 60 seconds the text is gone and the reader answers", async () => {
      await dee.getByRole("form", { name: /what did you understand/i }).waitFor({ timeout: 80_000 });
      await h.gone(dee, /soil fungi move carbon/i);
      for (const box of await dee.getByRole("form", { name: /what did you understand/i }).locator("textarea").all()) {
        await box.fill("Drought cuts carbon transfer by fungi between plants in half.");
      }
      await h.click(dee, /send to the author/i);
      await h.gone(dee, /what did you understand\?/i);
    });
    await h.step("author compares and thanks", async () => {
      await h.go(ada, "/cold-read?tab=mine");
      await ada.getByRole("link", { name: new RegExp(title, "i") }).first().click();
      await h.settle(ada);
      await h.see(ada, /drought cuts carbon transfer/i);
      await h.click(ada, /^compare/i);
      await h.see(ada, /in short/i);
      await h.click(ada, /this helped/i);
      const send = h.button(ada, /send thanks/i);
      if (await send.count()) await send.click();
      await h.see(ada, /thanks sent|the reader hears/i);
    });
  },

  async "Paper Rooms"(h) {
    const [ada, cy, bea] = [await h.member("ada"), await h.member("cy"), await h.member("bea")];
    const paper = `A typed-in paper about fungal threads ${h.seed.tag}`;
    let room = "";
    await h.step("host opens a room for a typed-in paper", async () => {
      await h.go(ada, "/paper-rooms");
      await h.click(ada, /the paper has no link/i);
      const form = ada.getByRole("form", { name: /type in the paper/i });
      await form.getByLabel(/^title/i).fill(paper);
      await form.getByLabel(/^authors/i).fill("A. Writer, B. Writer");
      await form.getByLabel(/^year/i).fill("2024");
      await form.getByLabel(/abstract/i).fill(ABSTRACT);
      await ada.getByRole("radio", { name: /my connections/i }).or(ada.getByRole("button", { name: /my connections/i })).first().click();
      await h.click(ada, /^open a room$/i);
      await ada.waitForURL(/paper-rooms\/./);
      await h.see(ada, paper);
      room = ada.url().replace(h.WEB, "");
    });
    await h.step("a connection finds it and joins", async () => {
      await h.go(cy, "/paper-rooms?tab=network");
      await h.see(cy, paper);
      await cy.getByRole("link", { name: new RegExp(`look at ${paper}`, "i") }).click();
      await h.settle(cy);
      await h.click(cy, /join/i);
      await h.see(cy, /open the chat/i);
      await h.go(ada, room);
      await h.see(ada, h.name("cy"));
    });
    const club = `Friday papers ${h.seed.tag}`;
    await h.step("host starts a journal club for the lab", async () => {
      await h.go(ada, "/paper-rooms?tab=clubs");
      await h.click(ada, /start a club/i);
      const form = ada.getByRole("form", { name: /start a journal club/i });
      await h.pick(ada, /^group/i, h.group("alpha").name);
      await form.getByLabel(/^name/i).fill(club);
      await h.click(ada, /^start the club$/i);
      await h.see(ada, club);
      if (!/clubs\//.test(ada.url())) await ada.getByRole("link", { name: new RegExp(club, "i") }).first().click();
      await h.settle(ada);
    });
    await h.step("host suggests a paper, a lab member votes", async () => {
      await h.click(ada, /it has no link/i);
      const form = ada.getByRole("form", { name: /type in a paper/i });
      await form.getByLabel(/^title/i).fill(paper);
      await h.click(ada, /^add$/i);
      await h.see(ada, paper);
      await h.go(bea, ada.url().replace(h.WEB, ""));
      await h.click(bea, /^vote for/i);
      await bea.getByRole("button", { name: /vote for/i, pressed: true }).waitFor();
    });
    await h.step("host sets a meeting, the member sees it", async () => {
      await h.go(ada, ada.url().replace(h.WEB, ""));
      await h.click(ada, /^set a meeting$/i);
      const day = new Date(Date.now() + 3 * 86_400_000).toISOString().slice(0, 10);
      await h.fill(ada, /^day/i, day);
      await ada.getByRole("button", { name: /^set the meeting$/i }).click();
      await h.see(ada, /join the video call/i);
      await h.go(bea, bea.url().replace(h.WEB, ""));
      await h.see(bea, /join the video call/i);
    });
    await h.step("host cancels it; the member no longer sees it and is told", async () => {
      await h.click(ada, /^cancel it$/i);
      await h.click(ada, /^cancel the meeting$/i);
      await h.gone(ada, /join the video call/i);
      await h.go(bea, bea.url().replace(h.WEB, ""));
      await h.see(bea, /no meeting planned yet/i);
      await h.gone(bea, /join the video call/i);
      await h.go(bea, "/notifications");
      await h.see(bea, /cancel/i);
    });
  },
};

export default flows;

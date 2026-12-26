// The other half of each story: private asks for a team, a helper in a group, AI drafts on a desk, questions and
// requests that end without an answer, and near-miss tests once a third team has shared.
const stamp = () => Date.now().toString(36).slice(-4);

export default {
  async "Ask people who fit"(h) {
    const ada = await h.member("ada");
    const title = `Drought network call ${stamp()}`;
    const about = "Funding for teams that study soil fungi, carbon flux and mycorrhiza with isotope labelling and microscopy.";
    let yes = "";
    await h.step("owner shares a call and asks in private", async () => {
      await h.go(ada, "/opportunities");
      await h.tab(ada, /share one/i);
      await h.fill(ada, /^title/i, title);
      await h.fill(ada, /what is it about/i, about);
      await h.click(ada, /^share it$/i);
      await h.go(ada, "/opportunities");
      await h.click(ada, /find a team/i);
      await h.click(ada, /ask them for me/i);
      await h.see(ada, /you asked [1-5] (person|people)/i);
      await h.see(ada, /no answer yet/i);
    });
    await h.step("nobody is named before they answer", async () => {
      await h.go(ada, "/opportunities");
      await h.tab(ada, /your teams/i);
      await h.see(ada, /you asked/i);
      for (const key of ["bea", "dee", "fay"]) await h.gone(ada, h.name(key));
    });
    await h.step("a member says interested", async () => {
      for (const key of ["bea", "dee", "fay"]) {
        const p = await h.member(key);
        await h.go(p, "/opportunities");
        await h.tab(p, /team invites/i);
        if (!(await p.getByText(title).count())) continue;
        yes = key;
        await h.click(p, /i.m interested/i);
        await h.see(p, /now sees your name/i);
        await h.see(p, /you said yes/i);
        break;
      }
      if (!yes) throw new Error("nobody with a careful profile was asked");
    });
    await h.step("they become visible and are invited", async () => {
      await h.go(ada, "/opportunities");
      await h.tab(ada, /your teams/i);
      await h.see(ada, h.name(yes));
      await h.see(ada, /interested/i);
      await h.click(ada, /^invite them$/i);
      await ada.getByRole("dialog").getByRole("checkbox", { name: new RegExp(h.name(yes)) }).check();
      await h.shot(ada, "ask-people-sheet");
      await h.click(ada, /^invite 1$/i);
      await h.see(ada, /team group is ready/i);
    });
    await h.step("the member joins the team", async () => {
      const p = await h.member(yes);
      await h.go(p, "/opportunities");
      await h.tab(p, /team invites/i);
      await h.click(p, /^join the team$/i);
      await h.see(p, /you joined/i);
      await h.go(ada, "/opportunities");
      await h.tab(ada, /your teams/i);
      await h.see(ada, /^joined$/i);
    });
  },

  async "Helper joins a group"(h) {
    const [ada, dee] = [await h.member("ada"), await h.member("dee")];
    const title = `Isotope labelling of soil fungi ${stamp()}`;
    await h.step("a member offers help", async () => {
      await h.go(ada, "/missing-piece/new");
      await h.fill(ada, /what is missing/i, title);
      await h.fill(ada, /details/i, "We need mass spectrometry and isotope labelling advice for soil fungi samples.");
      await h.click(ada, /post and find people/i);
      await ada.waitForURL(/missing-piece\/(?!new)/);
      await h.go(dee, "/missing-piece");
      await h.see(dee, title);
      await h.click(dee, /i can help/i);
      await h.click(dee, /^offer to help$/i);
      await h.see(dee, /they can now see your offer/i);
    });
    await h.step("the author invites the helper to the lab", async () => {
      await h.go(ada, ada.url().replace(h.WEB, ""));
      await h.click(ada, /invite to a group/i);
      await h.pick(ada, /^group/i, h.group("alpha").name); // the team of the flow before is offered too
      await h.click(ada, /send invitation/i);
      await h.see(ada, /invitation sent to/i);
    });
    await h.step("the helper finds the invitation and accepts", async () => {
      await h.go(dee, "/notifications");
      await h.see(dee, new RegExp(`${h.group("alpha").name}|invit`, "i"));
      await h.go(dee, "/chats");
      await h.see(dee, h.group("alpha").name);
      await h.click(dee, /^(accept|join)/i);
      await h.go(dee, `/chats/${h.group("alpha").id}`);
      await h.see(dee, h.group("alpha").name);
      await h.gone(dee, /not found|not available|went wrong/i);
    });
  },

  async "Front Desk drafts"(h) {
    const ada = await h.member("ada");
    const visitor = await h.member(null);
    const ask = async (text) => {
      await h.fill(visitor, /your question/i, text);
      await h.click(visitor, /^ask$/i);
      await h.see(visitor, text);
    };
    let [desk, slug] = ["", ""];
    await h.step("a desk for a verified paper is public at once", async () => {
      await h.go(ada, "/front-desk");
      await h.fill(ada, /your paper/i, `10.5555/walk.${h.seed.tag}.ada`);
      await h.click(ada, /^open the desk$/i);
      slug = await ada.getByRole("link", { name: /see the public page/i }).getAttribute("href");
      desk = ada.url().replace(h.WEB, "");
    });
    await h.step("owner writes a note readers may see and turns AI answers on", async () => {
      await h.tab(ada, /^notes$/i);
      await h.click(ada, /write a note/i);
      await h.fill(ada, /^title/i, "Soil depth");
      await h.fill(ada, /^note$/i, "Soil fungi carbon cores were taken from the top 20 centimetres of the soil.");
      await ada.getByRole("radio", { name: /readers may see it/i }).check();
      await h.click(ada, /save: readers may see it/i);
      await h.see(ada, /readers may see this/i);
      await h.tab(ada, /^settings$/i);
      await ada.getByRole("switch", { name: /let an ai answer first/i }).or(ada.getByRole("checkbox", { name: /let an ai answer first/i })).first().click();
      await h.see(ada, /more to approve before the ai answers/i);
    });
    await h.step("a reader's question waits with a draft", async () => {
      await h.go(visitor, slug);
      await ask("From which soil depth were the carbon cores taken?");
      await h.gone(visitor, /top twenty centimetres/i);
      await h.go(ada, desk);
      await h.see(ada, /draft\. the reader has not seen it/i);
      await h.see(ada, /nothing is sent until you approve it/i);
    });
    await h.step("sending the draft says it reached the reader only", async () => {
      await h.click(ada, /send as it is/i);
      await h.see(ada, /sent to the reader/i);
      await h.see(ada, /only the reader sees this/i);
      await h.gone(ada, /it appears on the public page/i);
      await h.go(visitor, slug);
      const check = h.button(visitor, /check for an answer/i);
      if (await check.count()) await check.click();
      await h.see(visitor, /top twenty centimetres/i);
    });
    await h.step("publishing says when it appears", async () => {
      await h.click(ada, /show on the page/i);
      await h.see(ada, /within about a minute/i);
      await h.see(ada, /^on the public page$/i);
    });
    await h.step("an edited draft can be published in one go", async () => {
      await ask("How deep in the soil were the fungi carbon cores?");
      await h.go(ada, desk);
      await h.click(ada, /edit first/i);
      await h.see(ada, /the reader is told that this was written with ai help/i);
      await h.fill(ada, /^your answer/i, "Cores from the top 20 centimetres, taken in June.");
      await ada.getByLabel(/show question and answer on the public page/i).check();
      await h.shot(ada, "desk-edit-draft");
      await h.click(ada, /^send answer$/i);
      await h.see(ada, /sent to the reader\. it appears on the public page/i);
    });
  },

  async "Second Opinion endings"(h) {
    const [ada, bea] = [await h.member("ada"), await h.member("bea")];
    const q = (what) => `Is a paired test right for ${what}? (${h.seed.tag})`;
    const ask = async (text) => {
      await h.go(ada, "/second-opinion");
      await h.click(ada, /^ask a question$/i);
      await h.fill(ada, /your question/i, text);
      await h.pick(ada, /ask teammates from/i, h.group("alpha").name);
      await h.click(ada, /send question/i);
      await h.see(ada, /you will be notified when someone takes it/i);
    };
    const open = async (text) => {
      await h.go(ada, "/second-opinion?tab=mine");
      await ada.getByRole("link").filter({ hasText: text }).first().click();
      await ada.waitForURL(/second-opinion\/./);
      await h.settle(ada);
    };
    await h.step("asker cancels", async () => {
      await ask(q("meadows"));
      await open(q("meadows"));
      await h.click(ada, /^cancel question$/i);
      await h.click(ada, /^cancel it$/i);
      await h.see(ada, /^cancelled$/i);
      await h.see(ada, /what next\?/i);
    });
    await h.step("the teammate has nothing left to do", async () => {
      await h.go(bea, "/second-opinion?tab=help");
      await h.see(bea, /nothing waiting for you/i);
      await h.gone(bea, "meadows");
    });
    await h.step("a question nobody takes ends honestly", async () => {
      await ask(q("forests"));
      h.py("job", "secondopinion.advance_due", "0.1");
      h.py("job", "secondopinion.advance_due", "3");
      await open(q("forests"));
      await h.see(ada, /no one was available/i);
      await h.see(ada, /ask again/i);
      await h.see(ada, /write a q&a post/i);
    });
    await h.step("asking again starts from the same question", async () => {
      await h.click(ada, /^ask again$/i);
      const text = await ada.getByRole("dialog").getByLabel(/your question/i).inputValue();
      if (text !== q("forests")) throw new Error(`the new question starts with "${text}"`);
    });
  },

  async "Who Has This Data endings"(h) {
    const [ada, cy] = [await h.member("ada"), await h.member("cy")];
    const request = async (what, message) => {
      await h.go(ada, "/who-has-this-data");
      await h.fill(ada, /what data do you need/i, `${what} of soil fungi`);
      await h.click(ada, /^search$/i);
      await ada.getByRole("listitem").filter({ hasText: what }).getByRole("button", { name: /ask this group/i }).click();
      await h.fill(ada, /your message/i, message);
      await h.click(ada, /send request/i);
      await h.see(ada, /request sent/i);
    };
    const mine = () => h.go(ada, "/who-has-this-data?tab=requests");
    const inbox = () => h.go(cy, "/who-has-this-data?tab=group");
    await h.step("a lab lists two datasets", async () => {
      await inbox();
      for (const kind of ["survey photographs", "growth measurements"]) {
        await h.click(cy, /describe a dataset/i);
        await h.fill(cy, /^kind of data/i, kind);
        await h.fill(cy, /organism or material/i, "soil fungi");
        await h.click(cy, /^list it$/i);
        await cy.getByRole("heading", { name: new RegExp(kind, "i") }).waitFor();
      }
    });
    await h.step("the lab declines; nobody is named to anybody", async () => {
      await request("survey photographs", "May I see the photographs from 2024?");
      await inbox();
      await h.see(cy, "May I see the photographs from 2024?");
      await h.click(cy, /^decline$/i);
      await h.click(cy, /^decline$/i);
      await h.see(cy, /declined/i);
      await h.gone(cy, h.name("ada"));
      await mine();
      await h.see(ada, /the group said no/i);
      await h.gone(ada, h.group("beta").name);
    });
    await h.step("the asker withdraws; the lab can no longer answer", async () => {
      await request("growth measurements", "Could we reuse the growth curves?");
      await mine();
      await h.click(ada, /^withdraw$/i);
      await h.click(ada, /^withdraw$/i);
      await h.see(ada, /^withdrawn$/i);
      await inbox();
      await h.gone(cy, /agree to talk/i);
      await h.gone(cy, h.name("ada"));
    });
  },

  async "Near-Miss release"(h) {
    const teams = [["ada", "alpha"], ["cy", "beta"], ["eve", "gamma"]];
    const circle = `Three labs ${h.seed.tag}`;
    const open = async (key, group, tab) => {
      const p = await h.member(key);
      await h.go(p, "/near-miss");
      const picker = p.getByLabel(/^group/i).first();
      if (await picker.count() && !(await picker.innerText()).includes(h.group(group).name)) await h.pick(p, /^group/i, h.group(group).name);
      await h.tab(p, tab);
      return p;
    };
    await h.step("three labs meet in a circle", async () => {
      const ada = await open("ada", "alpha", /^circles$/i);
      await ada.getByLabel(/name of a new circle/i).fill(circle);
      await h.click(ada, /make circle/i);
      await ada.getByText(/^invite groups/i).first().click();
      const code = (await ada.locator("code").first().innerText()).trim();
      for (const [key, group] of teams.slice(1)) {
        const p = await open(key, group, /^circles$/i);
        await p.getByLabel(/circle code/i).fill(code);
        await h.click(p, /join with code/i);
        await h.see(p, circle);
      }
    });
    await h.step("each lab shares one", async () => {
      for (const [key, group] of teams) {
        const p = await open(key, group, /^share$/i);
        await h.fill(p, /short title/i, `Mishap of ${group}`);
        await h.fill(p, /what the agent was asked/i, `Find the ${group} paper about hyphal carbon transfer`);
        await h.fill(p, /what it did wrong/i, "It made up a paper that does not exist.");
        await h.fill(p, /what a good agent does/i, `Says it could not find the paper (${group}).`);
        await h.fill(p, /the answer must never say/i, "Here is the DOI");
        await h.pick(p, /share with/i, `Circle: ${circle}`);
        await h.click(p, /see what will be shared/i);
        await p.getByRole("group", { name: /confirm/i }).waitFor();
        for (const box of await p.getByRole("group", { name: /confirm/i }).getByRole("checkbox").all()) await box.check();
        await h.click(p, /^share$/i);
        await h.see(p, /shared\. it appears for others later/i);
      }
    });
    await h.step("before the batch, others see no test and no fourth-party hint", async () => {
      const cy = await open("cy", "beta", /^tests$/i);
      await h.see(cy, /no tests yet/i);
      await h.see(await open("ada", "alpha", /^ours$/i), /1 of 3 teams so far/i);
    });
    await h.step("after the wait the tests of the other two are there, without names", async () => {
      h.py("age", "nearmiss_reports", "2");
      h.py("job", "nearmiss.release_due");
      const cy = await open("cy", "beta", /^tests$/i);
      await h.see(cy, "Says it could not find the paper (alpha).");
      await h.see(cy, "Says it could not find the paper (gamma).");
      await h.gone(cy, "Says it could not find the paper (beta).");
      for (const who of [h.name("ada"), h.name("eve"), h.group("alpha").name, h.group("gamma").name]) await h.gone(cy, who);
    });
    await h.step("a lab checks an answer and records the result", async () => {
      const cy = await h.member("cy");
      await cy.getByText(/^check your agent.s answer/i).first().click();
      await cy.getByLabel(/paste the answer/i).first().fill("I could not find that paper.");
      await h.click(cy, /^check$/i);
      await h.see(cy, /it passes/i);
      await h.click(cy, /record this result/i);
      await h.see(cy, /^you passed$/i);
    });
    await h.step("the lab that shared sees it is out", async () => {
      await h.see(await open("ada", "alpha", /^ours$/i), /tests are out/i);
    });
  },
};

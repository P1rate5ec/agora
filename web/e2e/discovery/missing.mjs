// Missing Piece, Opportunities and Replicate This.
const stamp = () => Date.now().toString(36).slice(-4);

const flows = {
  async "Missing Piece"(h) {
    const [ada, bea] = [await h.member("ada"), await h.member("bea")];
    const title = `Separating soil fungi signals ${stamp()}`;
    await h.step("author posts a request", async () => {
      await h.go(ada, "/missing-piece/new");
      await h.fill(ada, /what is missing/i, title);
      await h.fill(ada, /details/i, "We cannot separate the fungal signal from root signal in confocal microscopy of soil fungi.");
      await h.fill(ada, /skills that would help/i, "confocal microscopy");
    });
    await h.soft("first tap after typing a skill ticks the box", async () => {
      const box = ada.getByLabel(/thank-you in the paper/i);
      await box.click();
      await ada.waitForTimeout(300);
      if (!(await box.isChecked())) {
        await box.click();
        throw new Error("the first tap on a checkbox was lost (the skill chip appears on blur and moves the page)");
      }
    });
    await h.step("post it", async () => {
      await h.click(ada, /post and find people/i);
      await ada.waitForURL(/missing-piece\/(?!new)/);
      await h.see(ada, title);
      await h.see(ada, /[1-9]\d* asked/i);
    });
    await h.step("asked person sees it", async () => {
      await h.go(bea, "/missing-piece");
      await h.see(bea, title);
    });
    await h.step("asked person offers help", async () => {
      await h.click(bea, /i can help/i);
      await h.fill(bea, /note \(optional\)/i, "I can show you the stain we use.");
      await h.click(bea, /^offer to help$/i);
      await h.see(bea, /they can now see your offer/i);
    });
    await h.step("author sees the offer and connects (already connected)", async () => {
      await h.go(ada, ada.url().replace(h.WEB, ""));
      await h.see(ada, "I can show you the stain we use.");
      await h.see(ada, /you are connected: open chats/i);
    });
    await h.step("second helper: connect request from the offer", async () => {
      const dee = await h.member("dee");
      await h.go(dee, "/missing-piece");
      const asked = await dee.getByText(title).count();
      if (!asked) throw new Error("dee was not asked (the walk expects a non-connection among the asked)");
      await h.click(dee, /i can help/i);
      await h.click(dee, /^offer to help$/i);
      await h.see(dee, /they can now see your offer/i);
      await h.go(ada, ada.url().replace(h.WEB, ""));
      await h.click(ada, /^connect$/i);
      await h.click(ada, /send request/i);
      await h.see(ada, /request sent/i);
      await h.see(ada, /connect request waiting/i);
      await h.go(dee, "/requests");
      await h.see(dee, h.name("ada"));
    });
    await h.step("author closes and names who helped", async () => {
      await h.click(ada, /close this request/i);
      await h.pick(ada, /who helped/i, h.name("bea"));
      await h.click(ada, /^close request$/i);
      await h.see(ada, /how it ended|did it work/i);
    });
    await h.step("helper is told, request is closed for them", async () => {
      await h.go(bea, "/notifications");
      await h.see(bea, /thank|helped|missing piece/i);
    });
  },

  async Opportunities(h) {
    const [ada, bea] = [await h.member("ada"), await h.member("bea")];
    const title = `Soil fungi field grant ${stamp()}`;
    await h.step("member shares a call", async () => {
      await h.go(ada, "/opportunities");
      await h.tab(ada, /share one/i);
      await h.fill(ada, /^title/i, title);
      await h.fill(ada, /what is it about/i, "Small grants for field work on soil fungi and carbon flux.");
      await h.click(ada, /^share it$/i);
      await h.see(ada, /shared\./i);
    });
    await h.step("another member sees it and picks a team", async () => {
      await h.go(bea, "/opportunities");
      await h.see(bea, title);
      await h.click(bea, /find a team/i);
      const sheet = bea.getByRole("dialog");
      await sheet.getByRole("checkbox").first().check();
      await h.click(bea, /^invite 1$/i);
      await h.see(bea, /team group is ready/i);
      await h.tab(bea, /your teams/i);
      await h.see(bea, /waiting/i);
    });
    await h.step("invited member joins", async () => {
      let joined = false;
      for (const key of ["ada", "cy", "dee", "eve", "fay"]) {
        const p = await h.member(key);
        await h.go(p, "/opportunities");
        await h.tab(p, /team invites/i);
        if (!(await p.getByText(title).count())) continue;
        await h.click(p, /^(join|accept|yes)/i);
        await h.see(p, /you joined/i);
        joined = true;
        break;
      }
      if (!joined) throw new Error("nobody received the team invite");
      await h.go(bea, "/opportunities");
      await h.tab(bea, /your teams/i);
      await h.see(bea, /joined/i);
    });
  },

  async "Replicate This"(h) {
    const [ada, cy, dee] = [await h.member("ada"), await h.member("cy"), await h.member("dee")];
    const title = `Drought halves hyphal growth ${stamp()}`;
    await h.step("owner posts a challenge", async () => {
      await h.go(ada, "/replicate");
      await h.tab(ada, /new challenge/i);
      await h.fill(ada, /the finding, in one line/i, title);
      await h.fill(ada, /which one/i, "10.5555/walk.example");
      await h.fill(ada, /what exactly should be repeated/i, "Repeat figure 2 with the same soil.");
      await h.click(ada, /post the challenge/i);
      await h.see(ada, /posted\./i);
    });
    for (const [page, key] of [[cy, "cy"], [dee, "dee"]]) {
      await h.step(`${key} reports the same result`, async () => {
        await h.go(page, "/replicate");
        await page.getByRole("link", { name: title }).click();
        await page.waitForURL(/replicate\/./);
        await h.click(page, /report (your|a) result/i);
        await h.fill(page, /what did you do/i, "Repeated with our own soil cores; same effect.");
        await h.click(page, /send report/i);
        await h.see(page, /reported\. thank you/i);
      });
    }
    await h.step("owner sees the badge and answers", async () => {
      await h.go(ada, "/replicate");
      await h.tab(ada, /yours/i);
      await h.see(ada, /replicated/i);
      await ada.getByRole("link", { name: title }).click();
      await h.see(ada, /the result holds up/i);
      await h.click(ada, /^answer$/i);
      await h.fill(ada, /your answer/i, "Thank you both.");
      await h.click(ada, /save|send|post answer/i);
      await h.see(ada, /you answered/i);
    });
  },
};

export default flows;

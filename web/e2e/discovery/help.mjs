// Second Opinion: ask, a teammate claims it and answers, the asker accepts.
const flows = {
  async "Second Opinion"(h) {
    const [ada, bea] = [await h.member("ada"), await h.member("bea")];
    const q = `How should we correct soil fungi counts for root autofluorescence? (${h.seed.tag})`;
    await h.step("asks the lab", async () => {
      await h.go(ada, "/second-opinion");
      await h.click(ada, /^ask a question$/i);
      await h.fill(ada, /your question/i, q);
      await h.pick(ada, /ask teammates from/i, h.group("alpha").name);
      await h.click(ada, /send question/i);
      await h.see(ada, q);
    });
    await h.step("teammate sees it and takes it", async () => {
      await h.go(bea, "/second-opinion?tab=help");
      // confidential by default: the list shows nothing of the question until the helper agrees
      await h.gone(bea, "autofluorescence");
      await bea.getByRole("link").filter({ hasText: /confidential question/i }).first().click();
      await h.settle(bea);
      await bea.getByLabel(/i will keep what i read confidential/i).check();
      await h.click(bea, /i.ll answer/i);
      await h.see(bea, /write your answer|your answer/i);
    });
    await h.step("teammate answers", async () => {
      await h.fill(bea, /^your answer/i, "Image an unstained root with the same settings and subtract that signal.");
      await h.click(bea, /send answer/i);
      await h.see(bea, /subtract that signal/i);
    });
    await h.step("asker accepts and says it helped", async () => {
      await h.go(ada, "/second-opinion?tab=mine");
      await ada.getByRole("link").filter({ hasText: "autofluorescence" }).first().click();
      await h.settle(ada);
      await h.see(ada, /subtract that signal/i);
      await h.click(ada, /^accept$/i);
      await ada.getByRole("button", { name: /^accept$/i }).last().click();
      await h.click(ada, /yes, it helped/i);
      await h.see(ada, /thanks noted/i);
    });
  },
};

export default flows;

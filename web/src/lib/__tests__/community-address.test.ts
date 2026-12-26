import { describe, expect, it } from "vitest";
import { COMMUNITY_SLUG, fieldSlug, slugify } from "@/lib/api/questions";

describe("community addresses and field links", () => {
  it("folds accents and keeps other alphabets", () => {
    expect(slugify("Génétique humaine")).toBe("genetique-humaine");
    expect(slugify("Marine Biology")).toBe("marine-biology");
    expect(fieldSlug("遗传学")).toBe("遗传学");
    expect(fieldSlug("Йод आनुवंशिकी")).toBe("йод-आनुवंशिकी");
  });

  it("accepts addresses in any alphabet with the server's lengths", () => {
    for (const ok of ["kelp-lab", "遗传学", "化学", "генетика", "आनुवंशिकी"]) expect(COMMUNITY_SLUG.test(ok), ok).toBe(true);
    for (const bad of ["ab", "-abc", "abc-", "Kelp lab", "a.b", "遗", "👍👍👍"]) expect(COMMUNITY_SLUG.test(bad), bad).toBe(false);
  });
});

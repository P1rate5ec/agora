import { describe, expect, it, vi } from "vitest";
import { findIdentifying, neutralise } from "../identifying";

const kinds = (t: string, known?: string[]) => findIdentifying(t, known).map((f) => [f.kind, f.text]);

describe("details that could identify someone", () => {
  it.each([
    ["Dr. Jane Boss told me to stop.", "name", "Dr. Jane Boss"],
    ["My supervisor Müller wants my slot.", "name", "Müller"],
    ["Then Priya Raman took over the data.", "name", "Priya Raman"],
    ["I work at the University of Example on soil.", "institution", "University of Example"],
    ["The Smith Lab has eleven people.", "institution", "Smith Lab"],
    ["Everyone at EPFL knows.", "institution", "EPFL"],
    ["Write to me at a.b@uni.edu please", "contact", "a.b@uni.edu"],
    ["See www.example.org/people for it", "contact", "www.example.org/people"],
    ["My number is +1 416 555 0100.", "contact", "+1 416 555 0100"],
    ["It is 0000-0002-1825-0097 there", "contact", "0000-0002-1825-0097"],
    ["The meeting on 12 March 2026 went badly", "date", "12 March 2026"],
    ["It happened on 2026-03-12 again", "date", "2026-03-12"],
    ["The paper doi.org/10.1234/abc.55 is mine", "reference", "doi.org/10.1234/abc.55"],
    ["We called it “Bloom timing under warming” last year", "reference", "“Bloom timing under warming”"],
    ["I moved here from Lagos for this", "place", "Lagos"],
  ])("%s", (text, kind, found) => {
    expect(kinds(text)).toContainEqual([kind, found]);
  });
  it.each([
    "My supervisor wants to move me off my first-author paper and give it to a new postdoc.",
    "I am a PhD student. They said HR would not help. When I asked, it got worse.",
    "The PI said no. My contract ends soon and I do not know what to do. Should I leave?",
    "In March we agreed on the order. After that, nothing.",
  ])("leaves ordinary sentences alone: %s", (text) => {
    expect(kinds(text)).toEqual([]);
  });
  it("finds the writer's own name and the people they keep out, in any case", () => {
    expect(kinds("ask bose or ada about it", ["Ada Moreau", "Dr S. Bose", "uni.edu"])).toEqual([["name", "bose"], ["name", "ada"]]);
  });
  it("reports each stretch once, in order, and replaces exactly that stretch", () => {
    const t = "Dr. Jane Boss and Dr. Jane Boss again";
    const [a, b, ...rest] = findIdentifying(t);
    expect(rest).toEqual([]);
    expect(neutralise(t, b!)).toBe("Dr. Jane Boss and someone again");
    expect(neutralise(neutralise(t, b!), a!)).toBe("someone and someone again");
    expect(neutralise("changed meanwhile", a!)).toBe("changed meanwhile");
  });
  it("sends nothing and stores nothing, and copes with long text", () => {
    const f = vi.spyOn(globalThis, "fetch");
    const t0 = performance.now();
    findIdentifying("Jane Boss at Example University wrote aaaa-aaaa-aaaa ".repeat(80));
    expect(performance.now() - t0).toBeLessThan(1500);
    expect(f).not.toHaveBeenCalled();
    expect(localStorage.length + sessionStorage.length).toBe(0);
    f.mockRestore();
  });
});

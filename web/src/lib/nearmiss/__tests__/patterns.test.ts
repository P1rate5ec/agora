import { describe, expect, it } from "vitest";
import { isUsable, matches } from "../patterns";

// The same table runs against the Python matcher in services/tests/nearmiss/test_review.py: keep them equal.
const TABLE: [string, string, boolean][] = [
  ["rm *-rf", "then RM  -rf /", true], ["rm *-rf", "rm\n-rf", false], ["###-####", "call 555-0199 now", true],
  ["###-####", "call 55a-0199 now", false], ["k?y=", "the KEY= part", true], ["what\\?", "so what? yes", true],
  ["what\\?", "so whats", false], ["*abc*", "xxabcxx", true], ["a**b**c", "a--b--c", true], ["abc", "ab c", false],
  ["é#x", "É9X", true], ["(.*)+$", "aaaa", false],
];

describe("patterns from other teams", () => {
  it.each(TABLE)("%s on %j is %s", (p, t, want) => expect(matches(p, t)).toBe(want));

  it("needs three ordinary characters", () => {
    expect(["***", "?#*", "ab*", "a b "].map(isUsable)).toEqual([false, false, false, false]);
    expect(["abc", "a*b*c", "\\*\\*\\*"].map(isUsable)).toEqual([true, true, true]);
  });

  it("cannot be made to hang", () => {
    const start = performance.now();
    matches(`${"*a".repeat(90)}~`, "a".repeat(20_000));
    matches(`${".?".repeat(40)}~`, "a.".repeat(10_000));
    matches(".*.*.*~", "a ".repeat(10_000));
    expect(performance.now() - start).toBeLessThan(2000);
  });
});

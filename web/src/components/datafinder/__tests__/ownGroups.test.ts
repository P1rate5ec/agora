import { expect, it } from "vitest";
import { ownGroups } from "../ownGroups";

it("leaves out rooms made for one paper or one conversation", () => {
  const all = ["group", "paper_room", "team", "discuss", "interview", "ai_room", "datafinder_conversation", "coop"].map((kind) => ({ kind }));
  expect(ownGroups(all).map((g) => g.kind)).toEqual(["group", "team", "coop"]);
});

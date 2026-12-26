import { describe, expect, it } from "vitest";
import { isEditorRoute, isFillRoute, widthFor } from "@/lib/layout";

describe("route layout (S10 widths, full-screen editors)", () => {
  it("gives each route family its content width", () => {
    expect(widthFor("/home")).toBe("rail");
    expect(widthFor("/questions/ask")).toBe("form");
    expect(widthFor("/chats/g_1")).toBe("feed");
    expect(widthFor("/tools")).toBe("wide");
    expect(widthFor("/missing-piece/new")).toBe("tool");
  });

  it("marks only the full-screen editors, where phones hide the bottom nav", () => {
    for (const p of ["/profile/edit", "/profile/avatar", "/questions/ask", "/questions/communities/new"]) expect(isEditorRoute(p)).toBe(true);
    for (const p of ["/profile", "/profile/u_lin", "/questions", "/questions/q_1", "/home", "/chats/g_1/manage"]) expect(isEditorRoute(p)).toBe(false);
  });
});

it("only an open conversation fills the window", () => {
  expect(isFillRoute("/chats/open")).toBe(true);
  expect(isEditorRoute("/chats/open")).toBe(true);
  for (const p of ["/chats", "/chats/g_1", "/chats/open/x"]) expect(isFillRoute(p)).toBe(false);
});

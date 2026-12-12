import { describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ThemeToggle, readTheme } from "../ThemeToggle";
import { PageHeader, sectionFor } from "../ui";
import { chooseOption } from "@/test/select";

describe("ThemeToggle", () => {
  it("offers System / Dusk / Light / Sumi and applies the choice to <html data-theme>", async () => {
    document.documentElement.removeAttribute("data-theme");
    const user = userEvent.setup();
    render(<ThemeToggle />);
    const select = screen.getByLabelText("Theme");
    await user.click(select);
    expect(screen.getAllByRole("option").map((o) => o.querySelector(".kit-option-text")?.textContent)).toEqual(["System", "Dusk", "Light", "Sumi"]);
    await chooseOption(select, "sumi", user);
    expect(document.documentElement.getAttribute("data-theme")).toBe("sumi");
    expect(window.localStorage.getItem("agora.theme")).toBe("sumi");
    await chooseOption(select, "dark", user);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    await chooseOption(select, "system", user);
    expect(document.documentElement.hasAttribute("data-theme")).toBe(false);
  });

  it("keeps a stored choice and does not clear it on mount", async () => {
    window.localStorage.setItem("agora.theme", "light");
    document.documentElement.setAttribute("data-theme", "light");
    render(<ThemeToggle />);
    await waitFor(() => expect(screen.getByLabelText("Theme")).toHaveAttribute("data-value", "light"));
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(window.localStorage.getItem("agora.theme")).toBe("light");
    document.documentElement.removeAttribute("data-theme");
  });

  it("reads 'dusk' as Dusk and unknown values as system", () => {
    expect(readTheme("dusk")).toBe("dark");
    expect(readTheme("neon")).toBe("system");
    expect(readTheme(null)).toBe("system");
  });
});

describe("PageHeader", () => {
  it("knows each path's section (for the top-bar title), and renders one H1 with no eyebrow or breadcrumb (S1)", () => {
    expect(sectionFor("/discover")).toMatchObject({ n: "02", label: "Discover", glyph: "seek" });
    expect(sectionFor("/chats/g1")).toMatchObject({ n: "05", label: "Chats" });
    expect(sectionFor("/questions/q1")).toMatchObject({ n: "04", label: "Q&A", glyph: "question" });
    expect(sectionFor("/notifications")?.glyph).toBe("report");
    expect(sectionFor("/vault")).toMatchObject({ n: "·", label: "Trust and deals", glyph: "storehouse" });
    expect(sectionFor("/nowhere")).toBeNull();
    render(<PageHeader title="Discover" subtitle="People whose work fits yours." />);
    expect(screen.getByRole("heading", { level: 1, name: "Discover" })).toBeInTheDocument();
    expect(screen.getAllByText("Discover")).toHaveLength(1);
    expect(document.querySelector(".rule, .crumbs")).toBeNull();
  });
});

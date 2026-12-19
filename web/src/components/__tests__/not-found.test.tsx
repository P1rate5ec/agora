// One main landmark per page: the not-found message is a <main> on its own and a plain block inside the app shell.
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import NotFound from "@/app/not-found";
import AppNotFound from "@/app/(app)/not-found";

describe("not found", () => {
  it("is the page's main landmark when it stands alone", () => {
    render(<NotFound />);
    expect(screen.getByRole("main")).toHaveTextContent("Page not found");
  });
  it("adds no second main inside the app shell", () => {
    render(<main id="main"><AppNotFound /></main>);
    expect(screen.getAllByRole("main")).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Help centre" })).toHaveAttribute("href", "/help");
  });
});

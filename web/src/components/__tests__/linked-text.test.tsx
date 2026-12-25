import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { LinkedText } from "../LinkedText";
import { CodeText } from "../CodeBlock";

const links = (text: string) => {
  const { container, unmount } = render(<p><LinkedText text={text} /></p>);
  const out = [...container.querySelectorAll("a")].map((a) => a.getAttribute("href"));
  expect(container.textContent).toBe(text); // nothing is added to or dropped from what was written
  unmount();
  return out;
};

describe("links in members' text", () => {
  it("makes web addresses clickable and leaves the sentence's punctuation out", () => {
    expect(links("See https://doi.org/10.1000/x, then http://example.org/a.")).toEqual(["https://doi.org/10.1000/x", "http://example.org/a"]);
    expect(links("(as in https://example.org/wiki/Cell_(biology))")).toEqual(["https://example.org/wiki/Cell_(biology)"]);
  });

  it("opens in a new tab without passing on who or where the reader is", () => {
    render(<LinkedText text="https://example.org" />);
    const a = screen.getByRole("link");
    expect(a).toHaveAttribute("rel", "noopener noreferrer nofollow ugc");
    expect(a).toHaveAttribute("target", "_blank");
  });

  it("links only http and https, never markup or an address with a user name in it", () => {
    expect(links("javascript:alert(1) data:text/html,x mailto:a@example.org www.example.org")).toEqual([]);
    expect(links("https://bank.example@evil.example.net/")).toEqual([]);
    expect(links('<a href="https://example.org">x</a>')).toEqual(["https://example.org/"]);
    const { container } = render(<LinkedText text={'<img src=x onerror="alert(1)">'} />);
    expect(container.querySelector("img")).toBeNull();
  });

  it("keeps the brackets the address opened and no more", () => {
    expect(links("[see https://example.org/a[1]] and https://example.org/{x}}.")).toEqual(["https://example.org/a[1]", "https://example.org/%7Bx%7D"]);
  });

  it("stays quick for an address followed by thousands of brackets", () => {
    const text = `https://a.co/${")".repeat(100_000)}`;
    const t = performance.now();
    expect(links(text)).toEqual(["https://a.co/"]);
    expect(performance.now() - t).toBeLessThan(2000);
  });

  it("works in posts but not inside code", () => {
    const { container } = render(<CodeText text={"read https://example.org and `https://in.code.example`"} />);
    expect([...container.querySelectorAll("a")].map((a) => a.textContent)).toEqual(["https://example.org"]);
  });
});

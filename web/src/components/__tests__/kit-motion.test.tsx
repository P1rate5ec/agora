import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { BottomSheet } from "../kit/BottomSheet";
import { Toaster, clearToasts, toast } from "../kit/Toast";
import { reveal } from "../kit/Skeleton";
import { Async } from "../ui";

/** A fake Web Animations API: jsdom has none, so exits are skipped there unless a test installs one. */
type Fake = { finish: () => void; frames: Keyframe[] };
let anims: Fake[] = [];
function installAnimate() {
  anims = [];
  const animate = vi.fn(function (this: Element, frames: Keyframe[]) {
    const target = new EventTarget();
    const a = Object.assign(target, {
      frames, cancel: vi.fn(), finish: () => target.dispatchEvent(new Event("finish")),
    });
    anims.push(a);
    return a as unknown as Animation;
  });
  Object.defineProperty(Element.prototype, "animate", { value: animate, configurable: true, writable: true });
}
function removeAnimate() { delete (Element.prototype as { animate?: unknown }).animate; }

function Sheet() {
  const [open, setOpen] = useState(false);
  const [who, setWho] = useState<string | null>(null);
  return (
    <>
      <button type="button" onClick={() => { setWho("Lin"); setOpen(true); }}>Open</button>
      <BottomSheet open={open} onClose={() => { setOpen(false); setWho(null); }} title="Connect">
        <p>Note to {who}</p>
      </BottomSheet>
    </>
  );
}

describe("motion: sheet exit", () => {
  afterEach(() => { removeAnimate(); });

  it("leaves at once where the Web Animations API is missing (unit tests, old engines)", async () => {
    const user = userEvent.setup();
    render(<Sheet />);
    await user.click(screen.getByRole("button", { name: "Open" }));
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(document.querySelector(".kit-sheet")).toBeNull();
  });

  it("plays a short exit with the last content, inert and hidden, then unmounts; focus goes back at once", async () => {
    installAnimate();
    const user = userEvent.setup();
    render(<Sheet />);
    const opener = screen.getByRole("button", { name: "Open" });
    await user.click(opener);
    await user.click(screen.getByRole("button", { name: "Close" }));
    // Not a dialog any more for assistive tech, but still drawn with the content it had (the caller cleared `who`).
    expect(screen.queryByRole("dialog")).toBeNull();
    const layer = document.querySelector(".kit-sheet-layer")!;
    expect(layer).toHaveAttribute("aria-hidden", "true");
    expect(layer).toHaveAttribute("inert");
    expect(layer).toHaveTextContent("Note to Lin");
    expect(opener).toHaveFocus();
    expect(document.body.style.overflow).toBe("");
    // Transform/opacity only.
    for (const a of anims) for (const f of a.frames) expect(Object.keys(f).every((k) => ["transform", "opacity", "offset"].includes(k))).toBe(true);
    act(() => anims.forEach((a) => a.finish()));
    expect(document.querySelector(".kit-sheet-layer")).toBeNull();
  });

  it("skips the exit under reduced motion", async () => {
    installAnimate();
    document.documentElement.setAttribute("data-motion", "reduce");
    try {
      const user = userEvent.setup();
      render(<Sheet />);
      await user.click(screen.getByRole("button", { name: "Open" }));
      await user.click(screen.getByRole("button", { name: "Close" }));
      expect(document.querySelector(".kit-sheet-layer")).toBeNull();
    } finally {
      document.documentElement.removeAttribute("data-motion");
    }
  });
});

describe("motion: toast exit", () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { clearToasts(); removeAnimate(); vi.useRealTimers(); });

  it("a replaced toast fades out as a hidden copy while the new one is announced", () => {
    installAnimate();
    render(<Toaster />);
    act(() => { toast("First"); });
    act(() => { toast("Second"); });
    const ghost = document.querySelector(".kit-toast.is-leaving")!;
    expect(ghost).toHaveTextContent("First");
    expect(ghost.closest("[aria-hidden='true']")).not.toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("Second");
    expect(screen.getByRole("status")).not.toHaveTextContent("First");
    act(() => { vi.advanceTimersByTime(200); });
    expect(document.querySelector(".kit-toast.is-leaving")).toBeNull();
  });

  it("no copy is kept without the Web Animations API", () => {
    render(<Toaster />);
    act(() => { toast("First"); });
    act(() => { toast("Second"); });
    expect(document.querySelector(".kit-toast.is-leaving")).toBeNull();
  });
});

describe("motion: skeleton to content", () => {
  it("reveal() marks DOM elements and fragments of them, and leaves components alone", () => {
    const Comp = () => <p>c</p>;
    const { container } = render(<>{reveal(<ul className="list"><li>a</li></ul>)}{reveal(<><p>x</p><p>y</p></>)}{reveal(<Comp />)}</>);
    expect(container.querySelector("ul")).toHaveClass("list", "kit-reveal");
    expect([...container.querySelectorAll("p")].map((p) => p.classList.contains("kit-reveal"))).toEqual([true, true, false]);
  });

  it("Async fades in content that replaced a skeleton, but not data that was already there", () => {
    const loading = { data: undefined as string[] | undefined, error: null, loading: true };
    const { rerender, container } = render(<Async state={loading}>{(d) => <ul>{d.map((x) => <li key={x}>{x}</li>)}</ul>}</Async>);
    expect(container.querySelector("[aria-busy='true']")).not.toBeNull();
    rerender(<Async state={{ data: ["a"], error: null, loading: false }}>{(d) => <ul>{d.map((x) => <li key={x}>{x}</li>)}</ul>}</Async>);
    expect(container.querySelector("ul")).toHaveClass("kit-reveal");
    const cached = render(<Async state={{ data: ["b"], error: null, loading: false }}>{(d) => <ul>{d.map((x) => <li key={x}>{x}</li>)}</ul>}</Async>);
    expect(cached.container.querySelector("ul")).not.toHaveClass("kit-reveal");
  });
});

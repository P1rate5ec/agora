import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { BottomSheet } from "../kit/BottomSheet";
import { Toaster, clearToasts, toast } from "../kit/Toast";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));

function Harness({ onClose }: { onClose?: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>Open sheet</button>
      <BottomSheet open={open} onClose={() => { onClose?.(); setOpen(false); }} title="Connect with Lin" description="Add a note"
        footer={<button type="button">Send</button>}>
        <label htmlFor="note">Note</label><input id="note" />
      </BottomSheet>
    </>
  );
}

describe("BottomSheet", () => {
  it("opens as a labelled modal dialog, traps focus, locks scroll, closes on Escape and returns focus", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const opener = screen.getByRole("button", { name: "Open sheet" });
    await user.click(opener);
    const dialog = screen.getByRole("dialog", { name: "Connect with Lin" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveAccessibleDescription("Add a note");
    expect(document.body.style.overflow).toBe("hidden");
    // Focus starts inside (the close button) and Tab cycles within the sheet.
    expect(screen.getByRole("button", { name: "Close" })).toHaveFocus();
    await user.tab();
    expect(screen.getByLabelText("Note")).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("button", { name: "Send" })).toHaveFocus();
    await user.tab();
    expect(screen.getByRole("button", { name: "Close" })).toHaveFocus();
    await user.tab({ shift: true });
    expect(screen.getByRole("button", { name: "Send" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.body.style.overflow).toBe("");
    expect(opener).toHaveFocus();
  });

  it("closes from the close button and from a backdrop tap", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(<Harness onClose={onClose} />);
    await user.click(screen.getByRole("button", { name: "Open sheet" }));
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Open sheet" }));
    await user.click(screen.getByTestId("sheet-backdrop"));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("closes when the header is dragged down past the threshold, not on a short drag", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(screen.getByRole("button", { name: "Open sheet" }));
    const head = screen.getByRole("heading", { name: "Connect with Lin" }).closest(".kit-sheet-head")!;
    const drag = (to: number) => {
      fireEvent.pointerDown(head, { pointerId: 1, clientX: 100, clientY: 100, button: 0, pointerType: "touch" });
      fireEvent.pointerMove(head, { pointerId: 1, clientX: 100, clientY: 100 + to / 2, pointerType: "touch" });
      fireEvent.pointerMove(head, { pointerId: 1, clientX: 100, clientY: 100 + to, pointerType: "touch" });
      fireEvent.pointerUp(head, { pointerId: 1, clientX: 100, clientY: 100 + to, pointerType: "touch" });
    };
    drag(20);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    drag(160);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("Toast", () => {
  afterEach(() => { clearToasts(); vi.useRealTimers(); });

  it("shows a snackbar in a polite live region and runs Undo once", async () => {
    const user = userEvent.setup();
    const undo = vi.fn();
    render(<Toaster />);
    act(() => { toast.undo("Post hidden", undo); });
    const region = screen.getByRole("status");
    expect(region).toHaveTextContent("Post hidden");
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(undo).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("Post hidden")).toBeNull();
  });

  it("closes by itself after its duration, errors are assertive, and Dismiss closes at once", async () => {
    vi.useFakeTimers();
    render(<Toaster />);
    act(() => { toast({ message: "Saved", duration: 1000 }); toast({ message: "Could not send", tone: "error", duration: 0 }); });
    expect(screen.getByRole("alert")).toHaveTextContent("Could not send");
    act(() => { vi.advanceTimersByTime(1200); });
    expect(screen.queryByText("Saved")).toBeNull();
    expect(screen.getByText("Could not send")).toBeInTheDocument(); // duration 0 stays
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByText("Could not send")).toBeNull();
  });
});

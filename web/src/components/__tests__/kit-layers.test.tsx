// Review C3: Escape in a Select inside a sheet, or in a sheet over a sheet, closed every layer (and lost drafts).
import { useState } from "react";
import { render, screen, fireEvent, act } from "@testing-library/react";
import { BottomSheet } from "@/components/kit/BottomSheet";
import { Select } from "@/components/kit/Select";

function WithSelect() {
  const [open, setOpen] = useState(true);
  return (
    <BottomSheet open={open} onClose={() => setOpen(false)} title="Report this post">
      <label htmlFor="r">Reason</label>
      <Select id="r" value="spam" onChange={() => {}} options={[{ value: "spam", label: "Spam" }, { value: "abuse", label: "Abuse" }]} />
      <textarea defaultValue="draft details" />
    </BottomSheet>
  );
}

function Nested() {
  const [a, setA] = useState(true);
  const [b, setB] = useState(false);
  return (
    <BottomSheet open={a} onClose={() => setA(false)} title="Outer">
      <button onClick={() => setB(true)}>open inner</button>
      <button>outer-two</button>
      <BottomSheet open={b} onClose={() => setB(false)} title="Inner">
        <button>inner-one</button>
        <button>inner-two</button>
      </BottomSheet>
    </BottomSheet>
  );
}

it("Escape on an open Select inside a sheet closes the Select only", async () => {
  render(<WithSelect />);
  await act(async () => {});
  fireEvent.click(screen.getByRole("combobox"));
  await act(async () => {});
  const lb = screen.getByRole("listbox");
  (lb.querySelector("[role=option]") as HTMLElement | null)?.focus?.();
  fireEvent.keyDown(document.activeElement ?? lb, { key: "Escape" });
  await act(async () => {});
  expect(screen.queryByRole("listbox")).toBeNull();
  expect(screen.getByRole("dialog", { name: "Report this post" })).toBeTruthy();
  expect(screen.getByDisplayValue("draft details")).toBeTruthy();
  // A second Escape closes the sheet.
  fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
  await act(async () => {});
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("nested sheets: Tab stays in the inner sheet and Escape closes one layer at a time", async () => {
  render(<Nested />);
  await act(async () => {});
  fireEvent.click(screen.getByText("open inner"));
  await act(async () => {});
  screen.getByText("inner-two").focus();
  fireEvent.keyDown(document.activeElement!, { key: "Tab" });
  expect(document.activeElement?.closest("[role=dialog]")?.querySelector("h2")?.textContent).toBe("Inner");
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  await act(async () => {});
  expect(screen.queryByText("inner-one")).toBeNull();
  expect(screen.getByText("outer-two")).toBeTruthy();
  fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
  await act(async () => {});
  expect(screen.queryByText("outer-two")).toBeNull();
});

import { act, fireEvent } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";

/** Picks an option of a kit <Select> (or <TimeField>) by value: opens the combobox, clicks the option. The kit
 * replacement for `user.selectOptions(select, value)`. Pass `user` from userEvent.setup(), or omit it to use
 * fireEvent (for tests with fake timers). */
export async function chooseOption(combobox: HTMLElement, value: string, user?: UserEvent | typeof import("@testing-library/user-event").default): Promise<void> {
  if (combobox.getAttribute("role") !== "combobox") throw new Error(`chooseOption: ${combobox.outerHTML.slice(0, 80)} is not a kit Select`);
  if (combobox.getAttribute("aria-expanded") !== "true") {
    if (user) await user.click(combobox); else act(() => { fireEvent.click(combobox); });
  }
  const list = document.getElementById(combobox.getAttribute("aria-controls") ?? "");
  const opt = list && [...list.querySelectorAll<HTMLElement>("[role=option]")].find((o) => o.dataset.value === value);
  if (!opt) {
    const have = list ? [...list.querySelectorAll<HTMLElement>("[role=option]")].map((o) => o.dataset.value).join(", ") : "no listbox";
    throw new Error(`chooseOption: no option "${value}" (have: ${have})`);
  }
  if (user) await user.click(opt); else act(() => { fireEvent.click(opt); });
}

/** The current value of a kit Select. */
export const selectValue = (combobox: HTMLElement) => combobox.getAttribute("data-value");

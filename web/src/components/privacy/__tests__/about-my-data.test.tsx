import { beforeEach, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { AboutMyData } from "../AboutMyData";

beforeEach(() => { setMockMode(true); resetMock(); });

it("tells a member, feature by feature, what is kept, who sees it, how long, and what deletion does", async () => {
  render(<AboutMyData />);
  await userEvent.click(screen.getByRole("button", { name: /What Agora knows about you/ }));
  const sheet = screen.getByRole("dialog", { name: "What Agora knows about you" });
  const chats = (await within(sheet).findByText("Chats")).closest("details") as HTMLElement;
  for (const label of ["What we keep", "Who sees it", "How long", "When you delete your account"]) {
    expect(within(chats).getByText(label)).toBeInTheDocument();
  }
  expect(within(chats).getByText(/stay in the chats they were sent to, without your name/)).toBeInTheDocument();
});

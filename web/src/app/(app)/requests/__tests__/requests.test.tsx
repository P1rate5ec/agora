import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { mockDb, resetMock } from "@/lib/api/mock/router";
import { requests } from "@/lib/api";
import { Toaster, clearToasts } from "@/components/kit";
import RequestsPage from "../page";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/requests", useSearchParams: () => new URLSearchParams() }));

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { clearToasts(); vi.restoreAllMocks(); });

const page = () => render(<><Toaster /><RequestsPage /></>);

describe("Requests tabs", () => {
  it("shows pending counts on Incoming and Sent", async () => {
    page();
    await screen.findByText("Sofía Ramírez");
    expect(screen.getByRole("tab", { name: /Incoming/ })).toHaveTextContent("1");
    expect(screen.getByRole("tab", { name: /Sent/ })).toHaveTextContent("1");
    // Waiting on others is a quiet total, not an alert badge (M28).
    expect(screen.getByRole("tab", { name: /Sent/ }).querySelector(".kit-tab-count")).toHaveClass("is-neutral");
    expect(screen.getByRole("tab", { name: /Incoming/ }).querySelector(".kit-tab-count")).not.toHaveClass("is-neutral");
  });

  it("decline waits for the undo toast; Undo keeps the request and sends nothing", async () => {
    const decline = vi.spyOn(requests, "decline");
    const user = userEvent.setup();
    page();
    await screen.findByText("Sofía Ramírez");
    await user.click(screen.getByRole("button", { name: "Decline" }));
    expect(await screen.findByText("Declined Sofía Ramírez's request.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Sofía Ramírez" })).toBeNull();
    expect(screen.getByText("No requests waiting")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(screen.getByRole("link", { name: "Sofía Ramírez" })).toBeInTheDocument();
    expect(decline).not.toHaveBeenCalled();
  });

  it("a waiting decline is sent when the member leaves", async () => {
    const user = userEvent.setup();
    const { unmount } = page();
    await screen.findByText("Sofía Ramírez");
    await user.click(screen.getByRole("button", { name: "Decline" }));
    unmount();
    await vi.waitFor(() => expect(mockDb().requests.find((r) => r.id === "r1")?.status).toBe("declined"));
  });

  it("accepting celebrates and offers Message into the new chat", async () => {
    const user = userEvent.setup();
    page();
    await screen.findByText("Sofía Ramírez");
    await user.click(screen.getByRole("button", { name: "Accept" }));
    expect(await screen.findByRole("link", { name: "Message" })).toHaveAttribute("href", "/chats?c=dm%3A12%2C31%2C99");
    expect(screen.getByText("You and Sofía Ramírez are connected.")).toBeInTheDocument();
  });

  it("Sent: withdraw with undo; Connections: Message links", async () => {
    const user = userEvent.setup();
    page();
    await screen.findByText("Sofía Ramírez");
    await user.click(screen.getByRole("tab", { name: /Sent/ }));
    expect(await screen.findByText("Kwame Mensah")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Withdraw" }));
    expect(await screen.findByText("Withdrew your request to Kwame Mensah.")).toBeInTheDocument();
    expect(screen.getByText("Nothing sent yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Discover people" })).toHaveAttribute("href", "/discover");
    await user.click(screen.getByRole("tab", { name: /Connections/ }));
    const panel = await screen.findByRole("tabpanel");
    expect(await within(panel).findByRole("link", { name: "Message Lin Haoran" })).toHaveAttribute("href", "/chats?c=dm%3A12%2C31%2C99");
  });

  it("empty Incoming points to Discover", async () => {
    mockDb().requests = [];
    page();
    expect(await screen.findByText("No requests waiting")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Discover people" })).toHaveAttribute("href", "/discover");
  });
});

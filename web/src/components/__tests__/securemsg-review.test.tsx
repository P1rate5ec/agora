import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createHash } from "node:crypto";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { mockSecureServer, resetSecuremsg } from "@/lib/api/mock/securemsg";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { devSession, setSession } from "@/lib/auth/session";
import { SecureDevice } from "@/lib/securemsg/client";
import { closeDb } from "@/lib/securemsg/db";
import { savedDevice } from "@/lib/securemsg/enroll";
import { setKdfCostForTests } from "@/lib/securemsg/kdf";
import { photoMatches, safetyQr } from "@/lib/securemsg/qr";
import { DataControlsSection } from "../privacy/DataControls";
import SecureMessagesPage from "@/app/(app)/secure/page";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/secure", useSearchParams: () => new URLSearchParams() }));
const PASS = "ada passphrase 456 long";
const PQ = "agora-e2e/v1" as const;
beforeEach(() => { vi.restoreAllMocks(); setMockMode(true); resetMock(); resetSecuremsg({ pq: true }); setKdfCostForTests({ m: 32, t: 1, p: 1 }); setSession(devSession("u_ada")); });
afterEach(async () => { vi.unstubAllGlobals(); await closeDb(); });
const device = (userId: string) => SecureDevice.create({ api: mockSecureServer().apiFor(userId), userId, mode: PQ, passphrase: PASS, name: "Laptop" });
async function unlock(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText("Passphrase"), PASS);
  await user.click(screen.getByRole("button", { name: "Unlock" }));
  await screen.findByRole("button", { name: "New conversation" }, { timeout: 10_000 });
}

describe("Secure messages: text, codes and leaving", () => {
  it("unsent text is still there after locking; hostile text stays text; a very long message is folded", async () => {
    const lin = await device("u_lin");
    (await device("u_ada")).close();
    const user = userEvent.setup();
    render(<AuthProvider><SecureMessagesPage /></AuthProvider>);
    await unlock(user);
    const { thread } = await lin.openDirect({ user_id: "u_ada", display_name: "Ada" });
    await lin.send(thread, `<img src=x onerror="alert(1)"><a href="javascript:alert(2)">click</a>${"\n".repeat(300)}the end`);
    await user.click(screen.getByRole("button", { name: "Check for messages" }));
    await user.click(await screen.findByRole("button", { name: /Lin Haoran/ }));
    const region = await screen.findByRole("region", { name: /Conversation with Lin/ });
    expect(await within(region).findByText(/<img src=x onerror/)).toBeInTheDocument();
    expect(region.querySelector("img[src='x'], a[href^='javascript']")).toBeNull();
    expect(within(region).queryByText(/the end/)).toBeNull();
    await user.click(within(region).getByRole("button", { name: "Show the whole message" }));
    expect(within(region).getByText(/the end/)).toBeInTheDocument();
    await user.type(within(region).getByLabelText("Message"), "half a thought");
    await user.click(screen.getByRole("button", { name: "Lock" }));
    await unlock(user);
    await user.click(await screen.findByRole("button", { name: /Lin Haoran/ }));
    expect(await screen.findByLabelText("Message")).toHaveValue("half a thought");
  }, 60_000);

  it("a set-up that lost its connection goes on from the unlock screen, as the same device", async () => {
    const real = mockSecureServer().apiFor("u_ada");
    await expect(SecureDevice.create({ api: { ...real, register: async (b) => { await real.register(b); throw Object.assign(new Error("x"), { status: 0 }); } }, userId: "u_ada", mode: PQ, passphrase: PASS })).rejects.toThrow(/kept in this browser/);
    render(<AuthProvider><SecureMessagesPage /></AuthProvider>);
    await unlock(userEvent.setup());
    expect(mockSecureServer().devices().map((d) => d.state)).toEqual(["active"]);
  }, 60_000);

  it("deleting the account now also removes the locked messages in this browser", async () => {
    (await device("u_ada")).close();
    const user = userEvent.setup();
    render(<AuthProvider><DataControlsSection /></AuthProvider>);
    await user.click(await screen.findByRole("button", { name: /Delete your account/ }));
    await user.click(screen.getByRole("button", { name: /Delete now/ }));
    await user.type(screen.getByLabelText(/type DELETE to confirm/), "DELETE");
    expect(await savedDevice("u_ada")).not.toBeNull();
    await user.click(screen.getByRole("button", { name: "Delete my account now" }));
    await waitFor(async () => expect(await savedDevice("u_ada")).toBeNull());
  }, 60_000);

  it("a scheduled deletion says that the messages stay here, and offers to remove them", async () => {
    (await device("u_ada")).close();
    const user = userEvent.setup();
    render(<AuthProvider><DataControlsSection /></AuthProvider>);
    await user.click(await screen.findByRole("button", { name: /Delete your account/ }));
    await user.click(screen.getByRole("button", { name: /Delete in 30 days/ }));
    expect(await screen.findByText(/stay here, locked, until you remove them/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove them from this browser" }));
    await user.click(await screen.findByRole("button", { name: "Remove" }));
    expect(await screen.findByText("Removed from this browser.")).toBeInTheDocument();
    expect(await savedDevice("u_ada")).toBeNull();
  }, 60_000);

  it("the safety code is the one an independent reader (jsQR) decoded to these digits, and a photo is compared exactly", async () => {
    const digits = "0123456789".repeat(6);
    const rows = safetyQr(digits.replace(/(.{5})(?=.)/g, "$1 ")).map((r) => r.map((x) => (x ? 1 : 0)).join("")).join("\n");
    expect(createHash("sha256").update(rows).digest("hex")).toBe("ad9c8c76f174d94fdf2c029c25b2952936b3ed5059641fc433955fb311c68774");
    expect(() => safetyQr("12345")).toThrow();
    let seen: string[] = [];
    vi.stubGlobal("createImageBitmap", async () => ({ close() {} }));
    vi.stubGlobal("BarcodeDetector", class { async detect() { return seen.map((rawValue) => ({ rawValue })); } });
    const photo = new Blob([]);
    for (const [found, want] of [[[digits], true], [["1" + digits.slice(1)], false], [[], null], [["https://example.org"], null], [[digits, "9".repeat(60)], null]] as const) {
      seen = [...found];
      expect(await photoMatches(photo, digits)).toBe(want);
    }
  });
});

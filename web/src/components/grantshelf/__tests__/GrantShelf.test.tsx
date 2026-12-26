import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { axeViolations } from "@/test/axe";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { grantshelfMock } from "@/lib/api/mock/grantshelf";
import { vaultMock } from "@/lib/api/mock/vault";
import { grantshelf, type LentLoan } from "@/lib/api/grantshelf";
import { AuthProvider } from "@/lib/auth/AuthProvider";
import { devSession, setSession } from "@/lib/auth/session";
import { closeKeystore } from "@/lib/keystore/keystore";
import * as crypto from "@/lib/vault/crypto";
import { fingerprint, formatFingerprint } from "@/lib/vault/fingerprint";
import GrantShelfPage from "@/app/(app)/grant-shelf/page";

let query = "";
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/grant-shelf", useSearchParams: () => new URLSearchParams(query) }));
const PASS = "long passphrase";
const GRANT = { funder: "NSERC", scheme: "Discovery", year: 2024, field: "Biology", outcome: "funded", score_band: null, audience: { scope: "everyone" }, show_lender: "anonymous" };
const as = (who: string, method: string, path: string, body?: unknown) => {
  const r = grantshelfMock(method, `/grantshelf${path}`, body, who);
  if (r.status) throw new Error(`${r.status} ${r.error}`);
  return r.out as Record<string, unknown> & { id: string };
};

beforeEach(async () => {
  setMockMode(true);
  resetMock();
  query = "";
  setSession(devSession("u_ada"));
  await crypto.forgetWrappedIdentity("u_ada");
});
afterEach(async () => { vi.restoreAllMocks(); await closeKeystore(); });

/** Ada has a vault key in this browser and types her passphrase. */
async function openPage(tab: string) {
  const ada = await crypto.generateIdentity();
  await crypto.saveWrappedIdentity("u_ada", await crypto.exportIdentity(ada, PASS, 1000));
  vaultMock("PUT", "/vault/keys/me", { public_key: ada.publicKeyB64 }, "u_ada");
  query = `tab=${tab}`;
  const user = userEvent.setup();
  const view = render(<AuthProvider><GrantShelfPage /></AuthProvider>);
  if (tab !== "search") {
    await user.type(await screen.findByLabelText("Passphrase"), PASS);
    await user.click(screen.getByRole("button", { name: "Unlock" }));
    await screen.findByText(/vault key is unlocked/);
  }
  return { user, ada, ...view };
}
async function otherKey(who: string) {
  const id = await crypto.generateIdentity();
  vaultMock("PUT", "/vault/keys/me", { public_key: id.publicKeyB64 }, who);
  return id;
}

describe("Grant Shelf, lending", () => {
  it("puts a redacted text on the shelf encrypted, only after the whole checklist", async () => {
    const { user } = await openPage("shelf");
    const sent = vi.spyOn(grantshelf, "upload");
    await user.click(screen.getByRole("button", { name: "Lend an application" }));
    for (const [label, v] of [["Funder", "NSERC"], ["Scheme", "Discovery"], ["Year", "2024"], ["Field", "Biology"]] as const) await user.type(screen.getByLabelText(label), v);
    expect(screen.getByText(/Anonymous has limits/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Continue" }));
    await user.type(await screen.findByLabelText(/Text, with private/), "our secret aims");
    const go = screen.getByRole("button", { name: "Encrypt and put on the shelf" });
    const boxes = within(screen.getByRole("group", { name: "Before you lend it" })).getAllByRole("checkbox");
    for (const b of boxes.slice(1)) await user.click(b);
    expect(go).toBeDisabled();
    await user.click(boxes[0]!);
    await user.click(go);
    expect(await screen.findByText(/on the shelf: full application/)).toBeInTheDocument();
    expect(JSON.stringify(sent.mock.calls)).not.toContain("secret aims");
    expect(JSON.stringify(grantshelfMock("GET", "/grantshelf/search", undefined, "u_lin").out)).not.toContain("u_ada");
    await user.click(await screen.findByRole("button", { name: /Read my Full application/ }));
    expect(await screen.findByText("our secret aims")).toBeInTheDocument();
  }, 40_000);

  it("refuses a file that is not plain text", async () => {
    as("u_ada", "POST", "/applications", GRANT);
    const { user } = await openPage("shelf");
    await user.click(await screen.findByRole("button", { name: "Add a text" }));
    await user.upload(await screen.findByLabelText(/load a plain text file/), new File([new Uint8Array([0x25, 0x50, 0, 255])], "me.txt", { type: "text/plain" }));
    expect(await screen.findByText(/not a plain text file/)).toBeInTheDocument();
  }, 40_000);

  it("approves by locking the text to the borrower's key, with its fingerprint on screen", async () => {
    const lin = await otherKey("u_lin");
    const { user, ada, container } = await openPage("requests");
    const app = as("u_ada", "POST", "/applications", GRANT);
    const { body } = await crypto.encryptEntry("the aims", ada.publicKeyB64);
    as("u_ada", "PUT", `/applications/${app.id}/docs/aims_page`, { ...body, redaction_confirmed: true });
    const loan = as("u_lin", "POST", `/applications/${app.id}/loans`, { part: "aims_page", message: "Applying this fall" });
    await user.click(screen.getByRole("tab", { name: "Search" }));
    await user.click(screen.getByRole("tab", { name: /Requests/ }));
    expect(await screen.findByText("Applying this fall")).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/Lin Haoran|u_lin/);
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByLabelText("Borrower's key fingerprint")).toHaveTextContent(formatFingerprint(fingerprint(lin.publicKeyB64)));
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Lend it" }));
    expect(await screen.findByText(/^Lent\./)).toBeInTheDocument();
    as("u_lin", "POST", `/loans/${loan.id}/accept-terms`);
    const c = as("u_lin", "GET", `/loans/${loan.id}/content`) as unknown as { ciphertext: string; nonce: string; wrapped_key: crypto.Envelope };
    expect(await crypto.decryptEntry(c.ciphertext, c.nonce, await crypto.unwrapKey(c.wrapped_key, lin))).toBe("the aims");
    await user.click(screen.getByRole("tab", { name: "Search" }));
    await user.click(screen.getByRole("tab", { name: /Requests/ }));
    expect(await screen.findByText(/opened once/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "End the loan" }));
    await user.click(screen.getByRole("button", { name: "End it" }));
    expect(await screen.findByText("The loan has ended.")).toBeInTheDocument();
  }, 40_000);

  it("knows a loan as lent when only the answer got lost, and sends the same approval again when it cannot tell", async () => {
    await otherKey("u_lin");
    const { user, ada } = await openPage("requests");
    const app = as("u_ada", "POST", "/applications", GRANT);
    for (const part of ["aims_page", "reviewer_summary"]) {
      as("u_ada", "PUT", `/applications/${app.id}/docs/${part}`, { ...(await crypto.encryptEntry("x", ada.publicKeyB64)).body, redaction_confirmed: true });
    }
    as("u_lin", "POST", `/applications/${app.id}/loans`, { part: "aims_page" });
    const real = grantshelf.approve;
    const lost = async (...a: Parameters<typeof real>) => { await real(...a); throw new TypeError("Failed to fetch"); };
    const approve = vi.spyOn(grantshelf, "approve").mockImplementationOnce(lost as never);
    const again = async () => { await user.click(screen.getByRole("tab", { name: "Search" })); await user.click(screen.getByRole("tab", { name: /Requests/ })); };
    await again();
    await user.click(await screen.findByRole("button", { name: "Approve" }));
    await user.click(await screen.findByRole("button", { name: "Lend it" }));
    expect(await screen.findByText(/^Lent\./)).toBeInTheDocument();
    as("u_lin", "POST", `/applications/${app.id}/loans`, { part: "reviewer_summary" });
    await again();
    approve.mockImplementationOnce(lost as never);
    await user.click(await screen.findByRole("button", { name: "Approve" }));
    vi.spyOn(grantshelf, "incoming").mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await user.click(await screen.findByRole("button", { name: "Lend it" }));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Lend it" }));
    expect(await screen.findByText(/^Lent\./)).toBeInTheDocument();
    expect(approve.mock.calls[2]![1].wrapped_key).toEqual(approve.mock.calls[1]![1].wrapped_key);
  }, 40_000);

  it("never locks a text to a key whose fingerprint does not fit", async () => {
    await otherKey("u_lin");
    const { user, ada } = await openPage("requests");
    const app = as("u_ada", "POST", "/applications", GRANT);
    as("u_ada", "PUT", `/applications/${app.id}/docs/aims_page`, { ...(await crypto.encryptEntry("x", ada.publicKeyB64)).body, redaction_confirmed: true });
    as("u_lin", "POST", `/applications/${app.id}/loans`, { part: "aims_page" });
    const other = (await crypto.generateIdentity()).publicKeyB64;
    vi.spyOn(grantshelf, "borrowerKey").mockResolvedValue({ public_key: other, fingerprint: "ab".repeat(32), changed_at: null, recently_changed: false });
    await user.click(screen.getByRole("tab", { name: "Search" }));
    await user.click(screen.getByRole("tab", { name: /Requests/ }));
    await user.click(await screen.findByRole("button", { name: "Approve" }));
    expect(await screen.findByText(/Do not approve/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Lend it" })).toBeDisabled();
  }, 40_000);
});

describe("Grant Shelf, borrowing", () => {
  it("asks, accepts the terms, reads the marked text, thanks and returns", async () => {
    const lin = await otherKey("u_lin");
    const app = as("u_lin", "POST", "/applications", GRANT);
    const { body, key } = await crypto.encryptEntry("how we framed it", lin.publicKeyB64);
    as("u_lin", "PUT", `/applications/${app.id}/docs/aims_page`, { ...body, redaction_confirmed: true });
    const { user, ada, container } = await openPage("borrowed");
    await user.click(screen.getByRole("tab", { name: "Search" }));
    await user.click(await screen.findByRole("button", { name: "Ask to borrow: NSERC Discovery 2024" }));
    expect(container.textContent).toContain("a member who stays anonymous");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Send request" }));
    expect(await screen.findByText("Waiting for an answer")).toBeInTheDocument();
    const [req] = as("u_lin", "GET", "/loans/incoming") as unknown as LentLoan[];
    as("u_lin", "POST", `/loans/${req!.id}/approve`, { wrapped_key: await crypto.wrapKey(key, ada.publicKeyB64), expires_in_hours: 24, recipient_fingerprint: fingerprint(ada.publicKeyB64), doc_sha256: body.sha256 });
    await user.click(screen.getByRole("tab", { name: "Search" }));
    await user.click(screen.getByRole("tab", { name: "Borrowed" }));
    expect(screen.queryByRole("button", { name: "Read it" })).toBeNull();
    await user.click(await screen.findByRole("button", { name: "Read the terms" }));
    await user.click(screen.getByRole("button", { name: "I accept these terms" }));
    await user.click(await screen.findByRole("button", { name: "Read it" }));
    expect(await screen.findByText("how we framed it")).toBeInTheDocument();
    expect(screen.getByTestId("watermark")).toHaveTextContent(/View-only for Ada Okafor/);
    expect(screen.queryByRole("button", { name: "Save a copy" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Say thanks" }));
    await user.type(screen.getByRole("textbox", { name: "Thank-you note to the lender" }), "It helped");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText(/Only the lender sees it/)).toBeInTheDocument();
    expect((as("u_lin", "GET", "/loans/incoming") as unknown as LentLoan[])[0]!.thanks_note).toBe("It helped");
    await user.click(screen.getByRole("button", { name: "Return it" }));
    await user.click(screen.getByRole("button", { name: "Return it" }));
    expect(await screen.findByText("Returned.")).toBeInTheDocument();
    expect(screen.queryByText("how we framed it")).toBeNull();
  }, 40_000);

  it("asks for a vault key before a request can be sent", async () => {
    as("u_lin", "PUT", `/applications/${as("u_lin", "POST", "/applications", GRANT).id}/docs/aims_page`, { redaction_confirmed: true });
    const user = userEvent.setup();
    render(<AuthProvider><GrantShelfPage /></AuthProvider>);
    expect(await screen.findByRole("form", { name: "Create vault key" })).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: /^Ask to borrow/ }));
    expect(screen.getByText(/You need a vault key first/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send request" })).toBeNull();
  }, 40_000);
});

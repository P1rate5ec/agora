import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RecordList, RecordsHome } from "@/components/humanhand/RecordsHome";
import { RecordView } from "@/components/humanhand/RecordView";
import { PublicCheck } from "@/components/humanhand/PublicCheck";
import { VerifyPanel, verdict } from "@/components/humanhand/VerifyPanel";
import openapi from "@/lib/__tests__/fixtures/openapi.json";
import { findOperation, validate, type OpenApi, type Schema } from "@/lib/__tests__/openapiCheck";
import { humanhand, type HumanRecord } from "@/lib/api/humanhand";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import sample from "@/lib/humanhand/sample.json";
import { checkExport, hasRepeatedNames } from "@/lib/humanhand/verify";
import { useApi } from "@/lib/useApi";
import { chooseOption } from "@/test/select";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

beforeEach(() => { setMockMode(true); resetMock(); });
afterEach(() => { setMockMode(null); });

function Page({ pick }: { pick: (r: HumanRecord) => boolean }) {
  const [id, setId] = useState<string>();
  const s = useApi(async () => {
    const wanted = id ?? (await humanhand.list()).find(pick)!.id;
    setId(wanted);
    return humanhand.get(wanted);
  }, []);
  return s.data ? <RecordView record={s.data} onChange={s.reload} /> : <p>Loading</p>;
}

describe("Human Hand Record screens", () => {
  it("starts a record by name, with no ids typed", async () => {
    const user = userEvent.setup();
    const created = vi.fn();
    render(<RecordsHome onCreated={created} />);
    await user.type(await screen.findByLabelText("Name of the work"), "Coral survey");
    await chooseOption(screen.getByRole("combobox", { name: "Group" }), "g_mock", user);
    await user.click(screen.getByRole("button", { name: /Next: add who did what/ }));
    expect(created).toHaveBeenCalledWith(expect.objectContaining({ title: "Coral survey", group_id: "g_mock" }));
    expect(screen.queryByLabelText(/item id/i)).toBeNull();
  });

  it("lists what waits for me first", () => {
    const base = { version: 1, human_contributions: [] } as unknown as HumanRecord;
    render(<RecordList records={[{ ...base, id: "1", title: "Old", status: "sealed" },
      { ...base, id: "2", title: "Mine to confirm", status: "draft", human_contributions: [{ is_me: true, state: "waiting" }] as HumanRecord["human_contributions"] }]} />);
    expect(within(screen.getAllByRole("listitem")[0]!).getByText("Confirm your part")).toBeInTheDocument();
  });

  it("lets me confirm my part, which unblocks sealing, and asks before sealing", async () => {
    const user = userEvent.setup();
    render(<Page pick={(r) => r.title === "Plankton bloom forecast"} />);
    expect(await screen.findByRole("button", { name: "Seal the record" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Yes, that is right" }));
    await user.click(await screen.findByRole("button", { name: "Seal the record" }));
    expect(screen.getByText(/never be edited or deleted/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Seal it" }));
    expect(await screen.findByRole("button", { name: "Verifiable record file" })).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Add what a person did" })).toBeNull();
  });

  it("adds a contribution with a file fingerprint as evidence, and AI use", async () => {
    const user = userEvent.setup();
    const add = vi.spyOn(humanhand, "addContribution");
    render(<Page pick={(r) => r.title === "Plankton bloom forecast"} />);
    const form = await screen.findByRole("form", { name: "Add what a person did" });
    await chooseOption(await within(form).findByRole("combobox", { name: "What kind of work" }), "interpretation", user);
    await user.upload(within(form).getByLabelText("Add a file from this device"), new File(["abc"], "notes.txt"));
    expect(await within(form).findByText("notes.txt")).toBeInTheDocument();
    await user.click(within(form).getByRole("button", { name: "Add this contribution" }));
    expect(add.mock.calls[0]![1].evidence).toEqual([{ type: "file", label: "notes.txt", sha256: "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad" }]);
    await user.type(screen.getByLabelText("AI tool or assistant"), "Writing model");
    await user.type(screen.getByLabelText("What it helped with"), "editing, figures");
    await user.click(screen.getByRole("button", { name: "Add AI use" }));
    expect(await screen.findByText("Writing model")).toBeInTheDocument();
    add.mockRestore();
  });

  it("checks a file on the device and says whether it is unchanged", async () => {
    const user = userEvent.setup();
    const lookup = vi.spyOn(humanhand, "lookup");
    render(<VerifyPanel />);
    const box = screen.getByLabelText("Or paste its contents");
    await user.click(box);
    await user.paste(JSON.stringify(sample));
    await user.click(screen.getByRole("button", { name: "Check it" }));
    expect(await screen.findByRole("heading", { name: "Unchanged since it was sealed" })).toBeInTheDocument();
    expect(lookup.mock.calls[0]).toEqual([sample.content_sha256, sample.signature.signature]); // nothing else is sent
    await user.clear(box);
    await user.paste(JSON.stringify(sample).replace("Zoë", "Mallory"));
    await user.click(screen.getByRole("button", { name: "Check it" }));
    expect(await screen.findByRole("heading", { name: "Changed since it was sealed" })).toBeInTheDocument();
    expect(lookup).toHaveBeenCalledTimes(1);
    lookup.mockRestore();
  });

  it("agrees with the server's rules on a file the server code made", async () => {
    expect(await checkExport(JSON.stringify(sample))).toMatchObject({ ok: true, withheld: 0 });
    const cut = { ...sample, openings: { work: null, contributions: {} } };
    expect(await checkExport(JSON.stringify(cut))).toMatchObject({ ok: true, withheld: 1 });
    expect((await checkExport(JSON.stringify({ ...sample, inventor: "x" }))).ok).toBe(false);
    expect((await checkExport("not a record")).ok).toBe(false);
  });

  it.each<[string, (b: typeof sample & Record<string, unknown>) => unknown]>([
    ["statement", (b) => ({ ...b, statement: "Granted patent" })],
    ["format", (b) => ({ ...b, format: "x" })],
    ["a role beside a name", (b) => ({ ...b, openings: { ...b.openings, contributions: { "1": { ...b.openings.contributions["1"], role: "sole inventor" } } } })],
    ["a note beside the names", (b) => ({ ...b, openings: { ...b.openings, note: "x" } })],
    ["a note beside the signature", (b) => ({ ...b, signature: { ...b.signature, approved: true } })],
    ["another form of the same letters", (b) => JSON.parse(JSON.stringify(b).normalize("NFD"))],
  ])("notices a changed file: %s", async (what, change) => {
    // The sample's sealed text holds no how_to_verify; its statement is there.
    expect((await checkExport(JSON.stringify(change(sample as never)))).ok, what).toBe(false);
  });

  it("gives no verdict on a file that uses a name twice or holds half a character", async () => {
    const raw = JSON.stringify(sample);
    expect(await checkExport(raw.replace('"statement":', '"statement":"A patent.","statement":'))).toMatchObject({ readable: false });
    expect(await checkExport(raw.replace('"statement":', '"st\\u0061tement":"A patent.","statement":'))).toMatchObject({ readable: false });
    expect((await checkExport(raw.replace("Zoë", "Zo\\ud800"))).ok).toBe(false);
    expect(hasRepeatedNames('{"a":{"b":1,"c":[{"b":2},{"b":3}]},"b":"\\"b\\":"}')).toBe(false);
  });

  it("does not call a file unchanged when its signature, key or timestamp is not Agora's", async () => {
    const local = await checkExport(JSON.stringify(sample));
    const server = { known: true, signature_ok: true, superseded: false, sealed_at: null, public_key: sample.signature.public_key, has_timestamp: false, timestamp: null };
    expect(verdict({ local, server }).good).toBe(true);
    expect(verdict({ local, server: { ...server, signature_ok: false } }).good).toBe(false);
    expect(verdict({ local, server: { ...server, public_key: "other" } }).good).toBe(false);
    const stamped = { ...local, timestamp: { at: "2020-01-01", entry_hash: "a" } };
    expect(verdict({ local: stamped, server }).good).toBe(false); // Agora made none
    expect(verdict({ local: stamped, server: { ...server, has_timestamp: true, timestamp: { at: "2026-01-01", entry_hash: "b" } } }).good).toBe(false);
    expect(verdict({ local: stamped, server: { ...server, has_timestamp: true, timestamp: stamped.timestamp } }).good).toBe(true);
    expect(verdict({ local: { ...local, badTimestamp: true }, server }).good).toBe(false);
  });

  it("is open to anyone only when the server has it, without sending a session", async () => {
    setMockMode(false);
    const calls: RequestInit[] = [];
    let status = 404;
    vi.stubGlobal("fetch", vi.fn(async (_u: string, init: RequestInit) => { calls.push(init); return new Response("{}", { status }); }));
    const { unmount } = render(<PublicCheck />);
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/record/i);
    unmount();
    status = 200;
    render(<PublicCheck />);
    expect(await screen.findByRole("heading", { name: "Check a record" })).toBeInTheDocument();
    expect(calls.every((c) => c.credentials === "omit" && !new Headers(c.headers).has("Authorization"))).toBe(true);
    vi.unstubAllGlobals();
  });

  it("sends bodies the API accepts", () => {
    const spec = openapi as unknown as OpenApi;
    const bodies: [string, unknown][] = [
      ["/humanhand/records", { title: "T", group_id: "g", item_id: "i" }],
      ["/humanhand/records/{id}/entries", { category: "conception", user_id: "u", happened_at: "2026-11-01", summary: "", evidence: [{ type: "file", sha256: "a".repeat(64), label: "f" }] }],
      ["/humanhand/records/{id}/ai-uses", { agent_or_model: "m", tasks: ["t"] }],
      ["/humanhand/entries/{id}/dispute", { reason: "no" }],
      ["/humanhand/verify", { content_sha256: "a".repeat(64), signature: "s" }],
    ];
    for (const [path, body] of bodies) {
      const found = findOperation(spec, "POST", path);
      expect(found, path).toBeTruthy();
      const op = found!.op as unknown as { requestBody: { content: Record<string, { schema: Schema }> } };
      expect(validate(spec, op.requestBody.content["application/json"]!.schema, body), path).toEqual([]);
    }
  });
});

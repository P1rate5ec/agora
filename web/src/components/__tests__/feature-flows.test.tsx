// Per-item flows of the registry-driven feature screens: opening an item, opening by id, inline action forms,
// answers kept on screen, uploads, and plain words for the answers that are not about the member's input.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FeatureScreen, ItemSections } from "../FeatureScreen";
import { DataView, plain, splitPathFields } from "../FeatureParts";
import { bytesToB64, collectValues } from "../FormFields";
import { FEATURES, BASE_FEATURES, featureBySlug, type Feature, type Field } from "@/lib/features";
import { EXTENSIONS, ITEM_PAGES, extendFeatures } from "@/lib/features-more";
import { tools } from "@/lib/api/tools";
import { ApiError, http } from "@/lib/api/http";
import { groups } from "@/lib/api/groups";

const get = vi.spyOn(tools, "get");
const listSpy = vi.spyOn(tools, "list");
const send = vi.spyOn(tools, "send");
const upload = vi.spyOn(http, "upload");

beforeEach(() => {
  get.mockReset().mockResolvedValue({});
  listSpy.mockReset().mockResolvedValue([]);
  send.mockReset().mockResolvedValue({ status: "ok" });
  upload.mockReset().mockResolvedValue({ stored: true });
});
afterEach(() => vi.clearAllMocks());

const feature = (sections: Feature["sections"]): Feature => ({ slug: "t", label: "Test feature", group: "Research tools", module: "t", description: "d", sections });

describe("opening an item", () => {
  it("shows the item's sections with its id in their paths, and closes again", async () => {
    listSpy.mockImplementation(async (path) => (path === "/things" ? [{ id: "th 1", title: "First thing", status: "draft" }] : []));
    get.mockImplementation(async (path) => (path === "/things/th%201" ? { title: "First thing", owner: { name: "Ada" }, notes: ["a", "b"] } : {}));
    render(<FeatureScreen feature={feature([{ title: "Things", list: "/things", detail: [
      { title: "Thing", list: "/things/{pid}", single: true },
      { title: "Parts", list: "/things/{pid}/parts" },
    ] }])} />);
    await userEvent.click(await screen.findByRole("button", { name: "Open" }));
    const detail = await screen.findByRole("group", { name: "First thing: details" });
    expect(await within(detail).findByText("Ada", { exact: false })).toBeInTheDocument();
    expect(within(detail).getByText("a, b")).toBeInTheDocument();
    await waitFor(() => expect(listSpy).toHaveBeenCalledWith("/things/th%201/parts"));
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("group", { name: "First thing: details" })).not.toBeInTheDocument();
  });

  it("nested item actions use the parent's id and the item's own id", async () => {
    listSpy.mockImplementation(async (path) => (path === "/things" ? [{ id: "t1", title: "Thing" }] : path === "/things/t1/parts" ? [{ id: "p9", title: "Part nine", status: "draft" }] : []));
    render(<FeatureScreen feature={feature([{ title: "Things", list: "/things", detail: [
      { title: "Parts", list: "/things/{pid}/parts", actions: [
        { label: "Approve", path: "/things/{pid}/parts/{id}/review", body: { approve: true }, showIf: { key: "status", values: ["draft"] } },
        { label: "Retire", path: "/things/{pid}/parts/{id}/retire", showIf: { key: "status", values: ["approved"] } },
      ] },
    ] }])} />);
    await userEvent.click(await screen.findByRole("button", { name: "Open" }));
    await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
    expect(send).toHaveBeenCalledWith("POST", "/things/t1/parts/p9/review", { approve: true });
    expect(screen.queryByRole("button", { name: "Retire" })).not.toBeInTheDocument();
  });

  it("opens an item by id when the feature has no list", async () => {
    get.mockImplementation(async (path) => (path === "/exams/ex-7" ? { title: "Cryo exam" } : {}));
    render(<FeatureScreen feature={feature([{ title: "Open an exam", lookup: { label: "Exam id", hint: "Shown when the exam was created." }, detail: [
      { title: "Exam", list: "/exams/{pid}", single: true },
    ] }])} />);
    expect(screen.getByText("Shown when the exam was created.")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Exam id"), "  ex-7 ");
    await userEvent.click(screen.getByRole("button", { name: "Open" }));
    expect(await screen.findByText("Cryo exam")).toBeInTheDocument();
    expect(get).toHaveBeenCalledWith("/exams/ex-7");
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByText("Cryo exam")).not.toBeInTheDocument();
  });
});

describe("forms", () => {
  it("an item action with fields opens an inline form, sends the values over the fixed body, and can be cancelled", async () => {
    listSpy.mockResolvedValue([{ id: "q1", title: "A question" }]);
    render(<FeatureScreen feature={feature([{ title: "Questions", list: "/q", actions: [
      { label: "Answer", path: "/q/{id}/answer", body: { via: "web" }, fields: [{ name: "text", label: "Your answer", type: "textarea", required: true }] },
    ] }])} />);
    await userEvent.click(await screen.findByRole("button", { name: "Answer" }));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByLabelText(/Your answer/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Answer" }));
    await userEvent.type(screen.getByLabelText(/Your answer/), "Use a colder stage");
    await userEvent.click(within(screen.getByRole("form", { name: "Answer" })).getByRole("button", { name: "Answer" }));
    await waitFor(() => expect(send).toHaveBeenCalledWith("POST", "/q/q1/answer", { via: "web", text: "Use a colder stage" }));
  });

  it("keeps a one-time answer on screen and fills ids typed into the path", async () => {
    send.mockResolvedValue({ token: "tok_once", expires_in_days: 90 });
    render(<ItemSections id="ag1" label="Agent" sections={[{ title: "Tokens", create: { label: "Create a token", path: "/agents/{pid}/tokens/{kind}", show: true, fields: [
      { name: "kind", label: "Kind", type: "text", required: true, inPath: true }, { name: "label", label: "Label", type: "text" },
    ] } }]} />);
    await userEvent.type(screen.getByLabelText(/Kind/), "read only");
    await userEvent.type(screen.getByLabelText("Label"), "laptop");
    await userEvent.click(screen.getByRole("button", { name: "Create a token" }));
    const answer = await screen.findByRole("region", { name: "Create a token: answer" });
    expect(within(answer).getByText("tok_once")).toBeInTheDocument();
    expect(send).toHaveBeenCalledWith("POST", "/agents/ag1/tokens/read%20only", { label: "laptop" });
  });

  it("a GET form sends its values as a query and a DELETE form sends no empty body", async () => {
    get.mockResolvedValue({ better: "candidate" });
    render(<ItemSections id="e1" label="Exam" sections={[
      { title: "Compare", create: { label: "Compare", method: "GET", path: "/exams/{pid}/compare", show: true, fields: [{ name: "current", label: "Current", type: "text" }, { name: "candidate", label: "Candidate", type: "text" }] } },
      { title: "Remove", create: { label: "Remove it", method: "DELETE", path: "/exams/{pid}/things/{tid}", fields: [{ name: "tid", label: "Thing id", type: "text", inPath: true, required: true }] } },
    ]} />);
    await userEvent.type(screen.getByLabelText("Current"), "r 1");
    await userEvent.type(screen.getByLabelText("Candidate"), "r2");
    await userEvent.click(screen.getByRole("button", { name: "Compare" }));
    await waitFor(() => expect(get).toHaveBeenCalledWith("/exams/e1/compare?current=r+1&candidate=r2"));
    expect(await screen.findByText("candidate")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Thing id/), "t5");
    await userEvent.click(screen.getByRole("button", { name: "Remove it" }));
    await waitFor(() => expect(send).toHaveBeenCalledWith("DELETE", "/exams/e1/things/t5", undefined));
  });

  it("sends a file as multipart, or as the raw body with the other values in the query", async () => {
    const file = new File(["bytes"], "fig.png", { type: "image/png" });
    render(<ItemSections id="m1" label="Manuscript" sections={[
      { title: "Figures", create: { label: "Upload figure", path: "/ms/{pid}/figures", fields: [{ name: "file", label: "Image file", type: "upload", required: true }] } },
      { title: "Room", create: { label: "Stage file", path: "/rooms/{pid}/inputs", fields: [{ name: "name", label: "Name", type: "text", required: true }, { name: "data", label: "Data", type: "upload-raw", required: true }] } },
    ]} />);
    await userEvent.upload(screen.getByLabelText(/Image file/), file);
    // jsdom does not count a chosen file towards "required", so the forms are submitted directly.
    fireEvent.submit(screen.getByRole("form", { name: "Upload figure" }));
    await waitFor(() => expect(upload).toHaveBeenCalledTimes(1));
    expect(upload.mock.calls[0]![0]).toBe("/ms/m1/figures");
    expect((upload.mock.calls[0]![1] as FormData).get("file")).toBeInstanceOf(Blob);
    await userEvent.type(screen.getByLabelText(/Name/), "data.csv");
    await userEvent.upload(screen.getByLabelText(/Data/), file);
    fireEvent.submit(screen.getByRole("form", { name: "Stage file" }));
    await waitFor(() => expect(upload).toHaveBeenCalledTimes(2));
    expect(upload.mock.calls[1]![0]).toBe("/rooms/m1/inputs?name=data.csv");
    const sent = upload.mock.calls[1]![1] as Blob;
    expect(sent).not.toBeInstanceOf(FormData);
    expect(sent.type).toBe("application/octet-stream");
    expect(send).not.toHaveBeenCalled();
  });

  it("says so when no file was chosen, in words", async () => {
    render(<ItemSections id="m1" label="M" sections={[{ title: "Figures", create: { label: "Upload figure", path: "/ms/{pid}/figures", fields: [{ name: "file", label: "Image file", type: "upload" }] } }]} />);
    await userEvent.click(screen.getByRole("button", { name: "Upload figure" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Image file: choose a file");
    expect(upload).not.toHaveBeenCalled();
  });

  it("shows the server's 'not enabled' answer in plain words on a form and on a list", async () => {
    send.mockRejectedValue(new ApiError(404, "feature not enabled"));
    listSpy.mockRejectedValue(new ApiError(404, "feature not enabled"));
    render(<ItemSections id="x" label="X" sections={[{ title: "Rounds", list: "/c/{pid}/rounds" }, { title: "Leave", create: { label: "Leave", path: "/c/{pid}/leave", fields: [] } }]} />);
    expect(await screen.findByText("This feature is not enabled on this server yet.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Leave" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This feature is not enabled on this server yet.");
  });

  it("a failed list offers Try again", async () => {
    listSpy.mockRejectedValueOnce(new ApiError(500, "Agora had a problem on its side. Try again in a moment.")).mockResolvedValue([{ id: "1", title: "Came back" }]);
    render(<ItemSections id="x" label="X" sections={[{ title: "Rounds", list: "/c/{pid}/rounds" }]} />);
    await userEvent.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Came back")).toBeInTheDocument();
  });
});

describe("form values", () => {
  const form = (html: string) => { const f = document.createElement("form"); f.innerHTML = html; return f; };
  it("encodes text and files as base64 and refuses files over the limit", async () => {
    const fields: Field[] = [{ name: "note", label: "Note", type: "text-b64" }];
    const out = await collectValues(fields, form('<textarea name="note">héllo</textarea>'));
    expect(atob(out.values.note as string)).toBe(String.fromCharCode(...new TextEncoder().encode("héllo")));
    expect(bytesToB64(new Uint8Array([0, 255, 16]))).toBe("AP8Q");
    expect(bytesToB64(new Uint8Array(70000).fill(65)).length).toBe(Math.ceil(70000 / 3) * 4);
  });
  it("splits path values from body values", () => {
    const fields: Field[] = [{ name: "sid", label: "S", type: "text", inPath: true }, { name: "why", label: "W", type: "text" }, { name: "f", label: "F", type: "upload" }];
    const { pathVars, bodyFields } = splitPathFields(fields, { sid: "s1", why: "x" });
    expect(pathVars).toEqual({ sid: "s1" });
    expect(bodyFields.map((f) => f.name)).toEqual(["why"]);
  });
  it("plain() turns missing placeholders into instructions", () => {
    expect(plain("Missing pid")).toBe("Choose an item first.");
    expect(plain("Missing dep_id")).toBe("Fill in: dep id.");
    expect(plain("title too long")).toBe("title too long");
  });
});

describe("DataView", () => {
  it("never renders HTML from an answer and shows empty answers as empty", () => {
    const { container } = render(<DataView data={{ note: "<img src=x onerror=alert(1)>", list: [], nested: { a: { b: { c: 1 } } } }} />);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(screen.getByText("Nothing here yet.")).toBeInTheDocument();
  });
});

describe("other-group field", () => {
  it("finds a public group by name and sends only its id; a private group can be given by id", async () => {
    vi.spyOn(groups, "explore").mockResolvedValue({ groups: [
      { id: "g2", name: "Cryo lab", member_count: 3, my_state: "none" }, { id: "g1", name: "My own lab", member_count: 2, my_state: "member" },
    ] } as never);
    render(<ItemSections id="x" label="X" sections={[{ title: "Session", create: { label: "Open session", path: "/s", fields: [{ name: "group_b_id", label: "The other group", type: "other-group", required: true }] } }]} />);
    await userEvent.type(screen.getByPlaceholderText("Search public groups by name"), "cryo{Enter}");
    expect(send).not.toHaveBeenCalled();
    expect(screen.queryByText("My own lab")).not.toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Choose Cryo lab" }));
    await userEvent.click(screen.getByRole("button", { name: "Open session" }));
    await waitFor(() => expect(send).toHaveBeenCalledWith("POST", "/s", { group_b_id: "g2" }));
  });
});

describe("the registry's item flows", () => {
  it("every feature the brief named as having no screen now has its flow", () => {
    const titles = (slug: string) => JSON.stringify(featureBySlug(slug)!.sections);
    expect(titles("publishing")).toContain("/publishing/manuscripts/{pid}/preprint");
    expect(titles("publishing")).toContain("/publishing/journals/{pid}/submissions/{sid}/decision");
    expect(titles("workspaces")).toContain("/workspaces/{pid}/storage/upload-url");
    expect(titles("house-exam")).toContain("/houseexam/exams/{pid}/runs");
    expect(titles("outside-testers")).toContain("/outsidetesters/programmes/{pid}/findings");
    expect(titles("blind-validation")).toContain("/blindvalidation/studies/{pid}/result");
    expect(titles("own-agent")).toContain("/byoagent/agents/{pid}/group-grants");
    expect(JSON.stringify(ITEM_PAGES["escrow-deal"])).toContain("/escrow/deals/{pid}/evidence-pack");
  });
  it("extensions only add: every base section, form and action is still there", () => {
    for (const base of BASE_FEATURES) {
      const full = FEATURES.find((f) => f.slug === base.slug)!;
      for (const s of base.sections) {
        const now = full.sections.find((x) => x.title === s.title)!;
        expect(now, `${base.slug} / ${s.title}`).toBeDefined();
        expect(now.list).toBe(s.list);
        if (s.create) expect(now.create!.path).toBe(s.create.path);
        for (const a of s.actions ?? []) expect(now.actions!.some((x) => x.label === a.label && x.path === a.path)).toBe(true);
      }
    }
    expect(extendFeatures([]).length).toBe(0);
    expect(Object.keys(EXTENSIONS).length).toBeGreaterThan(40);
  });
  it("no button label repeats inside one section (labels are keys and what a screen reader hears)", () => {
    const walk = (prefix: string, sections: Feature["sections"]): void => {
      for (const s of sections) {
        const labels = (s.actions ?? []).map((a) => a.label);
        expect(new Set(labels).size, `${prefix} / ${s.title}: ${labels.join(", ")}`).toBe(labels.length);
        if (s.detail) walk(`${prefix} / ${s.title}`, s.detail);
      }
    };
    for (const f of FEATURES) walk(f.slug, f.sections);
  });
  it("member-facing words never name an engine, an age, or use CJK characters", () => {
    const words = JSON.stringify([EXTENSIONS, ITEM_PAGES]);
    expect(words).not.toMatch(/zulip|mastodon|keycloak/i);
    expect(words).not.toMatch(/\b1[38]\+|\b(13|18) (and|or) (over|older)/);
    expect(words).not.toMatch(/[\u3040-\u30ff\u3400-\u9fff]/);
  });
});

describe("preview (mock) mode", () => {
  it("answers every list, record and read of the item flows, so no preview screen shows a missing-route error", async () => {
    const { setMockMode, request } = await import("@/lib/api/http");
    const { resetMock } = await import("@/lib/api/mock/router");
    const { fillPath } = await import("@/lib/api/tools");
    setMockMode(true);
    resetMock();
    try {
      const vars = new Proxy({}, { get: () => "x1" }) as Record<string, string>;
      const paths: string[] = [];
      const walk = (sections: Feature["sections"]): void => {
        for (const s of sections) {
          if (s.list) paths.push(fillPath(s.list, vars));
          if (s.create?.method === "GET") paths.push(fillPath(s.create.path, vars));
          for (const a of s.actions ?? []) if (a.method === "GET") paths.push(fillPath(a.path, vars));
          if (s.detail) walk(s.detail);
        }
      };
      for (const f of FEATURES) walk(f.sections);
      walk(ITEM_PAGES["escrow-deal"]!);
      const failed: string[] = [];
      for (const p of paths) {
        try { await request("GET", p); } catch (e) { if (/no route/.test((e as Error).message)) failed.push(p); }
      }
      expect(failed).toEqual([]);
      expect(paths.length).toBeGreaterThan(200);
    } finally {
      setMockMode(null);
    }
  });
});

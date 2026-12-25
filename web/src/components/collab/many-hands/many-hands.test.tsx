import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { axeViolations } from "@/test/axe";
import { chooseOption } from "@/test/select";
import { manyhands } from "./api";
import { cellsFromCsv, csvHeader, fieldList, parseTable, readRows, schemaFrom, blankField } from "./data";
import { ManyHandsHome } from "./Home";
import { StudyPage } from "./StudyPage";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }), usePathname: () => "/many-hands", useSearchParams: () => new URLSearchParams(), useParams: () => ({}) }));
beforeEach(() => { setMockMode(true); resetMock(); push.mockReset(); });

const SCHEMA = { fields: { temp_c: { type: "number" as const, min: 0, max: 100 }, ok: { type: "boolean" as const }, note: { type: "string" as const, required: false, max_length: 5 } } };

describe("data fields and CSV", () => {
  it("reads quoted cells, tabs and semicolons", () => {
    expect(parseTable('\uFEFFa,b\r\n"x, y","say ""hi"""\n\n')).toEqual([["a", "b"], ["x, y", 'say "hi"']]);
    expect(parseTable("a\tb\n1\t2")).toEqual([["a", "b"], ["1", "2"]]);
    expect(parseTable("a;b\n1,5;2")).toEqual([["a", "b"], ["1,5", "2"]]);
  });
  it("types values and reports each bad cell by row", () => {
    const { cells } = cellsFromCsv(SCHEMA, "OK,temp_c,note\nyes,12.5,\nmaybe,200,toolong\nno,,x");
    const { rows, errors } = readRows(SCHEMA, cells);
    expect(rows[0]).toEqual({ temp_c: 12.5, ok: true });
    expect(errors.map((e) => `${e.row}:${e.field}`)).toEqual(["2:temp_c", "2:ok", "2:note", "3:temp_c"]);
  });
  it("follows the proposer's order, not the order of the stored object", () => {
    const stored = { ...SCHEMA, order: ["note", "temp_c", "ok"] };
    expect(fieldList(stored).map(([n]) => n)).toEqual(["note", "temp_c", "ok"]);
    expect(csvHeader(stored)).toBe("note,temp_c,ok\n");
  });
  it("refuses unknown, repeated and missing columns", () => {
    expect(cellsFromCsv(SCHEMA, "temp_c,ok,extra\n1,yes,2").problem).toMatch(/not a field/);
    expect(cellsFromCsv(SCHEMA, "temp_c,temp_c,ok\n1,1,yes").problem).toMatch(/twice/);
    expect(cellsFromCsv(SCHEMA, "temp_c\n1").problem).toMatch(/Missing column: ok/);
  });
  it("builds a data format from rows and says what is wrong", () => {
    const d = blankField({ name: "n", type: "integer", min: "1" });
    expect(schemaFrom([d], "50")).toEqual({ schema: { fields: { n: { type: "integer", required: true, min: 1 } }, max_rows: 50 }, problem: null });
    expect(schemaFrom([blankField()], "").problem).toMatch(/needs a name/);
    expect(schemaFrom([d, blankField({ name: "N" })], "").problem).toMatch(/Two fields/);
    expect(schemaFrom([blankField({ name: "a", type: "enum" })], "").problem).toMatch(/choices/);
  });
});

describe("Many Hands screens", () => {
  it("lists invitations and open studies, and proposes a study with real form rows", async () => {
    const user = userEvent.setup();
    const { container } = render(<ManyHandsHome />);
    expect(await screen.findByRole("heading", { name: "Invitations for you" })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("tab", { name: "New study" }));
    await user.type(screen.getByLabelText("Title"), "Ice melt timing");
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Field 1 needs a name");
    const field = screen.getByRole("group", { name: "Field 1" });
    await user.type(within(field).getByLabelText("Name"), "minutes");
    await chooseOption(within(field).getByLabelText("Type"), "integer", user);
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Save draft" }));
    await vi.waitFor(() => expect(push).toHaveBeenCalled());
    const made = await manyhands.get("mh_4");
    expect(made.data_schema.fields.minutes).toEqual({ type: "integer", required: true });
  });

  it("signs the terms, shows row errors, then seals the data", async () => {
    const user = userEvent.setup();
    const { container } = render(<StudyPage id="mh_1" />);
    const form = await screen.findByRole("form", { name: "Sign up your lab" });
    await user.click(within(form).getByRole("button", { name: "Sign the terms" }));
    expect(within(form).getByRole("alert")).toHaveTextContent("Choose the group");
    await chooseOption(await within(form).findByLabelText(/Your lab \(one of your groups\)/), "g_bayes", user);
    await user.type(within(form).getByLabelText("Sign with your name"), "Ada Okafor");
    await user.click(within(form).getByRole("checkbox"));
    await user.click(within(form).getByRole("button", { name: "Sign the terms" }));

    await user.click(await screen.findByText("Paste or upload CSV"));
    await user.type(screen.getByLabelText(/CSV, with the field names/), "temp_c,arm\n500,control\n99,other");
    await user.click(screen.getByRole("button", { name: "Load rows" }));
    const problems = screen.getByRole("alert");
    expect(problems).toHaveTextContent("Row 1: temp_c: above the maximum of 100");
    expect(problems).toHaveTextContent("Row 2: arm: must be one of");
    expect(await axeViolations(container)).toEqual([]);

    const first = within(screen.getByRole("group", { name: "Row 1" })).getByLabelText("temp_c");
    await user.clear(first);
    await user.type(first, "99.5");
    await chooseOption(within(screen.getByRole("group", { name: "Row 2" })).getByLabelText("arm"), "treated", user);
    await user.click(screen.getByRole("button", { name: "Seal and submit" }));
    await user.click(screen.getByRole("button", { name: "Yes, seal it" }));
    expect(screen.getByText(/Either tick that you followed/)).toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: /followed the protocol exactly/ }));
    await user.click(screen.getByRole("button", { name: "Seal and submit" }));
    await user.click(screen.getByRole("button", { name: "Yes, seal it" }));
    expect(await screen.findByText(/data is sealed/)).toBeInTheDocument();
  });

  it("gives the proposer statuses, invitations and a confirmed cancel, never data", async () => {
    const user = userEvent.setup();
    const { container } = render(<StudyPage id="mh_2" />);
    const labs = await screen.findByRole("list", { name: "Labs" });
    expect(within(labs).getByText("Alpine Ecology")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Pooled results" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Find and invite" }));
    expect(await screen.findByText(/Invited Sofia R/)).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Cancel study" }));
    await user.type(screen.getByRole("textbox", { name: /Why\?/ }), "Funding ended");
    await user.click(screen.getByRole("button", { name: "Cancel the study" }));
    expect(await screen.findByText(/This study was cancelled: Funding ended/)).toBeInTheDocument();
  });

  it("shows released results with authors in order", async () => {
    const { container } = render(<StudyPage id="mh_3" />);
    expect(await screen.findByRole("table", { name: "All labs together" })).toBeInTheDocument();
    const authors = screen.getByRole("heading", { name: "Authors, in the agreed order" }).nextElementSibling!;
    expect(authors.textContent).toMatch(/Ada Okafor.*Kwame.*proposer/);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("says when a study cannot be loaded", async () => {
    render(<StudyPage id="nope" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("study not found");
  });
});

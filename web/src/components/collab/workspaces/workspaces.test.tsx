import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { groups } from "@/lib/api";
import { setMockMode } from "@/lib/api/http";
import { resetMock } from "@/lib/api/mock/router";
import { mockWorkspaces } from "@/lib/api/mock/workspaces";
import { axeViolations } from "@/test/axe";
import { workspaces } from "./api";
import { WorkspacesScreen } from "./WorkspacesScreen";
import { looksLikePublicKey, newAgeKey } from "./agekey";
import { splitOf } from "./SplitFields";
import { bytes, stateWords, toMinor } from "./words";

const nav = vi.hoisted(() => ({ query: "", bump: () => {} }));
vi.mock("next/navigation", async () => {
  const { useEffect, useMemo, useState } = await import("react");
  const go = (href: string) => { nav.query = href.split("?")[1] ?? ""; nav.bump(); };
  return {
    useRouter: () => ({ push: go, replace: go }), usePathname: () => "/workspaces",
    useSearchParams: () => {
      const [, set] = useState(0);
      useEffect(() => { nav.bump = () => set((n) => n + 1); }, []);
      const q = nav.query;
      return useMemo(() => new URLSearchParams(q), [q]);
    },
  };
});

const OWN_KEY = "age1ql3z7hjy54pw3hyww5ayyfg7zqgvc7w3j2elw8zmrj2kg5sfn9aqmcac8p";
const bayes = "Bayesian Methods Reading Group";
function open(query = "") {
  nav.query = query;
  return { user: userEvent.setup(), ...render(<WorkspacesScreen />) };
}
const button = (name: string | RegExp) => screen.findByRole("button", { name });
/** Makes the seeded workspace one that the demo member administers, in the given state. */
function seeded(over: Record<string, unknown> = {}): string {
  const w = Object.values(mockWorkspaces().ws)[0]!;
  Object.assign(w, { group_id: "g_bayes" }, over);
  return w.id;
}

beforeEach(() => { setMockMode(true); resetMock(); nav.query = ""; vi.restoreAllMocks(); });

describe("list", () => {
  it("shows each group, its state and who can act", async () => {
    const { container } = open();
    expect(await screen.findByText(bayes)).toBeInTheDocument();
    expect(screen.getByText("Plankton Modelling")).toBeInTheDocument();
    expect(screen.getByText("Running, wallet low")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });
  it("shows an error with a way to try again", async () => {
    vi.spyOn(workspaces, "mine").mockRejectedValue(new Error("The server did not answer"));
    open();
    expect(await screen.findByText(/did not answer/)).toBeInTheDocument();
  });
  it("says what to do when the member is in no group", async () => {
    vi.spyOn(workspaces, "mine").mockResolvedValue({ groups: [], features: { own_server: true, storage: true, sponsors: true, renting: true } });
    open();
    expect(await screen.findByText("Workspaces belong to groups")).toBeInTheDocument();
  });
});

describe("renting is closed (payments are off)", () => {
  const closed = async (own_server: boolean) => {
    const real = await workspaces.mine();
    vi.spyOn(workspaces, "mine").mockResolvedValue({ ...real, features: { ...real.features, own_server, renting: false } });
  };
  it("says so on the first step and offers the group's own machine", async () => {
    await closed(true);
    const { user } = open("new=g_bayes");
    expect(await screen.findByRole("radio", { name: /Rent a server/ })).toBeDisabled();
    expect(screen.getByText(/Not open yet: payments are switched off/)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: /already owns/ })).toBeChecked();
    await user.click(await button("Next"));
    expect(await screen.findByRole("heading", { name: "The machine" })).toBeInTheDocument();
  });
  it("offers no set-up at all when own machines are closed too", async () => {
    await closed(false);
    open();
    expect(await screen.findByText(/Setting up a workspace is not open yet/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Set up a workspace for/ })).toBeNull();
  });
});

describe("order a rented server", () => {
  it("walks through every step and sends what was chosen", async () => {
    const order = vi.spyOn(workspaces, "order");
    const { user, container } = open("new=g_bayes");
    await user.click(await button("Next"));  // rented Linux is the first choice
    await user.click(await screen.findByRole("radio", { name: /24\.00\sUSD a month/ }));
    await user.click(await button("Next"));
    await user.click(screen.getByRole("checkbox", { name: /Check new files for malware/ }));
    expect(screen.getByRole("switch", { name: /Agent firewall/ })).toBeChecked();
    await user.click(await button("Next"));
    await user.click(await button("Next"));  // no key yet
    expect(await screen.findByRole("alert")).toHaveTextContent("Make a key or paste your public key");
    await user.type(screen.getByLabelText(/Or paste a public key/), OWN_KEY);
    await user.click(await button("Next"));
    await user.click(screen.getByRole("radio", { name: /One person pays/ }));
    expect(await axeViolations(container)).toEqual([]);
    await user.click(await button("Order the server"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Tick the box first");
    await user.click(screen.getByRole("checkbox", { name: /I order this server/ }));
    await user.click(await button("Order the server"));
    expect(await screen.findByText("Waiting for money")).toBeInTheDocument();
    expect(order).toHaveBeenCalledWith("g_bayes", expect.objectContaining({
      provider: "fake", plan: "medium-2c-4g", region: "ams", os: "linux", upload_rules: ["malware_scan"], agent_firewall: true, expected_price_minor: 2400,
      billing_split: { mode: "one_payer", payer_id: "u_ada" }, admin_keys: [{ user_id: "u_ada", public_key: OWN_KEY }] }));
  });
  it("asks for a reason when the agent firewall is switched off", async () => {
    const { user } = open("new=g_bayes");
    await user.click(await button("Next"));
    await user.click(await button("Next"));
    await user.click(screen.getByRole("switch", { name: /Agent firewall/ }));
    await user.click(await button("Next"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Say why the agent firewall is switched off");
  });
  it("charges the marked-up price for Windows and skips the Linux tools", async () => {
    const order = vi.spyOn(workspaces, "order");
    const { user } = open("new=g_bayes");
    await user.click(await screen.findByRole("radio", { name: /^Windows/ }));
    await user.click(await button("Next"));
    expect(screen.getByRole("radio", { name: /14\.40\sUSD a month/ })).toBeChecked();
    expect(screen.getByText(/^These prices are .* plus 20%/)).toBeInTheDocument();
    await user.click(await button("Next"));
    await user.type(screen.getByLabelText(/Or paste a public key/), OWN_KEY);
    await user.click(await button("Next"));
    await user.click(screen.getByRole("checkbox", { name: /I order this server/ }));
    await user.click(await button("Order the server"));
    await waitFor(() => expect(order).toHaveBeenCalledWith("g_bayes", expect.objectContaining({ os: "windows", expected_price_minor: 1440, upload_rules: [] })));
  });
  it("shows the server's refusal and keeps the form", async () => {
    vi.spyOn(workspaces, "order").mockRejectedValue(new Error("the price changed; look at it again"));
    const { user } = open("new=g_bayes");
    for (let i = 0; i < 3; i++) await user.click(await button("Next"));
    await user.type(screen.getByLabelText(/Or paste a public key/), OWN_KEY);
    await user.click(await button("Next"));
    await user.click(screen.getByRole("checkbox", { name: /I order this server/ }));
    await user.click(await button("Order the server"));
    expect(await screen.findByRole("alert")).toHaveTextContent("the price changed");
  });
});

describe("connect an own server", () => {
  it("shows the install script once and leaves the firewall off", async () => {
    const enrol = vi.spyOn(workspaces, "enrol");
    const { user } = open("new=g_bayes");
    await user.click(await screen.findByRole("radio", { name: /already owns/ }));
    await user.click(await button("Next"));
    await user.click(await button("Next"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Say who looks after the machine");
    await user.type(screen.getByLabelText("Who looks after the machine"), "Lab IT office");
    await user.click(await button("Next"));
    expect(screen.getByRole("switch", { name: /Agent firewall/ })).not.toBeChecked();
    await user.click(await button("Next"));
    await user.type(screen.getByLabelText(/Or paste a public key/), OWN_KEY);
    await user.click(await button("Next"));
    await user.click(screen.getByRole("checkbox", { name: /I may connect this machine/ }));
    await user.click(await button("Make the install script"));
    expect(await screen.findByRole("region", { name: "Install script" })).toBeInTheDocument();
    expect(enrol).toHaveBeenCalledWith("g_bayes", expect.objectContaining({ agent_firewall: false, encrypted_volume: true, declaration: expect.objectContaining({ administrator: "Lab IT office" }) }));
    await user.click(await button(/I saved it/));
    expect(await screen.findByText("Waiting for your server")).toBeInTheDocument();
  });
});

describe("one workspace", () => {
  it("has no accessibility problems on any tab", async () => {
    const id = seeded({ keys_changed_at: "2026-12-20T10:00:00Z" });
    for (const tab of ["overview", "people", "storage", "devices", "costs", "tools", "danger"]) {
      const { container, unmount } = open(`w=${id}&tab=${tab}`);
      await screen.findByRole("tablist");
      await waitFor(() => expect(container.querySelector(".skeleton, [aria-busy=true]")).toBeNull());
      expect(await axeViolations(container), tab).toEqual([]);
      unmount();
    }
  }, 60_000);
  it("switches tabs with the keyboard and keeps the tab in the address", async () => {
    const { user } = open(`w=${seeded()}`);
    (await screen.findByRole("tab", { name: "Overview" })).focus();
    await user.keyboard("{ArrowRight}");
    expect(nav.query).toContain("tab=people");
    expect(await screen.findByRole("heading", { name: "Admin keys" })).toBeInTheDocument();
  });
  it("hides admin steps from members", async () => {
    const id = Object.values(mockWorkspaces().ws)[0]!.id;
    open(`w=${id}&tab=danger`);
    expect(await screen.findByText(/Only a group admin can start this/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Ask to end/ })).toBeNull();
  });
  it("tries a failed server again", async () => {
    const { user } = open(`w=${seeded({ state: "failed" })}`);
    await user.click(await button("Try again"));
    expect(await screen.findByText("Starting")).toBeInTheDocument();
  });
  it("says so when a paused server cannot be paid", async () => {
    const { user } = open(`w=${seeded({ state: "paused" })}`);
    await user.click(await button("Switch on again"));
    expect(await screen.findByRole("alert")).toHaveTextContent("wallet does not hold enough");
  });
  it("registers my key, then shows how to make a new recovery bundle", async () => {
    const { user } = open(`w=${seeded()}&tab=people`);
    await user.click(await button("Add my key"));
    await user.type(screen.getByLabelText(/Or paste a public key/), OWN_KEY);
    await user.click(await button("Register this key"));
    await user.click(await button("Show the steps"));
    expect(await screen.findByText(/agora-rekey/)).toBeInTheDocument();
    await user.click(await button("I ran it, it worked"));
    await waitFor(() => expect(screen.queryByText("Make a new recovery bundle")).toBeNull());
  });
  it("adds a device and shows its command once", async () => {
    const { user } = open(`w=${seeded()}&tab=devices`);
    await user.type(await screen.findByLabelText("Name of the device"), "Laptop");
    await user.click(await button("Add this device"));
    expect(await screen.findByText(/tailscale up --login-server=/)).toBeInTheDocument();
    await user.click(await button(/Done, check/));
    expect(screen.queryByText(/tailscale up/)).toBeNull();
    expect(within(await screen.findByRole("list", { name: "My devices" })).getByText("Laptop")).toBeInTheDocument();
  });
  it("asks before replacing a file, and says when the upload cannot work", async () => {
    const { user } = open(`w=${seeded()}&tab=storage`);
    await user.upload(await screen.findByLabelText("Add a file"), new File(["x"], "protocol-v3.pdf"));
    const ask = await screen.findByRole("alertdialog");
    await user.click(within(ask).getByRole("button", { name: "Replace it" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("pretend storage");
  });
  it("sets custom parts per person", async () => {
    const save = vi.spyOn(workspaces, "setSplit");
    const { user } = open(`w=${seeded()}&tab=costs`);
    await user.click(await button("Change who pays what"));
    await user.click(screen.getByRole("radio", { name: /Custom parts/ }));
    await user.click(await button("Save"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Give at least one person a part");
    const fields = screen.getAllByRole("spinbutton");
    await user.type(fields[0]!, "2");
    await user.type(fields[1]!, "1");
    expect(screen.getByText("67%")).toBeInTheDocument();
    await user.click(await button("Save"));
    await waitFor(() => expect(save).toHaveBeenCalledWith(expect.any(String), { mode: "custom", shares: { u_ada: 2, u_lin: 1 } }));
  });
  it("offers to help with someone's part, picked from the list", async () => {
    const add = vi.spyOn(workspaces, "sponsor");
    const { user } = open(`w=${seeded()}&tab=costs`);
    await user.type(await screen.findByLabelText(/Up to, a month/), "7.5");
    await user.click(await button("Help with their part"));
    await waitFor(() => expect(add).toHaveBeenCalledWith(expect.any(String), "u_lin", 750));
  });
  it("sends an upload-rule change to a vote", async () => {
    const { user } = open(`w=${seeded()}&tab=tools`);
    await user.click(await button("Change the rules"));
    await user.click(screen.getByRole("checkbox", { name: /Remove hidden details/ }));
    await user.click(await button("Suggest these rules"));
    expect(await screen.findByText(/group votes on the new rules/)).toBeInTheDocument();
    await user.click(await button("Vote yes"));  // here, without looking for it on another page
    await waitFor(() => expect(screen.queryByRole("list", { name: "Open votes" })).toBeNull());
    expect(screen.queryByText("No rules: files are kept as they are.")).toBeNull();
  });
  it("lets every member vote on ending the workspace where they read about it", async () => {
    const id = seeded({ end: { requested_by: "u_lin", requested_at: new Date().toISOString(), how: "vote", proposal_id: "prop_ws_9" } });
    const vote = { group_id: "g_bayes", action: "workspaces.end", title: "End the workspace", status: "open", closes_at: new Date().toISOString(), my_vote: null, payload: { workspace_id: id } };
    mockWorkspaces().votes.push({ ...vote, id: "prop_ws_8" }, { ...vote, id: "prop_ws_9" });  // an older request was withdrawn
    const { user } = open(`w=${id}&tab=danger`);
    const yes = await screen.findAllByRole("button", { name: "Vote yes" });
    expect(yes).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Vote no" }));
    expect(await screen.findByText(/You voted no/)).toBeInTheDocument();
  });
  it("adds money for what is missing, and says when there is no real payment page", async () => {
    const pay = vi.spyOn(workspaces, "payIn");
    const { user } = open(`w=${seeded({ state: "awaiting_funds" })}`);
    const form = await screen.findByRole("form", { name: "Add money to the group wallet" });
    expect(within(form).getByLabelText(/^Amount/)).toHaveValue("7.50");
    await user.click(within(form).getByRole("button", { name: "Go to the payment page" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no real payment page");
    expect(pay).toHaveBeenCalledWith(expect.stringMatching(/^gw_/), 750);
  });
  it("suggests a recovery rule that the group can keep", async () => {
    const all = await groups.members("g_bayes");
    vi.spyOn(groups, "members").mockResolvedValue(all.filter((m) => !m.is_agent).slice(0, 2));
    open(`w=${seeded()}&tab=people`);
    expect(await screen.findByLabelText("Pieces in all")).toHaveValue(2);
  });
  it("needs a reason to switch the agent firewall off", async () => {
    const { user } = open(`w=${seeded()}&tab=tools`);
    await user.click(await button("Switch it off"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Say why");
    await user.type(screen.getByLabelText("Why switch it off?"), "No agents here");
    await user.click(await button("Switch it off"));
    expect(await screen.findByText(/Reason: "No agents here"/)).toBeInTheDocument();
  });
  it("wipes only after a request and the group's exact name", async () => {
    const wipe = vi.spyOn(workspaces, "endConfirm");
    const { user } = open(`w=${seeded()}&tab=danger`);
    await user.click(await button("Ask to end the workspace"));
    await user.click(await button("Yes, ask"));
    const name = await screen.findByLabelText(/type the group.s name/);
    await user.type(name, "wrong");
    await user.click(await button(/Delete the server/));
    expect(await screen.findByRole("alert")).toHaveTextContent("not the exact name");
    expect(wipe).not.toHaveBeenCalled();
    await user.clear(name);
    await user.type(name, bayes);
    await user.click(await button(/Delete the server/));
    expect(await screen.findByText("Being wiped")).toBeInTheDocument();
  });
  it("points to the votes when the group decides", async () => {
    open(`w=${seeded({ end: { requested_by: "u_ada", requested_at: "2026-12-20T10:00:00Z", how: "vote", proposal_id: "p1" } })}&tab=danger`);
    expect(await screen.findByText(/the group is voting/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Delete the server/ })).toBeNull();
  });
});

describe("helpers", () => {
  it("makes an age key pair in the format the age program reads", async () => {
    const k = await newAgeKey();
    expect(k.publicKey).toMatch(/^age1[a-z0-9]{58}$/);
    expect(k.privateKey).toMatch(/^AGE-SECRET-KEY-1[A-Z0-9]{58}$/);
    expect(looksLikePublicKey(k.publicKey)).toBe(true);
    expect(looksLikePublicKey(OWN_KEY)).toBe(true);
    expect(looksLikePublicKey(`${OWN_KEY.slice(0, -1)}q`)).toBe(false);
  });
  it("reads amounts, splits and sizes", () => {
    expect([toMinor("12.5"), toMinor("7"), toMinor("0,99"), toMinor("-1"), toMinor("1.234")]).toEqual([1250, 700, 99, null, null]);
    expect(splitOf({ mode: "custom", payer: "", parts: { a: "1.5" } })).toBe("Parts must be whole numbers");
    expect([bytes(10), bytes(2048), bytes(5 * 1024 ** 3)]).toEqual(["10 B", "2.0 KB", "5.0 GB"]);
  });
  it("has words for every state", () => {
    for (const state of ["requested", "awaiting_funds", "provisioning", "active", "low_balance", "grace", "paused", "failed", "ending", "ended", "enrolling", "unreachable", "detached"] as const) {
      expect(stateWords({ state, paid_until: null, grace_until: null, provider: "vultr" }, true).now).toBeTruthy();
    }
  });
});

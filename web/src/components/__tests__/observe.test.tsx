// Error reports (opt-out, a code without the message) and the staff Health screen.
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ErrorReportsCard } from "@/components/privacy/ErrorReportsCard";
import { HealthOps } from "@/components/staff/ops/HealthOps";
import { staffOps, type ServiceHealth } from "@/lib/api/staffOps";
import { codeOf, reportCrash, reportsAllowed, resetCrashReportsForTests, setReportsAllowed } from "@/lib/crash";

afterEach(() => { window.localStorage.clear(); resetCrashReportsForTests(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const boom = (message: string) => Object.assign(new TypeError(message), {
  stack: `TypeError: ${message}\n    at f (https://app.example.test/_next/static/chunks/page-1a2b.js:4:120)\n    at g (chrome-extension://x/y.js:1:1)`,
});

describe("error reports", () => {
  it("make a code from the place, never from the message, and only for the app's own files", () => {
    const code = codeOf(boom("ada@example.org"), "https://app.example.test");
    expect(code).toMatch(/^b-[0-9a-f]+$/);
    expect(codeOf(boom("something else"), "https://app.example.test")).toBe(code);
    expect(codeOf(boom("x"), "https://other.example.test")).toBe("");
    expect(codeOf("a string")).toBe("");
  });

  it("can be switched off, and then nothing is sent", async () => {
    const f = vi.fn(async () => new Response("{}", { status: 202 }));
    vi.stubGlobal("fetch", f);
    render(<ErrorReportsCard />);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(reportsAllowed()).toBe(false);
    reportCrash({ digest: "d1" }, "/home", {});
    expect(f).not.toHaveBeenCalled();
    setReportsAllowed(true);
    reportCrash({ digest: "d1" }, "/home", {});
    await waitFor(() => expect(f).toHaveBeenCalledTimes(1));
  });
});

const health: ServiceHealth = {
  checked_at: new Date().toISOString(), overall: "down", slow_ms: 1000,
  status: [{ key: "worker", label: "Background worker", state: "down", text: "Silent for 30 minutes." }],
  day: { requests: 40, errors: 2, error_rate: 5, p95_ms: 250 },
  slowest: [{ method: "GET", route: "/v1/feed/home", requests: 30, errors: 0, p50_ms: 500, p95_ms: 2500 }],
  queues: { events_waiting: 3, events_dead: 0, tasks_waiting: 1, tasks_dead: 0, oldest_event_waiting_s: 5 },
  features: [{ module: "missingpiece", channel: "labs", switched_at: new Date().toISOString(), week_over: false,
    numbers: { used: { low: 5, text: "5 to 9" }, acted: { low: 0, text: "fewer than 5" }, reports: { low: 0, text: "fewer than 5" },
      opted_out: { low: 0, text: "fewer than 5" }, requests: 12, errors: 1, error_rate: null, p95_ms: null } }],
};

describe("staff Health screen", () => {
  it("says what is broken, what is slow and how a new feature does", async () => {
    vi.spyOn(staffOps, "health").mockResolvedValue(health);
    render(<HealthOps />);
    expect(await screen.findByText("Something is broken.")).toBeInTheDocument();
    expect(screen.getByText("Silent for 30 minutes.")).toBeInTheDocument();
    expect(screen.getByText("GET /v1/feed/home")).toBeInTheDocument();
    expect(screen.getByText("5 to 9")).toBeInTheDocument();
    expect(screen.getByText("1 of 12 requests")).toBeInTheDocument();
  });
});

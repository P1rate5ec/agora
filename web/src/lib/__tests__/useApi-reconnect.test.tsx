import { act, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useApi } from "@/lib/useApi";
import { OfflineNote } from "@/components/OfflineNote";

function Screen({ load }: { load: () => Promise<string> }) {
  const s = useApi(load);
  return <p>{s.error ?? s.data ?? "loading"}</p>;
}

describe("a dropped connection", () => {
  it("loads again by itself when the connection returns", async () => {
    const load = vi.fn<() => Promise<string>>().mockRejectedValueOnce(new Error("Could not reach Agora.")).mockResolvedValue("here");
    render(<Screen load={load} />);
    await screen.findByText("Could not reach Agora.");
    await act(async () => { window.dispatchEvent(new Event("online")); });
    await screen.findByText("here");
    await act(async () => { window.dispatchEvent(new Event("online")); });
    expect(load).toHaveBeenCalledTimes(2);  // a screen that loaded is left alone
  });

  it("says so while offline, and only then", async () => {
    const online = vi.spyOn(navigator, "onLine", "get").mockReturnValue(true);
    render(<OfflineNote />);
    expect(screen.queryByRole("status")).toBeNull();
    online.mockReturnValue(false);
    await act(async () => { window.dispatchEvent(new Event("offline")); });
    expect(screen.getByRole("status")).toHaveTextContent("You're offline");
    online.mockReturnValue(true);
    await act(async () => { window.dispatchEvent(new Event("online")); });
    expect(screen.queryByRole("status")).toBeNull();
    online.mockRestore();
  });
});

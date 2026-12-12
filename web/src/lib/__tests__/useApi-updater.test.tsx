// Review C-low: deferred commits (undo toasts, older pages) wrote back a list captured earlier and resurrected rows.
import { expect, it } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { useApi } from "@/lib/useApi";

it("setData with an updater works on the latest data, not a stale copy", async () => {
  const { result } = renderHook(() => useApi(async () => [{ id: "a", s: "pending" }, { id: "b", s: "pending" }]));
  await waitFor(() => expect(result.current.data).toHaveLength(2));
  const stale = result.current;  // what a deferred callback captured
  act(() => { result.current.setData((cur) => (cur ?? []).filter((x) => x.id !== "a")); });
  act(() => { stale.setData((cur) => (cur ?? []).map((x) => (x.id === "b" ? { ...x, s: "declined" } : x))); });
  expect(result.current.data).toEqual([{ id: "b", s: "declined" }]);
  act(() => { result.current.setData([{ id: "c", s: "x" }]); });
  expect(result.current.data).toEqual([{ id: "c", s: "x" }]);
});

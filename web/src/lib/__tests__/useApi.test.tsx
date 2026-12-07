import { describe, expect, it } from "vitest";
import { act, renderHook, waitFor } from "@testing-library/react";
import { useApi } from "../useApi";

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

describe("useApi (audit M12)", () => {
  it("clears data and shows loading when the deps change", async () => {
    const calls: Record<string, ReturnType<typeof deferred<string>>> = { a: deferred(), b: deferred() };
    const { result, rerender } = renderHook(({ id }) => useApi(() => calls[id]!.promise, [id]), { initialProps: { id: "a" } });
    await act(async () => calls.a!.resolve("group A"));
    expect(result.current.data).toBe("group A");
    expect(result.current.loading).toBe(false);

    rerender({ id: "b" });
    expect(result.current.data).toBeUndefined();
    expect(result.current.loading).toBe(true);
    await act(async () => calls.b!.reject(new Error("not found")));
    expect(result.current.data).toBeUndefined();
    expect(result.current.error).toBe("not found");
    expect(result.current.loading).toBe(false);
  });

  it("clears an old error when the deps change", async () => {
    const calls: Record<string, ReturnType<typeof deferred<string>>> = { a: deferred(), b: deferred() };
    const { result, rerender } = renderHook(({ id }) => useApi(() => calls[id]!.promise, [id]), { initialProps: { id: "a" } });
    await act(async () => calls.a!.reject(new Error("boom")));
    expect(result.current.error).toBe("boom");
    rerender({ id: "b" });
    expect(result.current.error).toBeNull();
    expect(result.current.loading).toBe(true);
  });

  it("ignores a response from a superseded request", async () => {
    const calls: Record<string, ReturnType<typeof deferred<string>>> = { a: deferred(), b: deferred() };
    const { result, rerender } = renderHook(({ id }) => useApi(() => calls[id]!.promise, [id]), { initialProps: { id: "a" } });
    rerender({ id: "b" });
    await act(async () => calls.b!.resolve("person B"));
    expect(result.current.data).toBe("person B");
    // The slow answer for A arrives late: it must not replace B.
    await act(async () => calls.a!.resolve("person A"));
    expect(result.current.data).toBe("person B");
    expect(result.current.loading).toBe(false);
    // A late failure is ignored as well.
    const c = deferred<string>();
    const d = deferred<string>();
    const calls2 = [c, d];
    let i = 0;
    const h = renderHook(({ k }) => useApi(() => calls2[i++]!.promise, [k]), { initialProps: { k: 1 } });
    h.rerender({ k: 2 });
    await act(async () => d.resolve("ok"));
    await act(async () => c.reject(new Error("late")));
    expect(h.result.current.error).toBeNull();
    expect(h.result.current.data).toBe("ok");
  });

  it("reload refetches quietly, keeping the current data on screen", async () => {
    let n = 0;
    const pending: ReturnType<typeof deferred<number>>[] = [];
    const { result } = renderHook(() => useApi(() => { n++; const d = deferred<number>(); pending.push(d); return d.promise; }, []));
    await act(async () => pending[0]!.resolve(1));
    expect(result.current.data).toBe(1);
    act(() => result.current.reload());
    await waitFor(() => expect(n).toBe(2));
    expect(result.current.loading).toBe(false);
    expect(result.current.data).toBe(1);
    await act(async () => pending[1]!.resolve(2));
    expect(result.current.data).toBe(2);
    expect(result.current.loading).toBe(false);
  });

  it("setData wins over a fetch still in flight", async () => {
    const d = deferred<string>();
    const { result } = renderHook(() => useApi(() => d.promise, []));
    act(() => result.current.setData("local"));
    await act(async () => d.resolve("server"));
    expect(result.current.data).toBe("local");
  });
});

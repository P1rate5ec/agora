import { describe, expect, it } from "vitest";
import { allocate, moneyText, parseAmount, plainAmount, signedMoney } from "@/lib/money";
import { parsePercent } from "@/components/payments/PlanForm";

describe("exact money text", () => {
  it("writes every currency with its own number of decimals and its code", () => {
    expect(moneyText(1250, "CAD")).toBe("12.50\u00a0CAD");
    expect(moneyText(5, "USD")).toBe("0.05\u00a0USD");
    expect(moneyText(123456789, "EUR")).toBe("1,234,567.89\u00a0EUR");
    expect(moneyText(1200, "JPY")).toBe("1,200\u00a0JPY");
    expect(moneyText(1500, "BTC")).toBe("0.00001500\u00a0BTC");
    expect(plainAmount(-300, "CAD")).toBe("\u22123.00");
    expect(signedMoney(300, "CAD")).toBe("+3.00\u00a0CAD");
  });
  it.each([["25", 2500], ["25.5", 2550], ["25,50", 2550], ["1,250.00", 125000], ["1 250.00", 125000], [" 0.05 ", 5], ["0", 0]])("reads %j exactly", (t, n) => expect(parseAmount(t, "CAD")).toBe(n));
  it.each(["", "abc", "-5", "1.999", "1e3", "1,25,0", "0x10", "Infinity", "99999999999999999"])("refuses %j", (t) => expect(parseAmount(t, "CAD")).toBeNull());
  it("reads whole yen and satoshi decimals, never a fraction too small", () => {
    expect(parseAmount("1200", "JPY")).toBe(1200);
    expect(parseAmount("1200.5", "JPY")).toBeNull();
    expect(parseAmount("0.00001500", "BTC")).toBe(1500);
    expect(parseAmount("2,500", "JPY")).toBe(2500);
  });
  it("never reads 0.1 + 0.2 style rounding into cents", () => {
    for (let i = 0; i < 2000; i++) expect(parseAmount(plainAmount(i, "CAD"), "CAD")).toBe(i);
  });
  it("splits like the server: exact total, larger remainders first", () => {
    expect(allocate(1000, [1, 1, 1])).toEqual([334, 333, 333]);
    expect(allocate(100, [3333, 3333, 3334])).toEqual([33, 33, 34]);
    for (let t = 1; t < 300; t++) expect(allocate(t, [5000, 3000, 1999, 1]).reduce((a, b) => a + b, 0)).toBe(t);
  });
  it("reads percents as hundredths of a percent", () => {
    expect(parsePercent("33.33")).toBe(3333);
    expect(parsePercent("50%")).toBe(5000);
    expect(parsePercent("")).toBe(0);
    expect(parsePercent("33.333")).toBeNull();
  });
});

import { formatAmount, formatTND, parsePercent, parseTND, timeLeft } from "./format";

describe("money formatting (integer millimes)", () => {
  it("formats with 3 decimals and grouped thousands", () => {
    expect(formatAmount(1234500)).toBe("1 234,500");
    expect(formatAmount(0)).toBe("0,000");
    expect(formatAmount(5)).toBe("0,005");
    expect(formatAmount(-2500)).toBe("-2,500");
    expect(formatTND(24000)).toBe("24,000 TND");
    expect(formatAmount(null)).toBe("—");
  });

  it("parses user amounts without float drift", () => {
    expect(parseTND("24,5")).toBe(24500);
    expect(parseTND("24.500")).toBe(24500);
    expect(parseTND("0,1")).toBe(100);
    expect(parseTND("1 234,567")).toBe(1234567);
    expect(parseTND("19.99")).toBe(19990);
  });

  it("rejects ambiguous or over-precise input instead of guessing", () => {
    expect(parseTND("1.234,5")).toBeNull();
    expect(parseTND("1,2345")).toBeNull();
    expect(parseTND("abc")).toBeNull();
    expect(parseTND("")).toBeNull();
    expect(parseTND("-3")).toBeNull();
  });
});

describe("deadline countdown", () => {
  it("computes remaining hours and minutes", () => {
    const now = Date.parse("2026-01-01T10:00:00Z");
    expect(timeLeft("2026-01-01T12:30:00Z", now)).toMatchObject({ overdue: false, hours: 2, minutes: 30, label: "2 h 30" });
    expect(timeLeft("2026-01-01T09:00:00Z", now).overdue).toBe(true);
  });
});

describe("parsePercent", () => {
  it("converts percentages to basis points within 0.01–90 %", () => {
    expect(parsePercent("10")).toBe(1000);
    expect(parsePercent("12,5")).toBe(1250);
    expect(parsePercent("0.01")).toBe(1);
    expect(parsePercent("90")).toBe(9000);
    expect(parsePercent("95")).toBeNull();
    expect(parsePercent("0")).toBeNull();
    expect(parsePercent("abc")).toBeNull();
    expect(parsePercent("1.234")).toBeNull();
  });
});

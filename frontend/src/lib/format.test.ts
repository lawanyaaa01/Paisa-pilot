import { describe, expect, it } from "vitest";

import { addDays, startOfWeek } from "./dates";
import { formatMoney, formatRounded, parseRupees, toRupeeInput } from "./money";

describe("money", () => {
  it.each([
    ["120", 12_000],
    ["1,250.50", 125_050],
    ["₹ 99.9", 9_990],
    ["19.99", 1_999],
    ["0", 0],
  ])("reads %s", (text, paise) => expect(parseRupees(text)).toBe(paise));

  it.each(["", "abc", "-5", "1.234", "1e5"])("refuses %s", (text) =>
    expect(parseRupees(text)).toBeNull(),
  );

  it("groups digits the Indian way and hides empty paise", () => {
    expect(formatMoney(1_234_567_00)).toBe("₹12,34,567");
    expect(formatMoney(125_050)).toBe("₹1,250.50");
    expect(formatRounded(99_999)).toBe("₹999");
  });

  it("round-trips through an input box", () => {
    for (const paise of [5, 100, 1_999, 125_050]) {
      expect(parseRupees(toRupeeInput(paise))).toBe(paise);
    }
  });
});

describe("dates", () => {
  it("crosses month and year ends", () => {
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2028-03-01", -1)).toBe("2028-02-29");
  });

  it("starts weeks on Monday", () => {
    expect(startOfWeek("2026-12-20")).toBe("2026-12-14");
    expect(startOfWeek("2026-12-14")).toBe("2026-12-14");
  });
});

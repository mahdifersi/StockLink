import { isValidQty, nextValid } from "./QuantityStepper";

describe("quantity rules (min + step)", () => {
  it("accepts only min + k*step", () => {
    expect(isValidQty(2, 2, 2)).toBe(true);
    expect(isValidQty(4, 2, 2)).toBe(true);
    expect(isValidQty(3, 2, 2)).toBe(false);
    expect(isValidQty(1, 2, 2)).toBe(false);
    expect(isValidQty(2.5, 2, 1)).toBe(false);
  });

  it("proposes the next valid quantity without silently changing input", () => {
    expect(nextValid(3, 2, 2)).toBe(4);
    expect(nextValid(1, 5, 5)).toBe(5);
    expect(nextValid(11, 5, 5)).toBe(15);
    expect(nextValid(10, 5, 5)).toBe(10);
  });
});

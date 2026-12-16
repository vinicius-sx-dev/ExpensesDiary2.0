import test from "node:test";
import assert from "node:assert/strict";
import { localDate, month } from "../src/lib/types.ts";
test("calendário financeiro em São Paulo", () => {
  for (const [iso, expected] of [
    ["2024-03-01T02:59:59Z","2024-02-29"],
    ["2024-03-01T03:00:00Z","2024-03-01"],
    ["2025-01-01T00:00:00Z","2024-12-31"],
    ["2024-12-31T23:59:00Z","2024-12-31"],
  ]) {
    assert.equal(localDate(new Date(iso)), expected);
    assert.equal(month(new Date(iso)), expected.slice(0,7)+"-01");
  }
  assert.throws(() => localDate(new Date(NaN)), RangeError);
});

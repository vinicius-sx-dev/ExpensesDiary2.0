import test from "node:test";
import assert from "node:assert/strict";
import { ageOn, maskCpf } from "../src/lib/types.ts";

test("idade em anos completos", () => {
  assert.equal(ageOn("2008-12-25", "2026-12-25"), 18);
  assert.equal(ageOn("2008-12-26", "2026-12-25"), 17);
  assert.equal(ageOn("2012-02-29", "2026-02-28"), 13);
  assert.equal(ageOn("2012-02-29", "2026-03-01"), 14);
});
test("CPF ganha pontos enquanto é digitado", () => {
  let text = "";
  const seen = [];
  for (const digit of "52998224725") seen.push((text = maskCpf(text + digit)));
  assert.equal(text, "529.982.247-25");
  assert.equal(seen[2], "529");
  assert.equal(seen[3], "529.9");
  assert.equal(seen[8], "529.982.247");
  assert.equal(maskCpf("529.982.247-2"), "529.982.247-2");
  assert.equal(maskCpf("a1b2"), "12");
});

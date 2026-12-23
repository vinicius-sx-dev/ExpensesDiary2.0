import assert from "node:assert/strict";
import { test } from "node:test";
import { alertPlan } from "../src/lib/alerts.ts";

const habit = (strategy, alert_at) => ({
  strategy, title: `T ${strategy}`, body: "R$ 10,00", discreet_body: "Abra o app", alert_at,
});
const now = new Date("2026-12-23T12:00:00-03:00");

test("four weeks, one per day, best saving first and weekly limit", () => {
  const plan = alertPlan([
    habit("fast_food", "2026-12-25T18:00:00-03:00"),
    habit("games", "2026-12-25T15:00:00-03:00"),
    habit("events", "2026-12-26T15:00:00-03:00"),
    habit("beauty", "2026-12-27T15:00:00-03:00"),
  ], 2, false, now);
  assert.equal(plan.length, 8);
  assert.deepEqual(new Set(plan.map((p) => p.title)), new Set(["T fast_food", "T events"]));
  assert.equal(new Set(plan.map((p) => p.key)).size, 8);
});

test("past, missing or invalid dates never schedule and discreet hides values", () => {
  assert.equal(alertPlan([habit("a", null), habit("b", "lixo")], 2, false, now).length, 0);
  const plan = alertPlan([habit("a", "2026-12-20T15:00:00-03:00")], 2, true, now);
  assert.equal(plan.length, 3);
  assert.ok(plan.every((p) => p.date > now && !p.body.includes("R$")));
});

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  headline, kindOf, matching, missingLists, names, newDecision, newestRuns, policyChoices, readings, refusalText, rulesOf,
} from "../../../src/cloud_crawler_appliance/web/files/logic.js";

const real = JSON.parse(readFileSync(process.env.CC_ANSWERS, "utf8"));

test("the three rules of the sample decision, from the tools' own answers", () => {
  const rules = rulesOf(real.decision, real.drift.findings);
  assert.deepEqual(rules.map((r) => r.word), ["Broken", "Broken", "Holds"]);
  assert.match(rules[0].why, /^Azure Advisor has \d+ open, on hcw-sample-sql-01/);
  assert.match(rules[1].why, /on hcw-sample-redis-01\. The first retires on 2027-03-31\.$/);
  assert.equal(headline(rules), "Two rules are broken");
});

test("every list a run brings back is recognised, and one that is missing is named", () => {
  assert.deepEqual(real.records.map(kindOf).sort(), ["group", "policy", "recommendation", "retirement", "subscription"]);
  assert.deepEqual(missingLists(real.records), []);
  assert.deepEqual(missingLists(real.records.filter((r) => kindOf(r) !== "retirement")), ["The retirements list"]);
});

test("readings are in plain words, found by any of them, and listed once", () => {
  const all = readings([...real.records, ...real.records]);
  assert.equal(all.length, readings(real.records).length);
  assert.ok(all.every((r) => r.text && r.label && typeof r.where === "string"));
  assert.ok(matching(all, "group", "").length === 2);
  assert.ok(matching(all, "all", "REDIS").some((r) => r.kind === "retirement" && r.note === "Retires on 2027-03-31"));
  assert.deepEqual(matching(all, "policy", "redis"), []);
});

test("a rule nothing answered is not known, whatever the others say", () => {
  const rules = rulesOf(real.decision, []);
  assert.ok(rules.every((r) => r.verdict === "unknown"));
  assert.equal(headline(rules), "Your rules have not been checked yet");
  const [first] = real.decision.claims;
  const both = ["supported", "unknown"].map((verdict) => ({ claimId: first.claimId, verdict, observed: {} }));
  assert.equal(rulesOf(real.decision, both)[0].verdict, "unknown");
});

test("headlines", () => {
  const of = (...verdicts) => headline(verdicts.map((verdict) => ({ verdict })));
  assert.equal(of("contradicted", "unknown", "supported"), "One rule is broken, and one rule could not be checked");
  assert.equal(of("unknown", "unknown", "supported"), "Two rules could not be checked");
  assert.equal(of("supported", "not-applicable"), "Everything checked matches your rules");
  assert.equal(headline([]), "No rules to check yet");
});

test("the newest run of each subscription is the one shown", () => {
  const item = (run, at, subscriptionId) => ({ evidenceId: `${run}-${subscriptionId}`, collectionRunId: run, retrievedAt: at, subscriptionId });
  const runs = newestRuns([
    item("b", "2026-12-26T12:00:00Z", null), item("b", "2026-12-26T12:00:00Z", "s1"), item("a", "2026-12-26T09:00:00Z", "s1"),
    item("c", "2026-12-26T08:00:00Z", "s2"), { evidenceId: "by hand", collectionRunId: null, retrievedAt: "2026-12-27T00:00:00Z" },
  ]);
  assert.deepEqual(runs.map((r) => r.ids), [["b-null", "b-s1"], ["c-s2"]]);
});

test("only a policy assigned to a subscription can be made a rule", () => {
  const [choice] = policyChoices(real.records);
  assert.equal(choice.name, "HCW sample baseline initiative");
  const higher = structuredClone(real.records.filter((r) => kindOf(r) === "policy"));
  higher[0].payload.rows[0].scope = "/providers/microsoft.management/managementgroups/hcw-sample";
  assert.deepEqual(policyChoices(higher), []);
  const made = newDecision({ name: "n", subscriptions: ["s"], advisor: true, retirement: true, policy: choice });
  assert.deepEqual(made.claims.map((c) => c.detectorId), ["advisor-findings", "retirement-exposure", "policy-assignment-present"]);
});

test("names and refusals", () => {
  assert.equal(names(["a", "b", "b", "", "c", "d", "e"]), "a, b, c and 2 more");
  assert.equal(names(["a", "b"]), "a and b");
  assert.equal(names([]), "");
  assert.equal(refusalText("Error executing tool x: invalid_state: the proposal is approved, not open"), "The proposal is approved, not open.");
  assert.equal(refusalText(""), "The app refused, without saying why.");
});

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  headline, kindOf, matching, missingLists, names, newDecision, newestRuns, policyChoices, readingProblem, readings,
  refusalText, rulesOf, unanswered,
} from "../../../src/cloud_crawler_appliance/web/files/logic.js";

const real = JSON.parse(readFileSync(process.env.CC_ANSWERS, "utf8"));

test("the three rules of the sample decision, from the tools' own answers", () => {
  const rules = rulesOf(real.decision, real.drift);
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
  const rules = rulesOf(real.decision, { findings: [] });
  assert.ok(rules.every((r) => r.verdict === "unknown"));
  assert.equal(headline(rules), "Your rules have not been checked yet");
  const [first] = real.decision.claims;
  const mixed = { findings: [], byClaim: { [first.claimId]: { supported: 300, contradicted: 0, unknown: 1, notApplicable: 0 } } };
  assert.equal(rulesOf(real.decision, mixed)[0].verdict, "unknown"); // counted, though no finding fitted in the answer
  mixed.byClaim[first.claimId].contradicted = 2;
  assert.match(rulesOf(real.decision, mixed)[0].why, /^Azure Advisor has 2 open\. Part of it could not be checked\.$/);
});

test("a rule judged on a reading older than it allows is not known", () => {
  const read = new Map(real.evidence.map((e) => [e.evidenceId, e.retrievedAt]));
  const at = (hours) => rulesOf(real.decision, real.drift, read, Date.parse(real.evidence[0].retrievedAt) + hours * 3600000).map((r) => r.word);
  assert.deepEqual(at(23), ["Broken", "Broken", "Holds"]);
  assert.deepEqual(at(25), ["Not known", "Not known", "Not known"]);
});

test("what a reading could not get is said", () => {
  const run = { sources: [{ tool: "group_list", status: "ok" }, { tool: "policy_assignment_list", status: "tool_error" }] };
  assert.deepEqual(unanswered(run), ["the policy list"]);
  assert.equal(readingProblem([], 2), "");
  assert.match(readingProblem([{ subscription: "s1", lists: unanswered(run) }], 1), /^Azure did not answer: the policy list\. /);
  assert.match(readingProblem([{ subscription: "s1", lists: ["x"] }, { subscription: "s2", words: "No." }], 2), /^Subscription s1: .* Subscription s2: No\. /);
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

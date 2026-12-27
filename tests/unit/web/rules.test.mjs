import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { readings, rulesOf } from "../../../src/cloud_crawler_appliance/web/files/logic.js";
import { RULES, draftOf, fromFile, gap, newRule, rulesFrom, sentence, toDecision, words } from "../../../src/cloud_crawler_appliance/web/files/rules.js";

const real = JSON.parse(readFileSync(process.env.CC_ANSWERS, "utf8"));

test("the form offers exactly the rules the engine has, and says rightly which need a file", () => {
  const engine = Object.fromEntries(real.detectors.map((d) => [d.detectorId, !d.readsAzure]));
  assert.deepEqual(Object.fromEntries(Object.entries(RULES).map(([k, r]) => [k, Boolean(r.needsFile)])), engine);
});

test("every rule the form makes is one the engine takes, and opens in the form again unchanged", () => {
  assert.ok(real.saved.length > Object.keys(RULES).length);
  for (const { name, sent, decision } of real.saved) {
    const draft = draftOf(decision);
    assert.ok(draft.rules.every((r) => r.kind), name);
    const again = toDecision(draft);
    assert.deepEqual(again.supersedes, [decision.decisionId], name); // changing one in use replaces it
    assert.deepEqual({ ...again, supersedes: [] }, { ...sent, ...again, supersedes: [], claims: sent.claims, scope: again.scope }, name);
    assert.deepEqual(again.scope.resourceGroupNames, sent.scope.resourceGroupNames, name);
  }
});

test("every rule gets an answer in words, with an added file and a reading", () => {
  for (const { name, decision, drift } of real.saved) {
    for (const rule of rulesOf(decision, drift)) {
      assert.ok(rule.word && rule.why && !/undefined|null|\[object/.test(rule.why + rule.text), `${name}: ${rule.text} ${rule.why}`);
      for (const hit of rule.hits) assert.ok(hit.name && hit.said && !/undefined|\[object/.test(hit.said), `${name}: ${JSON.stringify(hit)}`);
    }
  }
});

test("a rule the form cannot show is kept exactly as it is", () => {
  const { decision } = real.saved.find((s) => s.name === "zone-redundancy");
  const odd = structuredClone(decision);
  odd.claims[0].parameters = { minimumZones: 3 };
  odd.claims[1].statement = "Written by hand";
  const draft = draftOf(odd);
  assert.ok(draft.rules.every((r) => r.raw));
  const back = toDecision(draft).claims;
  assert.deepEqual(back[0].parameters, { minimumZones: 3 });
  assert.deepEqual([back[1].statement, back[1].severity, back[1].maxAgeHours, back[1].selector], ["Written by hand", odd.claims[1].severity, 168, odd.claims[1].selector]);
});

test("a decision saved to a file opens again, and so does one of the samples", () => {
  const { decision, sent } = real.saved[0];
  const { supersedes, ...file } = toDecision(draftOf(decision, { copy: true }));
  assert.deepEqual(supersedes, []);
  const opened = fromFile(JSON.parse(JSON.stringify(file)));
  assert.equal(opened.replaces, null);
  assert.deepEqual(toDecision(opened).claims, sent.claims);
  const sample = JSON.parse(readFileSync(new URL("../../../samples/decision-wave-one.json", import.meta.url), "utf8"));
  assert.equal(toDecision(fromFile(sample)).claims.length, sample.claims.length);
  for (const no of [null, 3, {}, { title: "x" }, { claims: [] }, []]) assert.equal(fromFile(no), null);
});

test("what is missing is named before anything is sent", () => {
  assert.equal(gap(newRule("advisor-findings")), "");
  assert.match(gap(newRule("region-allowed")), /still needs: regions/);
  assert.match(gap(newRule("policy-assignment-present")), /still needs: which policy/);
  assert.match(gap(newRule("type-allowed", { types: ["a/b", "c/d"] })), /^Name one type/);
  assert.equal(gap(newRule("type-allowed", { mode: "only", types: ["a/b", "c/d"] })), "");
  assert.equal(gap(newRule("tag-required", { tag: "owner" })), "");
});

test("a rule can be made from what was read", () => {
  const made = readings(real.records).flatMap((item) => rulesFrom(item));
  assert.ok(made.length && made.every((r) => !gap(r) && sentence(r)));
  assert.deepEqual(new Set(made.map((r) => r.kind)), new Set(["advisor-findings", "retirement-exposure", "region-allowed", "type-allowed"]));
});

test("sentences and lists", () => {
  assert.equal(sentence(newRule("region-allowed", { regions: ["a", "b", "c"] }, { tags: { env: "prod" } })), "Everything is in a, b or c (only tagged env=prod)");
  assert.deepEqual(words(" a, b,,a\nc "), ["a", "b", "c"]);
});

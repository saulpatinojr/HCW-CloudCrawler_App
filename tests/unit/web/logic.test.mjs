import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import {
  csv, fileKind, filesOf, headline, kindOf, linkOf, matching, missingLists, names, newestRuns, policyChoices, readingProblem, readings,
  refusalText, rulesOf, sorted, suggestions, textOf, trend, unanswered, valuesOf,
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
  assert.deepEqual(real.records.map(kindOf).sort(), ["group", "policy", ...Array(5).fill("recommendation"), "resource", "retirement", "subscription"]);
  assert.deepEqual(missingLists(real.records), []);
  assert.deepEqual(missingLists(real.records.filter((r) => kindOf(r) !== "retirement")), ["The retirements list did not come back"]);
  const one = real.records.findIndex((r) => kindOf(r) === "recommendation");
  assert.deepEqual(missingLists(real.records.toSpliced(one, 1)), ["Some kinds of recommendation did not come back"]);
  const cut = structuredClone(real.records);
  cut.find((r) => kindOf(r) === "resource").payload.truncated = true;
  assert.deepEqual(missingLists(cut), ["The list of resources is not complete"]);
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

test("a rule is not known once the first of its readings has run out", () => {
  const read = Date.parse(real.evidence[0].retrievedAt);
  const at = (hours, drift = real.drift) => rulesOf(real.decision, drift, read + hours * 3600000).map((r) => r.word);
  assert.deepEqual(at(23), ["Broken", "Broken", "Holds"]);
  assert.deepEqual(at(25), ["Not known", "Not known", "Not known"]);
  assert.deepEqual(at(25, { ...real.drift, findings: [] }), ["Not known", "Not known", "Not known"]); // however few findings came along
  // a rule that takes readings of a week is still not answered from one of Azure that counts for a day
  const week = real.saved.find((s) => s.name === "region-allowed");
  const { claimId } = week.decision.claims.at(-1);
  assert.equal(week.decision.evidenceRequirements.at(-1).maxAgeHours, 168);
  assert.ok(Date.parse(week.drift.countsUntil[claimId]) <= read + 24.1 * 3600000);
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
  assert.equal(of("not-applicable", "not-applicable"), "Nothing was found that your rules are about");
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
});

test("names and refusals", () => {
  assert.equal(names(["a", "b", "b", "", "c", "d", "e"]), "a, b, c and 2 more");
  assert.equal(names(["a", "b"]), "a and b");
  assert.equal(names([]), "");
  assert.equal(refusalText("Error executing tool x: invalid_state: the proposal is approved, not open"), "The proposal is approved, not open.");
  assert.equal(refusalText(""), "The app refused, without saying why.");
});

test("a resource an added file describes is listed once, with what the file says", () => {
  const all = readings([...real.files, ...real.records]);
  const ids = all.filter((r) => r.kind === "resource").map((r) => r.id.toLowerCase());
  assert.equal(new Set(ids).size, ids.length);
  assert.ok(all.some((r) => r.kind === "resource" && r.tags && Object.keys(r.tags).length));
  const hints = suggestions(all);
  assert.equal(hints.regions[0], "centralus"); // the most common first
  assert.ok(hints.tags.length && hints.types.length && hints.skus.length && hints.groups.length === 2);
});

test("a recommendation about a retirement is listed as the retirement, not twice", () => {
  const all = readings(real.records);
  const [gone] = all.filter((r) => r.kind === "retirement");
  assert.ok(!all.some((r) => r.kind === "recommendation" && r.id === gone.id && r.text === gone.text));
});

test("filters, order and the values a filter offers", () => {
  const all = readings(real.records);
  const high = matching(all, "recommendation", "", { impact: "High", category: "" });
  assert.ok(high.length && high.every((r) => r.impact === "High"));
  assert.deepEqual(valuesOf([{ a: "b" }, { a: "B" }, { a: "a" }, {}], "a"), ["a", "B"]);
  const impacts = sorted(all, "").filter((r) => r.kind === "recommendation").map((r) => r.impact);
  assert.deepEqual(impacts, [...impacts].sort((a, b) => ["High", "Medium", "Low"].indexOf(a) - ["High", "Medium", "Low"].indexOf(b)));
  assert.equal(sorted(all, "name").length, all.length);
});

test("a spreadsheet never runs what a name says", () => {
  const [head, line] = csv([{ label: "Resource", text: '=HYPERLINK("x")', note: "a,b", where: "-1" }]).split("\r\n");
  assert.match(head, /^"Kind","What"/);
  assert.ok(line.startsWith(`"Resource","'=HYPERLINK(""x"")","a,b","'-1"`));
});

test("a spreadsheet that separates with semicolons runs nothing either", () => {
  // Such a program starts a cell after every semicolon and line break, and drops the quotes in front of it.
  const names = ["a;=1+1", 'b;"=1+1;c', 'd;""\t=1', "e\n+1", "f\r\n@x", "g;-1;=2", "\r=3", 'h\n""=4', "=5;=6", "i\t=1"];
  const file = csv(names.map((text) => ({ label: "Resource", text })));
  for (const part of file.split(/[;\t\r\n]/)) assert.doesNotMatch(part, /^"*[=+\-@\t]/, JSON.stringify(part));
  assert.ok(file.includes(`"a;'=1+1"`) && file.includes(`"b;""'=1+1;c"`) && file.includes(`"'=5;'=6"`) && file.includes(`"'\r'=3"`));
  const harmless = "one; two-three = four; größe\nfive";
  assert.ok(csv([{ text: harmless }]).includes(`"${harmless}"`));
});

test("only Microsoft's own https pages become links", () => {
  assert.equal(linkOf("https://learn.microsoft.com/azure"), "https://learn.microsoft.com/azure");
  for (const bad of ["javascript:alert(1)", "http://learn.microsoft.com/", "https://microsoft.com.example.test/", "https://notmicrosoft.com/", "", undefined]) assert.equal(linkOf(bad), null, String(bad));
});

test("files: what they are, how they are read, and when they stop counting", () => {
  assert.equal(fileKind([]), "arg-export");
  assert.equal(fileKind({ data: [] }), "arg-export");
  assert.equal(fileKind({ version: 4, resources: [] }), "tf-state");
  assert.equal(fileKind({ resource_changes: [] }), "tf-plan");
  for (const no of [null, {}, "x", 3]) assert.equal(fileKind(no), null);
  assert.equal(textOf(new Uint8Array([0xef, 0xbb, 0xbf, 0x7b, 0x7d])), "{}");
  assert.equal(textOf(new Uint8Array([0xff, 0xfe, 0x7b, 0, 0x7d, 0])), "{}");
  const file = { kind: "arg-export", expiresAt: "2026-12-26T00:00:00Z" };
  assert.equal(filesOf([file, { kind: "azure-mcp-result" }], Date.parse("2026-12-25T00:00:00Z")).length, 1);
  assert.equal(filesOf([file], Date.parse("2026-12-27T00:00:00Z")).length, 0);
});

test("the line of past scores leaves a gap where nothing could be scored", () => {
  const past = [100, null, 50, 0].map((score, i) => ({ evaluatedAt: `2026-12-2${i}T00:00:00Z`, summary: { score } }));
  const { path, points } = trend(past, 300, 100);
  assert.equal(path, "M0.0 0.0M200.0 50.0L300.0 100.0");
  assert.deepEqual(points.map((p) => p.score), [100, 50, 0]);
});

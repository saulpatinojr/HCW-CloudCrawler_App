// What the records mean, in plain words. No page and no network here, so tests/unit/test_web_logic.py can run it.
// Nothing is judged here: a verdict, the score and the coverage always come from the engine.

export const KINDS = {
  recommendation: "Recommendations",
  retirement: "Retirements",
  policy: "Policies",
  group: "Resource groups",
  subscription: "Subscriptions",
};
const ONE = {
  recommendation: "Recommendation",
  retirement: "Retirement",
  policy: "Policy",
  group: "Resource group",
  subscription: "Subscription",
};
const LISTS = {
  recommendation: "The recommendations list",
  retirement: "The retirements list",
  policy: "The policy list",
  group: "The resource group list",
  subscription: "The subscription list",
};
const TOOLS = {
  subscription_list: "subscription",
  group_list: "group",
  policy_assignment_list: "policy",
};

export const lastPart = (id) => String(id || "").split("/").filter(Boolean).at(-1) || "";

export function names(list, most = 3) {
  const all = [...new Set(list.filter(Boolean))];
  const shown = all.slice(0, most);
  if (all.length > most) return `${shown.join(", ")} and ${all.length - most} more`;
  return shown.length > 1 ? `${shown.slice(0, -1).join(", ")} and ${shown.at(-1)}` : shown.join("");
}

export function kindOf(evidence) {
  const { tool, parametersRedacted: asked = {} } = evidence.provenance;
  if (tool === "advisor_recommendation_list") return "retirement-date" in asked ? "retirement" : "recommendation";
  return TOOLS[tool] || null;
}

// The runs to show: the newest one of each subscription. `list` is evidence_list's answer.
export function newestRuns(list) {
  const runs = new Map();
  for (const item of list) {
    if (!item.collectionRunId) continue;
    const run = runs.get(item.collectionRunId) || { at: item.retrievedAt, subscription: null, ids: [] };
    run.subscription ??= item.subscriptionId;
    run.ids.push(item.evidenceId);
    runs.set(item.collectionRunId, run);
  }
  const newest = new Map();
  for (const run of runs.values()) {
    if (!run.subscription) continue;
    const held = newest.get(run.subscription);
    if (!held || Date.parse(run.at) > Date.parse(held.at)) newest.set(run.subscription, run);
  }
  return [...newest.values()];
}

// The lists a run asked for that are not among its records.
export function missingLists(records) {
  const got = new Set(records.map(kindOf));
  return Object.keys(LISTS).filter((kind) => !got.has(kind)).map((kind) => LISTS[kind]);
}

function reading(kind, row) {
  if (kind === "recommendation" || kind === "retirement") {
    const where = row.impactedValue || lastPart(row.resourceId);
    if (kind === "retirement") {
      return { text: row.problem || "A service is being retired", note: row.retirementDate ? `Retires on ${row.retirementDate.slice(0, 10)}` : "No date given", where };
    }
    const open = !row.status || row.status === "New";
    return { text: row.problem || "A recommendation", note: `${row.impact || "Unknown"} impact, ${open ? "open" : String(row.status).toLowerCase()}`, where, bad: open && row.impact === "High" };
  }
  const name = row.displayName || row.name || lastPart(row.id) || "(no name)";
  if (kind === "policy") {
    const off = String(row.enforcementMode || "").toLowerCase() === "donotenforce";
    return { text: name, note: off ? "Assigned, reports only" : "Assigned", where: lastPart(row.scope) };
  }
  if (kind === "group") return { text: name, note: row.location || "", where: name };
  return { text: name, note: row.state || "", where: row.subscriptionId || lastPart(row.id) };
}

export function readings(records) {
  const order = Object.keys(KINDS);
  const seen = new Set();
  const all = [];
  for (const record of records) {
    const kind = kindOf(record);
    if (!kind) continue;
    for (const row of record.payload?.rows || []) {
      const item = { kind, label: ONE[kind], ...reading(kind, row) };
      const key = JSON.stringify([kind, row.id || row.subscriptionId || item]);
      if (seen.has(key)) continue; // every run lists the subscriptions, so two runs list them twice
      seen.add(key);
      all.push(item);
    }
  }
  return all.sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind));
}

export function matching(all, kind, words) {
  const wanted = words.trim().toLowerCase();
  return all.filter((r) => (kind === "all" || r.kind === kind)
    && (!wanted || `${r.label} ${r.text} ${r.note} ${r.where}`.toLowerCase().includes(wanted)));
}

// Policies a rule can name: those assigned to a subscription itself, which is where the engine looks.
export function policyChoices(records) {
  const choices = new Map();
  for (const record of records) {
    if (kindOf(record) !== "policy") continue;
    for (const row of record.payload?.rows || []) {
      if (!row.policyDefinitionId || !/^\/subscriptions\/[^/]+$/i.test(row.scope || "")) continue;
      choices.set(`${row.policyDefinitionId} ${row.scope}`, { name: row.displayName || row.name, definition: row.policyDefinitionId, scope: row.scope });
    }
  }
  return [...choices.values()].sort((a, b) => String(a.name).localeCompare(String(b.name)));
}

const VERDICTS = {
  supported: { word: "Holds", tone: "ok" },
  contradicted: { word: "Broken", tone: "bad" },
  unknown: { word: "Not known", tone: "warn" },
  "not-applicable": { word: "Nothing to check", tone: "soft" },
};

function why(claim, verdict, findings) {
  const hit = findings.filter((f) => f.verdict === verdict);
  const where = names(hit.map((f) => lastPart(f.resourceId)));
  if (verdict === "unknown") return "What it needs was not read. Read Azure to check it.";
  if (claim.detectorId === "advisor-findings") {
    if (verdict === "contradicted") return `Azure Advisor has ${hit.length} open${where ? `, on ${where}` : ""}.`;
    const risk = hit.filter((f) => f.observed.acceptedRisk).length;
    return risk ? `None is open. ${risk} dismissed or postponed in Azure Advisor.` : "Azure Advisor has none open.";
  }
  if (claim.detectorId === "retirement-exposure") {
    if (verdict === "supported") return "Azure lists none.";
    const dates = hit.map((f) => f.observed.retirementDate).filter(Boolean).sort();
    return `${hit.length} found${where ? `, on ${where}` : ""}${dates.length ? `. The first retires on ${dates[0].slice(0, 10)}` : ""}.`;
  }
  if (claim.detectorId === "policy-assignment-present") {
    return verdict === "supported" ? "It is assigned." : "It is not assigned to the subscription.";
  }
  if (verdict === "contradicted") return `${hit.length} of ${findings.length} do not match${where ? `: ${where}` : ""}.`;
  return verdict === "supported" ? `${hit.length} checked, all match.` : "Nothing in scope.";
}

// One line for each rule of a decision, from the findings of its last evaluation. The worst answer speaks for the rule.
export function rulesOf(decision, findings) {
  return decision.claims.map((claim) => {
    const mine = findings.filter((f) => f.claimId === claim.claimId);
    const has = (verdict) => mine.some((f) => f.verdict === verdict);
    const verdict = ["contradicted", "unknown", "supported", "not-applicable"].find(has) || "unknown";
    return { claimId: claim.claimId, text: claim.statement, verdict, ...VERDICTS[verdict], why: why(claim, verdict, mine) };
  });
}

const count = (n, one, many) => `${["No", "One", "Two", "Three", "Four", "Five"][n] || n} ${n === 1 ? one : many}`;

export function headline(rules) {
  if (!rules.length) return "No rules to check yet";
  const broken = rules.filter((r) => r.verdict === "contradicted").length;
  const unknown = rules.filter((r) => r.verdict === "unknown").length;
  if (unknown === rules.length) return "Your rules have not been checked yet";
  if (broken && unknown) return `${count(broken, "rule is", "rules are")} broken, and ${count(unknown, "rule", "rules").toLowerCase()} could not be checked`;
  if (broken) return `${count(broken, "rule is", "rules are")} broken`;
  if (unknown) return `${count(unknown, "rule", "rules")} could not be checked`;
  return "Everything checked matches your rules";
}

export function newDecision({ name, subscriptions, advisor, retirement, policy }) {
  const claim = (statement, detectorId, parameters, property, value, severity) => ({
    statement, detectorId, parameters, expectation: { property, operator: "eq", value }, severity, maxAgeHours: 24,
  });
  const claims = [];
  if (advisor) claims.push(claim("No high-impact reliability recommendation is open", "advisor-findings", { category: "HighAvailability", impact: "High" }, "openFindings", 0, "high"));
  if (retirement) claims.push(claim("Nothing depends on a service retiring within 180 days", "retirement-exposure", { withinDays: 180 }, "exposedResources", 0, "high"));
  if (policy) claims.push(claim(`The policy “${policy.name}” is assigned to the subscription`, "policy-assignment-present", { policyDefinitionId: policy.definition, scope: policy.scope }, "assigned", true, "medium"));
  return { title: name, decision: claims.map((c) => `${c.statement}.`).join(" "), scope: { subscriptionIds: subscriptions }, sourceType: "human", claims };
}

// A tool's refusal is "code: words". The words are for a person; the code is not.
export const refusalText = (text) => {
  const words = String(text || "").replace(/^Error executing tool \w+: /, "").replace(/^[a-z_]+: /, "").trim();
  return words ? `${words[0].toUpperCase()}${words.slice(1)}${/[.!?]$/.test(words) ? "" : "."}` : "The app refused, without saying why.";
};

export const reviewTitle = (title) => String(title).replace(/^Claim contradicted: /, "No longer true: ");

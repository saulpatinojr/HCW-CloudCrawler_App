// What the records mean, in plain words. No page and no network here, so tests/unit/test_web_logic.py can run it.
// Nothing is judged here: a verdict, the score and the coverage always come from the engine.

import { CATEGORIES, RULES } from "./rules.js";

export const KINDS = {
  recommendation: "Recommendations",
  retirement: "Retirements",
  resource: "Resources",
  policy: "Policies",
  group: "Resource groups",
  subscription: "Subscriptions",
};
const ONE = {
  recommendation: "Recommendation",
  retirement: "Retirement",
  resource: "Resource",
  policy: "Policy",
  group: "Resource group",
  subscription: "Subscription",
};
const LISTS = {
  recommendation: "The recommendations list",
  retirement: "The retirements list",
  resource: "The list of resources",
  policy: "The policy list",
  group: "The resource group list",
  subscription: "The subscription list",
};
const TOOLS = {
  subscription_list: "subscription",
  group_list: "group",
  policy_assignment_list: "policy",
  group_resource_list: "resource",
};
const FILES = { "arg-export": "Azure inventory", "tf-state": "Terraform state", "tf-plan": "Terraform plan" };
const ADVISOR_LISTS = Object.keys(CATEGORIES).length; // one for each category

export const lastPart = (id) => String(id || "").split("/").filter(Boolean).at(-1) || "";

export function names(list, most = 3) {
  const all = [...new Set(list.filter(Boolean))];
  const shown = all.slice(0, most);
  if (all.length > most) return `${shown.join(", ")} and ${all.length - most} more`;
  return shown.length > 1 ? `${shown.slice(0, -1).join(", ")} and ${shown.at(-1)}` : shown.join("");
}

export function kindOf(evidence) {
  if (evidence.kind in FILES) return "resource";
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

// Files a person added that still count, the newest first.
export const filesOf = (list, now = Date.now()) => list.filter((e) => e.kind in FILES && (!e.expiresAt || Date.parse(e.expiresAt) > now));
export const fileWord = (kind) => FILES[kind];

// The lists a run asked for that are not among its records, or came back in part.
export function missingLists(records) {
  const got = records.map(kindOf);
  const missing = Object.keys(LISTS).filter((kind) => !got.includes(kind)).map((kind) => `${LISTS[kind]} did not come back`);
  const advisor = got.filter((kind) => kind === "recommendation").length;
  if (advisor && advisor < ADVISOR_LISTS) missing.push("Some kinds of recommendation did not come back");
  for (const record of records) if (record.payload?.truncated) missing.push(`${LISTS[kindOf(record)]} is not complete`);
  return [...new Set(missing)];
}

const part = (id, name) => new RegExp(`/${name}/([^/]+)`, "i").exec(id || "")?.[1] || "";

function reading(kind, row) {
  const id = row.resourceId || row.id || "";
  const place = { id, group: row.resourceGroup || part(id, "resourceGroups"), subscription: row.subscriptionId || part(id, "subscriptions"), type: row.type || row.impactedField || "" };
  if (kind === "recommendation" || kind === "retirement") {
    const where = row.impactedValue || lastPart(row.resourceId);
    const more = { ...place, where, detail: row.description, todo: row.solution, benefit: row.benefits, link: row.learnMoreLink, impact: row.impact || "", category: row.category || "" };
    if (kind === "retirement") {
      return { ...more, text: row.problem || "A service is being retired", note: row.retirementDate ? `Retires on ${row.retirementDate.slice(0, 10)}` : "No date given" };
    }
    const open = row.status === "New";
    return { ...more, text: row.problem || "A recommendation", note: [CATEGORIES[row.category], `${row.impact || "Unknown"} impact`, open ? "open" : String(row.status || "status not given").toLowerCase()].filter(Boolean).join(", "), bad: open && row.impact === "High" };
  }
  const name = row.displayName || row.name || lastPart(row.id) || "(no name)";
  if (kind === "policy") {
    const off = String(row.enforcementMode || "").toLowerCase() === "donotenforce";
    return { ...place, text: name, note: off ? "Assigned, reports only" : "Assigned", where: lastPart(row.scope), definition: row.policyDefinitionId, scope: row.scope };
  }
  if (kind === "resource") {
    return { ...place, text: name, note: [row.type, row.location].filter(Boolean).join(", "), where: place.group || name, region: row.location || "", tags: row.tags, sku: row.sku?.name, settings: "properties" in row };
  }
  if (kind === "group") return { ...place, group: name, text: name, note: row.location || "", where: name };
  return { ...place, text: name, note: row.state || "", where: row.subscriptionId || lastPart(row.id) };
}

// `records`: files first, then what was read from Azure. A resource in both is shown once, with what the file says of it.
export function readings(records) {
  const order = Object.keys(KINDS);
  const seen = new Set();
  const all = [];
  for (const record of records) {
    const kind = kindOf(record);
    if (!kind) continue;
    for (const row of record.payload?.rows || record.payload?.resources || []) {
      const item = { kind, label: ONE[kind], ...reading(kind, row) };
      const key = JSON.stringify([kind, row.id || row.subscriptionId || item]);
      if (seen.has(key)) continue; // every run lists the subscriptions, so two runs list them twice
      seen.add(key);
      all.push(item);
    }
  }
  const retiring = new Set(all.filter((r) => r.kind === "retirement").map((r) => `${r.id} ${r.text}`));
  return all.filter((r) => r.kind !== "recommendation" || !retiring.has(`${r.id} ${r.text}`)) // Advisor gives it in both lists
    .sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind));
}

const tally = (values) => {
  const counts = new Map();
  for (const v of values) if (v) counts.set(v, (counts.get(v) || 0) + 1);
  return [...counts].sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0]))).map(([v]) => v);
};

// What was read, as suggestions for a rule: the most common first.
export function suggestions(items) {
  const resources = items.filter((i) => i.kind === "resource");
  return {
    regions: tally(resources.map((r) => r.region)), types: tally(resources.map((r) => r.type)),
    tags: tally(resources.flatMap((r) => Object.keys(r.tags || {}))), skus: tally(resources.map((r) => r.sku)),
    groups: tally(items.filter((i) => i.kind === "group").map((r) => r.text)),
  };
}

// The rows of a list as a file for a spreadsheet. A cell that starts like a formula is kept from running as one. Where the
// computer's list separator is a semicolon, a cell also starts after every semicolon and line break inside a name, and the
// quotes in front of it are dropped; an import can also split on tabs. The engine's report.py does the same.
export function csv(rows) {
  const cell = (v) => {
    const text = String(v ?? "").replace(/((?:^|[;\t\r\n])"*)(?=[=+\-@\t])/g, "$1'");
    return `"${(text.startsWith("\r") ? `'${text}` : text).replaceAll('"', '""')}"`;
  };
  const columns = { Kind: "label", What: "text", Note: "note", Where: "where", "Resource group": "group", Subscription: "subscription", Type: "type", "What to do": "todo", Id: "id" };
  return [Object.keys(columns), ...rows.map((r) => Object.values(columns).map((c) => r[c]))].map((line) => line.map(cell).join(",")).join("\r\n");
}

export const linkOf = (text) => {
  // Only Microsoft's own pages: the address comes with the data, and a link is where text can do harm.
  try {
    const url = new URL(text);
    return url.protocol === "https:" && /(^|\.)(microsoft\.com|azure\.com)$/.test(url.hostname) ? url.href : null;
  } catch {
    return null;
  }
};

export function matching(all, kind, words, only = {}) {
  const wanted = words.trim().toLowerCase();
  const picked = Object.entries(only).filter(([, value]) => value);
  return all.filter((r) => (kind === "all" || r.kind === kind)
    && picked.every(([key, value]) => String(r[key] || "").toLowerCase() === value.toLowerCase())
    && (!wanted || `${r.label} ${r.text} ${r.note} ${r.where}`.toLowerCase().includes(wanted)));
}

// Policies a rule can name: those assigned to a subscription itself, which is where the engine looks.
export function policyChoices(records) {
  const choices = new Map();
  for (const record of records) {
    if (kindOf(record) !== "policy") continue;
    for (const row of record.payload?.rows || []) {
      const key = `${row.policyDefinitionId} ${row.scope}`;
      if (!row.policyDefinitionId || !/^\/subscriptions\/[^/]+$/i.test(row.scope || "")) continue;
      choices.set(key, { key, name: row.displayName || row.name, definition: row.policyDefinitionId, scope: row.scope });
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

function why(claim, verdict, findings, counts) {
  const hit = findings.filter((f) => f.verdict === verdict);
  const where = names(hit.map((f) => lastPart(f.resourceId)));
  if (verdict === "unknown") {
    if (!RULES[claim.detectorId]?.needsFile) return "Some or all of what it needs was not read. Read Azure to check it.";
    if (!hit.some((f) => f.resourceId)) return "Azure's list does not say. Add an inventory file under “What it found” to check it.";
    return `${counts.unknown} could not be checked${where ? `: ${where}` : ""}. An inventory file that includes ${counts.unknown === 1 ? "it" : "them"} is needed.`;
  }
  if (claim.detectorId === "advisor-findings") {
    if (verdict === "contradicted") return `Azure Advisor has ${counts.contradicted} open${where ? `, on ${where}` : ""}.`;
    const risk = hit.filter((f) => f.observed.acceptedRisk).length;
    return risk ? `None is open. ${risk} dismissed or postponed in Azure Advisor.` : "Azure Advisor has none open.";
  }
  if (claim.detectorId === "retirement-exposure") {
    if (verdict === "supported") return "Azure lists none.";
    const dates = hit.map((f) => f.observed.retirementDate).filter(Boolean).sort();
    return `${counts.contradicted} found${where ? `, on ${where}` : ""}${dates.length ? `. The first retires on ${dates[0].slice(0, 10)}` : ""}.`;
  }
  if (claim.detectorId === "policy-assignment-present") {
    return verdict === "supported" ? "It is assigned." : "It is not assigned to the subscription.";
  }
  if (verdict === "contradicted") return `${counts.contradicted} of ${counts.contradicted + counts.supported + counts.unknown} do not match${where ? `: ${where}` : ""}.`;
  return verdict === "supported" ? `${counts.supported} checked, all match.` : "Nothing that was read is what this rule is about.";
}

const NONE = { contradicted: 0, unknown: 0, supported: 0, notApplicable: 0 };
const WORST_FIRST = [["contradicted", "contradicted"], ["unknown", "unknown"], ["supported", "supported"], ["not-applicable", "notApplicable"]];

// The resources behind an answer that is not "it holds", worst first.
function hitsOf(findings) {
  return ["contradicted", "unknown"].flatMap((verdict) => findings.filter((f) => f.verdict === verdict && f.resourceId).map((f) => {
    const seen = f.observed.problem ?? f.observed.reading;
    const said = verdict === "unknown" ? f.unknownReason : seen === null || seen === undefined ? "Not there" : typeof seen === "object" ? JSON.stringify(seen) : String(seen);
    return { ...VERDICTS[verdict], id: f.resourceId, name: lastPart(f.resourceId), said };
  }));
}

// One line for each rule of a decision, from its last evaluation (drift_list's answer). The worst answer speaks for the
// rule, by the counts: the findings themselves can be more than one answer carries.
export function rulesOf(decision, drift, now = Date.now()) {
  return decision.claims.map((claim) => {
    const mine = drift.findings.filter((f) => f.claimId === claim.claimId);
    const counts = { ...NONE, ...drift.byClaim?.[claim.claimId] };
    const old = now >= Date.parse(drift.countsUntil?.[claim.claimId]); // the app says when the first of its readings runs out
    const verdict = old ? "unknown" : WORST_FIRST.find(([, key]) => counts[key])?.[0] || "unknown";
    const reason = old ? "The last reading is too old to rely on. Read Azure to check it again." : why(claim, verdict, mine, counts) + (verdict === "contradicted" && counts.unknown ? " Part of it could not be checked." : "");
    return { claimId: claim.claimId, text: claim.statement, severity: claim.severity, verdict, old, counts, hits: hitsOf(mine), ...VERDICTS[verdict], why: reason };
  });
}

// What a reading could not get, in words. `failed`: {subscription, tools or words} for each subscription that had any.
export function readingProblem(failed, all) {
  if (!failed.length) return "";
  const parts = failed.map(({ subscription, lists, words }) => {
    const what = words || `Azure did not answer: ${names(lists, 5)}.`;
    return all > 1 ? `Subscription ${subscription}: ${what}` : what;
  });
  return `${parts.join(" ")} Anything that depends on it still shows an older reading, or is not known.`;
}

const ASKED = { subscription_list: "the subscription list", group_list: "the resource group list", advisor_recommendation_list: "a list from Azure Advisor", policy_assignment_list: "the policy list", group_resource_list: "what is in some or all resource groups" };
export const unanswered = (run) => run.sources.filter((s) => s.status !== "ok").map((s) => ASKED[s.tool] || s.tool);

const count = (n, one, many) => `${["No", "One", "Two", "Three", "Four", "Five"][n] || n} ${n === 1 ? one : many}`;

export function headline(rules) {
  if (!rules.length) return "No rules to check yet";
  const broken = rules.filter((r) => r.verdict === "contradicted").length;
  const unknown = rules.filter((r) => r.verdict === "unknown").length;
  if (unknown === rules.length) return "Your rules have not been checked yet";
  if (broken && unknown) return `${count(broken, "rule is", "rules are")} broken, and ${count(unknown, "rule", "rules").toLowerCase()} could not be checked`;
  if (broken) return `${count(broken, "rule is", "rules are")} broken`;
  if (unknown) return `${count(unknown, "rule", "rules")} could not be checked`;
  if (!rules.some((r) => r.verdict === "supported")) return "Nothing was found that your rules are about";
  return "Everything checked matches your rules";
}

// A tool's refusal is "code: words". The words are for a person; the code is not.
export const refusalText = (text) => {
  const words = String(text || "").replace(/^Error executing tool \w+: /, "").replace(/^[a-z_]+: /, "").trim();
  return words ? `${words[0].toUpperCase()}${words.slice(1)}${/[.!?]$/.test(words) ? "" : "."}` : "The app refused, without saying why.";
};

export const reviewTitle = (title) => String(title).replace(/^Claim contradicted: /, "No longer true: ");

// The points of a line from past checks (drift_history), in a box of the given size. A check with no score leaves a gap.
export function trend(evaluations, width, height) {
  const scored = evaluations.map((e, i) => ({ x: evaluations.length > 1 ? (i / (evaluations.length - 1)) * width : width / 2, score: e.summary.score, at: e.evaluatedAt }));
  let pen = "M";
  const path = scored.map((p) => {
    if (p.score === null) { pen = "M"; return ""; }
    const step = `${pen}${p.x.toFixed(1)} ${(height - (p.score / 100) * height).toFixed(1)}`;
    pen = "L";
    return step;
  }).join("");
  return { path, points: scored.filter((p) => p.score !== null).map((p) => ({ ...p, y: height - (p.score / 100) * height })) };
}

// A file as text: Windows PowerShell writes UTF-16, everything else UTF-8.
export function textOf(bytes) {
  const wide = bytes[0] === 0xff && bytes[1] === 0xfe ? "utf-16le" : bytes[0] === 0xfe && bytes[1] === 0xff ? "utf-16be" : "utf-8";
  return new TextDecoder(wide).decode(bytes);
}

// What kind of file it is, from what is in it. Null when it is none this app reads.
export function fileKind(data) {
  if (Array.isArray(data) || Array.isArray(data?.data)) return "arg-export";
  if (data?.planned_values || data?.resource_changes) return "tf-plan";
  if (Array.isArray(data?.resources) && data?.version) return "tf-state";
  return null;
}

const SERIOUS = { High: 0, Medium: 1, Low: 2 };
export function sorted(rows, by) {
  if (by === "name") return [...rows].sort((a, b) => a.text.localeCompare(b.text));
  if (by === "where") return [...rows].sort((a, b) => String(a.where).localeCompare(String(b.where)));
  const order = Object.keys(KINDS);
  const date = (r) => (r.kind === "retirement" ? r.note : "");
  return [...rows].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind) || (SERIOUS[a.impact] ?? 3) - (SERIOUS[b.impact] ?? 3) || date(a).localeCompare(date(b)));
}

// The choices a filter offers: every value the rows have, in order.
export const valuesOf = (rows, key) => [...new Map(rows.filter((r) => r[key]).map((r) => [String(r[key]).toLowerCase(), r[key]])).values()].sort((a, b) => String(a).localeCompare(String(b)));

// The rules a person can pick, in plain words, and how each becomes a claim the engine can check and back again.
// No page and no network here, so tests/unit/test_web_logic.py can run it against the engine itself.

export const SEVERITIES = { critical: "Critical", high: "High", medium: "Medium", low: "Low" };
export const AGES = { 24: "One day", 72: "Three days", 168: "One week" };
export const CATEGORIES = {
  HighAvailability: "Reliability", Security: "Security", Cost: "Cost", Performance: "Performance", OperationalExcellence: "Operations",
};
const IMPACTS = { High: "High", Medium: "Medium", Low: "Low" };
const WINDOWS = { 30: "30 days", 90: "90 days", 180: "180 days", 365: "One year", 730: "Two years" };
const TLS = { 1.2: "1.2", 1.3: "1.3" };

const yes = (property) => ({ property, operator: "eq", value: true });
const oneOf = (property, value) => ({ property, operator: "in", value });
const either = (list) => (list.length > 1 ? `${list.slice(0, -1).join(", ")} or ${list.at(-1)}` : list[0]);
const inOrder = (_, v) => (v && typeof v === "object" && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => (a < b ? -1 : 1))) : v);
const same = (a, b) => JSON.stringify(a, inOrder) === JSON.stringify(b, inOrder); // whatever order the fields came in

// `needsFile`: Azure's own list of resources does not carry the answer, so it takes an uploaded inventory.
// `narrow`: can the rule be limited to some types, tags or names? Advisor's rows carry no tags, so only to types there.
// A field's `from` names the suggestions the page offers for it, out of what was read.
export const RULES = {
  "advisor-findings": {
    group: "Azure Advisor", label: "No open recommendation of a kind", narrow: ["types"],
    fields: [
      { name: "category", label: "About", options: CATEGORIES, start: "HighAvailability" },
      { name: "impact", label: "Impact", options: IMPACTS, start: "High" },
    ],
    say: (v) => `No ${v.impact.toLowerCase()}-impact ${CATEGORIES[v.category].toLowerCase()} recommendation is open`,
    claim: (v) => ({ parameters: { category: v.category, impact: v.impact }, expectation: { property: "openFindings", operator: "eq", value: 0 } }),
    read: ({ parameters: p }) => ({ category: p.category ?? "HighAvailability", impact: p.impact ?? "High" }),
  },
  "retirement-exposure": {
    group: "Azure Advisor", label: "Nothing depends on a service that is retiring", narrow: ["types"],
    fields: [{ name: "within", label: "Retiring within", options: WINDOWS, start: "180" }],
    say: (v) => `Nothing depends on a service retiring within ${WINDOWS[v.within].toLowerCase()}`,
    claim: (v) => ({ parameters: { withinDays: Number(v.within) }, expectation: { property: "exposedResources", operator: "eq", value: 0 } }),
    read: ({ parameters: p }) => ({ within: String(p.withinDays ?? 180) }),
  },
  "policy-assignment-present": {
    group: "Azure Policy", label: "A policy stays assigned", narrow: [],
    fields: [{ name: "policy", label: "Which policy", from: "policies" }],
    say: (v) => `The policy “${v.policy.name}” is assigned to the subscription`,
    claim: (v) => ({ parameters: { policyDefinitionId: v.policy.definition, scope: v.policy.scope }, expectation: yes("assigned") }),
    read: ({ parameters: p, statement }) => ({
      policy: { key: `${p.policyDefinitionId} ${p.scope}`, definition: p.policyDefinitionId, scope: p.scope, name: /“(.*)”/.exec(statement)?.[1] || p.policyDefinitionId },
    }),
  },
  "region-allowed": {
    group: "What exists", label: "Only in these regions", narrow: ["types", "tags", "names"],
    fields: [{ name: "regions", label: "Regions", list: true, from: "regions", hint: "centralus" }],
    say: (v) => `Everything is in ${either(v.regions)}`,
    claim: (v) => ({ parameters: {}, expectation: oneOf("location", v.regions) }),
    read: ({ expectation: e }) => ({ regions: [].concat(e.value) }),
  },
  "type-allowed": {
    group: "What exists", label: "Only these kinds of resource, or never one", narrow: ["tags", "names"],
    fields: [
      { name: "mode", label: "Rule", options: { never: "This one must not exist", only: "Only these may exist" }, start: "never" },
      { name: "types", label: "Resource types", list: true, from: "types", hint: "microsoft.network/publicipaddresses" },
    ],
    check: (v) => (v.mode === "never" && v.types.length > 1 ? "Name one type for “must not exist”. Add the rule again for another type." : ""),
    say: (v) => (v.mode === "never" ? `There is no ${v.types[0]}` : `Every resource is ${either(v.types)}`),
    claim: (v) => ({ parameters: {}, expectation: v.mode === "never" ? { property: "type", operator: "neq", value: v.types[0] } : oneOf("type", v.types) }),
    read: ({ expectation: e }) => ({ mode: e.operator === "neq" ? "never" : "only", types: [].concat(e.value) }),
  },
  "name-pattern": {
    group: "What exists", label: "Names follow a pattern", narrow: ["types", "tags"],
    fields: [{ name: "patterns", label: "Patterns. * stands for anything", list: true, hint: "app-*, func-*" }],
    say: (v) => `Every name matches ${either(v.patterns)}`,
    claim: (v) => ({ parameters: { patterns: v.patterns }, expectation: yes("nameMatches") }),
    read: ({ parameters: p }) => ({ patterns: p.patterns }),
  },
  "tag-required": {
    group: "Owners and tags", label: "A tag is always there", needsFile: true, narrow: ["types", "tags", "names"],
    fields: [
      { name: "tag", label: "Tag name", from: "tags", hint: "owner" },
      { name: "values", label: "Allowed values (leave empty for any)", list: true, optional: true, hint: "prod, dev" },
    ],
    say: (v) => (v.values.length ? `The tag “${v.tag}” is ${either(v.values)}` : `Everything has the tag “${v.tag}”`),
    claim: (v) => ({ parameters: { tag: v.tag }, expectation: v.values.length ? oneOf("tag", v.values) : { property: "tag", operator: "exists", value: null } }),
    read: ({ parameters: p, expectation: e }) => ({ tag: p.tag, values: e.operator === "in" ? e.value : [] }),
  },
  "sku-allowed": {
    group: "Owners and tags", label: "Only these sizes (SKUs)", needsFile: true, narrow: ["types", "tags", "names"],
    fields: [
      { name: "skus", label: "Sizes", list: true, from: "skus", hint: "Standard_ZRS, Standard_GZRS" },
      { name: "field", label: "Compare", options: { name: "The size's name", tier: "The tier" }, start: "name" },
    ],
    say: (v) => `Every ${v.field === "tier" ? "tier" : "size"} is ${either(v.skus)}`,
    claim: (v) => ({ parameters: v.field === "tier" ? { field: "tier" } : {}, expectation: oneOf(v.field === "tier" ? "skuTier" : "skuName", v.skus) }),
    read: ({ parameters: p, expectation: e }) => ({ skus: [].concat(e.value), field: p.field ?? "name" }),
  },
  "public-access-disabled": plain("Security", "Closed to the public internet", "Public network access is switched off", "publicNetworkAccessDisabled"),
  "private-endpoint-present": plain("Security", "Reached over a private endpoint", "Each has an approved private endpoint", "privateEndpointPresent"),
  "https-only": plain("Security", "Encrypted connections only", "Connections that are not encrypted are refused", "httpsOnly"),
  "tls-minimum": {
    group: "Security", label: "A recent TLS version", needsFile: true, narrow: ["types", "tags", "names"],
    fields: [{ name: "version", label: "At least TLS", options: TLS, start: "1.2" }],
    say: (v) => `TLS ${v.version} or newer is required`,
    claim: (v) => ({ parameters: {}, expectation: { property: "tlsVersion", operator: "gte", value: Number(v.version) } }),
    read: ({ expectation: e }) => ({ version: String(e.value) }),
  },
  "managed-identity": plain("Security", "A managed identity instead of passwords", "Each runs under a managed identity", "managedIdentityAssigned"),
  "customer-managed-key": plain("Security", "Encrypted with a key of your own", "Data is encrypted with a key of your own", "customerManagedKey"),
  "zone-redundancy": plain("Reliability", "Spread over availability zones", "Each is zone redundant", "zoneRedundant"),
};

function plain(group, label, sentence, property) {
  return {
    group, label, needsFile: true, narrow: ["types", "tags", "names"], fields: [],
    say: () => sentence, claim: () => ({ parameters: {}, expectation: yes(property) }), read: () => ({}),
  };
}

export const words = (text) => [...new Set(String(text ?? "").split(/[,\n]/).map((w) => w.trim()).filter(Boolean))];

// An uploaded file is kept for a week, so a rule that needs one does not turn "not known" the day after.
export function newRule(kind, values = {}, more = {}) {
  const start = Object.fromEntries(RULES[kind].fields.map((f) => [f.name, f.start ?? (f.list ? [] : "")]));
  return { kind, values: { ...start, ...values }, severity: "high", hours: RULES[kind].needsFile ? 168 : 24, types: [], tags: {}, names: [], ...more };
}

export function sentence(rule) {
  if (rule.raw) return rule.raw.statement;
  const only = [
    rule.types.length ? rule.types.join(", ") : "",
    rule.names.length ? `named ${either(rule.names)}` : "",
    Object.entries(rule.tags).map(([k, v]) => `tagged ${k}=${v}`).join(" and "),
  ].filter(Boolean).join(", ");
  return RULES[rule.kind].say(rule.values) + (only ? ` (only ${only})` : "");
}

// What is still missing before this rule can be saved, or "".
export function gap(rule) {
  if (rule.raw) return "";
  const { fields, label, check } = RULES[rule.kind];
  const empty = fields.find((f) => !f.optional && (f.list ? !rule.values[f.name].length : !rule.values[f.name]));
  return empty ? `“${label}” still needs: ${empty.label.split(".")[0].toLowerCase()}.` : check?.(rule.values) || "";
}

// What is odd about a rule that could be saved all the same, or "". `reads`: for each kind, the types it can answer for
// (none given: any). `types`: those that were read.
export function doubt(rule, { reads = {}, types = [] } = {}) {
  if (rule.raw || !rule.types.length) return "";
  const lower = (list) => list.map((t) => t.toLowerCase());
  const [wanted, able, there] = [lower(rule.types), lower(reads[rule.kind] || []), lower(types)];
  const unable = able.length && !able.includes("*") ? wanted.filter((t) => !able.includes(t)) : [];
  if (unable.length) return `This rule cannot check ${either(unable)}. It can check ${able.join(", ")}.`;
  const absent = there.length ? wanted.filter((t) => !there.includes(t)) : [];
  return absent.length ? `Nothing of the type ${either(absent)} has been read. Check the spelling, or keep it for later.` : "";
}

export function toClaim(rule) {
  if (rule.raw) return rule.raw;
  return {
    statement: sentence(rule), detectorId: rule.kind, ...RULES[rule.kind].claim(rule.values), severity: rule.severity, maxAgeHours: Number(rule.hours),
    selector: { resourceTypes: rule.types.map((t) => t.toLowerCase()), tagSelectors: rule.tags, nameGlobs: rule.names, subscriptionIds: [] },
  };
}

// A claim as the form's rule. One the form cannot say in full (made by another tool) is carried along unchanged.
export function fromClaim(claim, hours = 24) {
  const raw = {
    statement: claim.statement, detectorId: claim.detectorId, parameters: claim.parameters, expectation: claim.expectation,
    selector: claim.selector, severity: claim.severity, required: claim.required ?? true, maxAgeHours: hours,
  };
  const kind = RULES[claim.detectorId];
  if (!kind) return { raw };
  try {
    const { resourceTypes: types, tagSelectors: tags, nameGlobs: names } = claim.selector;
    const rule = newRule(claim.detectorId, kind.read(claim), { severity: claim.severity, hours, types, tags, names });
    const back = toClaim(rule);
    const known = kind.fields.every((f) => !f.options || rule.values[f.name] in f.options) && hours in AGES;
    const selector = { resourceTypes: types, tagSelectors: tags, nameGlobs: names, subscriptionIds: claim.selector.subscriptionIds };
    if (known && raw.required && back.statement === claim.statement && same(back.parameters, claim.parameters) && same(back.expectation, claim.expectation) && same(back.selector, selector)) return rule;
  } catch { /* not a shape the form makes */ }
  return { raw };
}

const DATA = ["microsoft.storage/storageaccounts", "microsoft.keyvault/vaults", "microsoft.documentdb/databaseaccounts", "microsoft.sql/servers"];
const COMPUTE = ["microsoft.web/sites", "microsoft.containerservice/managedclusters", "microsoft.compute/virtualmachines"];

// Starting points. `seen` holds what was read, so that a suggestion fits this Azure and not somebody else's.
export const TEMPLATES = {
  reliability: { label: "Reliability", about: "What Azure Advisor says could take you down, and what is about to retire.", make: () => [
    newRule("advisor-findings"), newRule("advisor-findings", { impact: "Medium" }, { severity: "medium" }), newRule("retirement-exposure")] },
  security: { label: "Security", about: "Open security recommendations, and data stores closed to the internet and encrypted.", make: () => [
    newRule("advisor-findings", { category: "Security" }, { severity: "critical" }), newRule("advisor-findings", { category: "Security", impact: "Medium" }, { severity: "medium" }),
    newRule("public-access-disabled", {}, { types: DATA }), newRule("https-only"), newRule("tls-minimum", {}, { severity: "medium" }),
    newRule("managed-identity", {}, { types: COMPUTE, severity: "medium" })] },
  cost: { label: "Cost", about: "Savings that Azure Advisor has found and nobody has taken.", make: () => [
    newRule("advisor-findings", { category: "Cost" }), newRule("advisor-findings", { category: "Cost", impact: "Medium" }, { severity: "low" })] },
  order: { label: "Order", about: "One set of regions, an owner on everything, names that follow your pattern.", make: (seen) => [
    newRule("region-allowed", { regions: [...seen.regions.filter((r) => r !== "global").slice(0, 2), ...seen.regions.filter((r) => r === "global")] }, { severity: "medium" }), newRule("tag-required", { tag: "owner" }, { severity: "low" }),
    newRule("name-pattern", { patterns: [] }, { severity: "low" })] },
  retiring: { label: "Retirements", about: "An early warning at one year, a loud one at 90 days.", make: () => [
    newRule("retirement-exposure", { within: "90" }, { severity: "critical" }), newRule("retirement-exposure", { within: "365" }, { severity: "medium" })] },
  production: { label: "Production platform", about: "For what is tagged env=prod: private, zone redundant, under a managed identity, with an owner.", make: () => {
    const prod = { tags: { env: "prod" } };
    return [newRule("public-access-disabled", {}, { ...prod, types: DATA }), newRule("private-endpoint-present", {}, { ...prod, types: DATA }),
      newRule("managed-identity", {}, { ...prod, types: COMPUTE, severity: "medium" }), newRule("zone-redundancy", {}, { ...prod, severity: "medium" }),
      newRule("tag-required", { tag: "owner" }, { ...prod, severity: "low" })];
  } },
};

const KEPT = ["context", "decisionDrivers", "consequences", "constraints", "assumptions", "risks", "openQuestions", "alternatives"];

export const emptyDraft = (subscriptions) => ({ title: "", context: "", subscriptions, groups: [], rules: [], rest: {}, replaces: null });

export function draftOf(decision, { copy = false } = {}) {
  const hours = new Map((decision.evidenceRequirements || []).map((r) => [r.claimId, r.maxAgeHours]));
  return {
    title: copy ? `${decision.title} (copy)` : decision.title,
    context: decision.context, subscriptions: decision.scope.subscriptionIds, groups: decision.scope.resourceGroupNames,
    rules: decision.claims.map((c) => fromClaim(c, hours.get(c.claimId) ?? c.maxAgeHours)),
    rest: { ...Object.fromEntries(KEPT.map((k) => [k, decision[k]])), tagSelectors: decision.scope.tagSelectors, tenantId: decision.scope.tenantId ?? null },
    // A draft may itself be waiting to replace a decision in use: what is written from it takes that over.
    replaces: copy ? null : { decisionId: decision.decisionId, status: decision.status, takesOver: decision.status === "accepted" ? [decision.decisionId] : decision.supersedes ?? [] },
  };
}

// What adr_create takes. The same shape is what "Save to a file" writes and "Open a file" reads.
export function toDecision(draft) {
  const { tagSelectors = {}, tenantId = null, ...rest } = draft.rest;
  const claims = draft.rules.map(toClaim);
  return {
    ...rest, title: draft.title.trim(), context: draft.context.trim(), decision: claims.map((c) => `${c.statement}.`).join(" "),
    scope: { subscriptionIds: draft.subscriptions, resourceGroupNames: draft.groups, tagSelectors, tenantId }, sourceType: "human", claims,
    supersedes: draft.replaces?.takesOver ?? [],
  };
}

export function fromFile(data) {
  if (typeof data?.title !== "string" || !Array.isArray(data.claims) || !["string", "undefined"].includes(typeof data.context)) return null;
  const scope = { subscriptionIds: [], resourceGroupNames: [], tagSelectors: {}, ...data.scope };
  if (![scope.subscriptionIds, scope.resourceGroupNames].every((l) => Array.isArray(l) && l.every((v) => typeof v === "string"))) return null;
  const blank = { resourceTypes: [], tagSelectors: {}, nameGlobs: [], subscriptionIds: [] };
  const claims = data.claims.map((c) => ({ parameters: {}, severity: "high", maxAgeHours: 24, ...c, expectation: { value: null, ...c.expectation }, selector: { ...blank, ...c.selector } }));
  const lists = Object.fromEntries(KEPT.map((k) => [k, data[k] ?? (k === "context" ? "" : [])]));
  return { ...draftOf({ ...lists, title: data.title, claims, scope }), replaces: null };
}

// What a person can keep true from now on, given one thing that was read.
export function rulesFrom(item, policies = []) {
  if (item.kind === "recommendation" && item.category in CATEGORIES && item.impact in IMPACTS) {
    return [newRule("advisor-findings", { category: item.category, impact: item.impact })];
  }
  if (item.kind === "retirement") return [newRule("retirement-exposure")];
  if (item.kind === "policy") {
    const policy = policies.find((p) => p.key === `${item.definition} ${item.scope}`);
    return policy ? [newRule("policy-assignment-present", { policy })] : [];
  }
  if (item.kind === "resource") {
    return [item.region && item.region !== "global" && newRule("region-allowed", { regions: [item.region, "global"] }), item.type && newRule("type-allowed", { mode: "never", types: [item.type] })].filter(Boolean);
  }
  return [];
}

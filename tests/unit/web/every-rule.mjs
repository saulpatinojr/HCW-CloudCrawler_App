// Prints a decision for each kind of rule the form has, and one for each starting point, as the page would send them.
import { RULES, TEMPLATES, emptyDraft, gap, newRule, toDecision } from "../../../src/cloud_crawler_appliance/web/files/rules.js";

const SUBSCRIPTION = "00000000-0000-0000-0000-000000000001";
const definition = "/providers/microsoft.authorization/policydefinitions/00000000-0000-0000-0000-000000000009";
const policy = { key: `${definition} /subscriptions/${SUBSCRIPTION}`, name: "HCW sample “baseline”", definition, scope: `/subscriptions/${SUBSCRIPTION}` };
const FILLED = {
  "policy-assignment-present": { policy }, "region-allowed": { regions: ["centralus", "eastus2"] }, "type-allowed": { types: ["Microsoft.Network/publicIPAddresses"] },
  "name-pattern": { patterns: ["hcw-*", "hcwsample*"] }, "tag-required": { tag: "owner", values: ["team-a", "team-b"] }, "sku-allowed": { skus: ["Standard_ZRS"], field: "tier" },
};
const seen = { regions: ["centralus"], types: [], tags: [], skus: [], groups: [], policies: [], subscriptions: [SUBSCRIPTION] };
const decision = (title, rules) => {
  for (const rule of rules) if (gap(rule)) throw new Error(`${title}: ${gap(rule)}`);
  return toDecision({ ...emptyDraft([SUBSCRIPTION]), title, context: "Because", groups: ["rg-hcw-sample-prod"], rules });
};
const all = {};
for (const kind of Object.keys(RULES)) {
  const { narrow } = RULES[kind];
  const only = { types: narrow.includes("types") ? ["microsoft.storage/storageaccounts"] : [], tags: narrow.includes("tags") ? { env: "prod" } : {}, names: narrow.includes("names") ? ["hcw*"] : [] };
  all[kind] = decision(kind, [newRule(kind, FILLED[kind]), newRule(kind, FILLED[kind], { ...only, severity: "low", hours: 168 })]);
}
all["type-allowed only"] = decision("only", [newRule("type-allowed", { mode: "only", types: ["microsoft.web/sites"] })]);
all["any tag"] = decision("any tag", [newRule("tag-required", { tag: "owner" })]);
for (const [name, template] of Object.entries(TEMPLATES)) {
  const rules = template.make(seen).map((r) => (r.kind === "name-pattern" ? newRule(r.kind, { patterns: ["hcw*"] }) : r));
  all[`template ${name}`] = decision(template.label, rules);
}
process.stdout.write(JSON.stringify(all));

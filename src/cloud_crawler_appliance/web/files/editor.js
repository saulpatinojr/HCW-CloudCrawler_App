// The form a decision is written in. It holds one draft (rules.js) and changes it as the person types.

import { AGES, RULES, SEVERITIES, TEMPLATES, doubt, emptyDraft, fromFile, gap, newRule, sentence, words } from "/web/rules.js";
import { textOf } from "/web/logic.js";
import { $, button, choose, make, more } from "/web/ui.js";

let draft = null;
let seen = null; // { subscriptions, policies, regions, types, tags, skus, groups }: what the form can suggest

export const current = () => draft;
export const missing = () => (!draft.title.trim() ? "Give the decision a name." : !draft.rules.length ? "Add at least one rule." : draft.rules.map(gap).find(Boolean) || "");

export function close() {
  draft = null;
  $("editor").hidden = true;
  $("templates").hidden = true;
  $("decision-list").hidden = false;
  $("add").hidden = false;
}

export function edit(next, suggestions) {
  draft = next;
  seen = suggestions;
  $("templates").hidden = true;
  $("editor").hidden = false;
  $("decision-list").hidden = true;
  $("add").hidden = true;
  drawEditor();
  $("title").focus();
  scrollTo(0, 0);
}

export function pick(suggestions, say) {
  close();
  const start = (label, make_) => edit({ ...emptyDraft(suggestions.subscriptions), title: label, rules: make_(suggestions) }, suggestions);
  $("templates").hidden = false;
  $("add").hidden = true;
  $("templates").replaceChildren(
    make("div", { class: "row apart" }, make("h2", {}, "Start from"), button("Cancel", close)),
    make("div", { class: "grid" },
      Object.values(TEMPLATES).map((t) => make("button", { type: "button", class: "choice", onclick: () => start(t.label, t.make) },
        make("span", { class: "strong" }, t.label), make("span", { class: "soft small" }, t.about))),
      make("button", { type: "button", class: "choice", onclick: () => start("", () => []) },
        make("span", { class: "strong" }, "Nothing"), make("span", { class: "soft small" }, "Pick every rule yourself."))),
    make("label", {}, "Or open a decision saved as a file", make("input", { type: "file", accept: ".json,application/json", onchange: async (event) => {
      const file = event.target.files[0];
      if (!file) return;
      let read = null;
      try { read = fromFile(JSON.parse(textOf(new Uint8Array(await file.arrayBuffer())))); } catch { /* said below */ }
      if (!read) return say("That file is not a decision. Use one saved from this page.");
      say("");
      // A file from somewhere else names subscriptions this app does not read. The rules are what is wanted from it.
      if (!read.subscriptions.some((s) => suggestions.subscriptions.includes(s))) read.subscriptions = suggestions.subscriptions;
      edit(read, suggestions);
    } })));
  $("templates").querySelector(".choice").focus();
}

// A list typed with commas, with what was read as one-press suggestions.
function listBox(label, list, from, hint, change) {
  const offered = make("div", { class: "chips" });
  const input = make("input", { type: "text", value: list.join(", "), placeholder: hint ? `For example ${hint}` : "", autocomplete: "off", oninput: () => { change(words(input.value)); offer(); } });
  const offer = () => {
    const have = words(input.value).map((w) => w.toLowerCase());
    const left = (from || []).filter((w) => !have.includes(w.toLowerCase())).slice(0, 8);
    offered.replaceChildren(...left.map((w) => button(`+ ${w}`, () => { input.value = [...words(input.value), w].join(", "); change(words(input.value)); offer(); input.focus(); }, { "aria-label": `Add ${w}` })));
    offered.hidden = !left.length;
  };
  offer();
  return make("div", { class: "field" }, make("label", {}, label, input), offered);
}

function fieldOf(rule, field, changed) {
  const set = (value) => { rule.values[field.name] = value; changed(); };
  const value = rule.values[field.name];
  if (field.options) return choose(field.label, field.options, value, set);
  if (field.from === "policies") {
    const all = [...seen.policies, ...(value && !seen.policies.some((p) => p.key === value.key) ? [value] : [])];
    if (!all.length) return make("p", { class: "soft" }, "No policy assigned directly to a subscription has been read yet. Read Azure first.");
    return choose(field.label, { "": "Choose one", ...Object.fromEntries(all.map((p) => [p.key, p.name])) }, value ? value.key : "", (key) => set(all.find((p) => p.key === key) || ""));
  }
  if (field.list) return listBox(field.label, value, seen[field.from], field.hint, set);
  return listBox(field.label, value ? [value] : [], value ? [] : seen[field.from], field.hint, (list) => set(list[0] || ""));
}

// Azure is read for so many hours and no longer (`seen.ttl`), so a rule answered from it is not offered more.
const agesFor = (rule) => Object.fromEntries(Object.entries(AGES).filter(([h]) => Number(h) <= (seen.ttl || 24) || RULES[rule.kind].needsFile || Number(h) === rule.hours));

function ruleCard(rule, index) {
  const remove = button("Remove", () => { draft.rules.splice(index, 1); drawRules(); $("rule-kind").focus(); }, { "aria-label": `Remove rule ${index + 1}` });
  if (rule.raw) {
    return make("li", { class: "card pad stack" }, make("div", { class: "row apart" }, make("h3", {}, rule.raw.statement), remove),
      make("p", { class: "soft small" }, "This rule was written somewhere else, in a way this form cannot show. It is kept exactly as it is."));
  }
  const kind = RULES[rule.kind];
  const says = make("p", { "aria-live": "polite" });
  const changed = () => {
    const needs = gap(rule);
    const odd = needs ? "" : doubt(rule, seen);
    says.className = needs || odd ? "warn" : "soft";
    says.textContent = needs || `${sentence(rule)}.${odd ? ` ${odd}` : ""}`;
  };
  changed();
  const tags = Object.entries(rule.tags).map(([k, v]) => `${k}=${v}`);
  return make("li", { class: "card pad stack" },
    make("div", { class: "row apart" }, make("div", {}, make("h3", {}, kind.label), says), remove),
    kind.needsFile && make("p", { class: "small warn" }, "Needs an inventory file. Azure's list does not say this. Add the file under “What it found”."),
    make("div", { class: "fields" }, kind.fields.map((f) => fieldOf(rule, f, changed)),
      choose("How serious", SEVERITIES, rule.severity, (v) => { rule.severity = v; }),
      choose("A reading counts for", agesFor(rule), String(rule.hours), (v) => { rule.hours = Number(v); })),
    kind.narrow.length > 0 && more("Limit it to some resources", make("div", { class: "fields" },
      kind.narrow.includes("types") && listBox("Only these types", rule.types, seen.types, "", (v) => { rule.types = v; changed(); }),
      kind.narrow.includes("names") && listBox("Only these names. * stands for anything", rule.names, [], "app-prod-*", (v) => { rule.names = v; changed(); }),
      kind.narrow.includes("tags") && listBox("Only with these tags", tags, [], "env=prod", (v) => {
        rule.tags = Object.fromEntries(v.filter((t) => t.includes("=")).map((t) => [t.slice(0, t.indexOf("=")).trim(), t.slice(t.indexOf("=") + 1).trim()]));
        changed();
      }))));
}

function drawRules() {
  $("rules-made").replaceChildren(...draft.rules.map(ruleCard));
}

function drawEditor() {
  const groups = [...new Set(Object.values(RULES).map((r) => r.group))];
  const kinds = make("select", { id: "rule-kind" }, groups.map((g) => make("optgroup", { label: g },
    Object.entries(RULES).filter(([, r]) => r.group === g).map(([key, r]) => make("option", { value: key }, r.label + (r.needsFile ? " (needs a file)" : ""))))));
  const subscriptions = seen.subscriptions.length > 1 && make("fieldset", {}, make("legend", {}, "Subscriptions"),
    seen.subscriptions.map((s) => make("label", { class: "tick" }, make("input", { type: "checkbox", checked: draft.subscriptions.includes(s), onchange: (e) => {
      draft.subscriptions = e.target.checked ? [...draft.subscriptions, s] : draft.subscriptions.filter((x) => x !== s);
    } }), s)));
  $("editor-title").textContent = draft.replaces ? "Change a decision" : "New decision";
  $("editor-note").hidden = !draft.replaces?.takesOver.length;
  $("editor-body").replaceChildren(
    make("label", {}, "Name", make("input", { type: "text", id: "title", maxLength: 120, value: draft.title, oninput: (e) => { draft.title = e.target.value; } })),
    make("label", {}, "Why (optional)", make("textarea", { rows: 2, maxLength: 4000, value: draft.context, oninput: (e) => { draft.context = e.target.value; } })),
    ...(subscriptions ? [subscriptions] : []),
    listBox("Only these resource groups (leave empty for all)", draft.groups, seen.groups, "", (v) => { draft.groups = v; }));
  $("rule-add").replaceChildren(make("label", { class: "grow" }, "Add a rule", kinds), button("Add", () => {
    draft.rules.push(newRule(kinds.value));
    drawRules();
    $("rules-made").lastElementChild.querySelector("input, select")?.focus();
  }));
  drawRules();
}

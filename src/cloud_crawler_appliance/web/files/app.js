import { SignInNeeded, bearer, finishSignIn, forget, leaveToSignIn, personName, wasSignedIn } from "/web/auth.js";
import {
  KINDS, csv, fileKind, fileWord, filesOf, headline, kindOf, lastPart, linkOf, matching, missingLists, names, newestRuns, policyChoices,
  readingProblem, readings, refusalText, reviewTitle, rulesOf, sorted, suggestions, textOf, trend, unanswered, valuesOf,
} from "/web/logic.js";
import { CATEGORIES, SEVERITIES, draftOf, emptyDraft, rulesFrom, sentence, toDecision } from "/web/rules.js";
import * as editor from "/web/editor.js";
import { $, button, choose, draw as shape, fileName, make, more, saveFile, sure, verdict } from "/web/ui.js";

const TABS = ["overview", "found", "decisions", "reviews", "settings"];
const NOTHING = { decisions: [], reviews: [], records: [], runs: [], items: [], evidence: [], files: [] };
const ROWS = 50;

let signIn = null; // where to sign in; null when this appliance asks nobody (this computer only)
let page = { subscriptions: [], canRead: false };
let health = { limits: {} };
let reads = {}; // for each kind of rule, the resource types it can answer for
let state = NOTHING;
let readWhat = ""; // one subscription, or "" for all
let view = { kind: "all", only: {}, sort: "", shown: ROWS, opened: new Set() };
let reviewsShown = "open";

// ------------------------------------------------------------------------------------------------- asking the app

class Refused extends Error {}

async function ask(path, body) {
  const headers = { Accept: "application/json, text/event-stream" };
  if (signIn) headers.Authorization = `Bearer ${bearer()}`;
  if (body) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(path, { method: body ? "POST" : "GET", headers, body: body && JSON.stringify(body), credentials: "omit", redirect: "error" });
  } catch {
    throw new Refused("The app could not be reached. It may be restarting, or your connection dropped. Try again in a minute.");
  }
  if (response.status === 401) throw new SignInNeeded("Your sign-in ran out. Please sign in again.");
  if (response.status === 403) throw new Refused("Refused. Your internet address may have changed since this page opened, or your account may not use this app.");
  if (!response.ok) throw new Refused(`The app answered with an error (${response.status}). Try again in a minute.`);
  return response.json();
}

async function tool(name, args = {}) {
  const answer = await ask("/mcp", { jsonrpc: "2.0", id: 1, method: "tools/call", params: { name, arguments: args } });
  if (answer.error) throw new Refused(refusalText(answer.error.message));
  if (answer.result.isError) throw new Refused(refusalText(answer.result.content?.map((c) => c.text || "").join(" ")));
  return answer.result.structuredContent;
}

// With sign-in on, the app takes the person from the token. With sign-in off it wants some name, and there is none to give.
const actor = () => (signIn ? {} : { actorId: "this-computer" });

// ------------------------------------------------------------------------------------------------------- loading

const IN_USE = ["draft", "proposed", "accepted"];
const keepsRecords = () => Boolean(page.kept) && page.kept !== "memory"; // the app says where: "memory", "file" or "azure-storage"

async function load() {
  const [setup, asked, listed, open, all, read, ...added] = await Promise.all([
    ask("/api/page"),
    ask("/api/health"),
    tool("adr_list", { limit: 200 }),
    tool("review_list", { limit: 200 }),
    tool("review_list", { status: null, limit: 200 }),
    ...["azure-mcp-result", "arg-export", "tf-state", "tf-plan"].map((kind) => tool("evidence_list", { kind, limit: 200 })),
  ]);
  const evidence = [read, ...added].flatMap((e) => e.evidence);
  const files = filesOf(evidence).sort((a, b) => Date.parse(b.retrievedAt) - Date.parse(a.retrievedAt));
  const runs = newestRuns(read.evidence);
  const reviews = [...new Map([...open.proposals, ...all.proposals].map((p) => [p.proposalId, p])).values()]; // the open ones are all there, however many were answered
  const record = async (evidenceId) => (await tool("evidence_get", { evidenceId })).evidence;
  const [decisions, answers, records, fileRecords] = await Promise.all([
    Promise.all(listed.decisions.map(async ({ decisionId, status }) => {
      const checked = IN_USE.includes(status);
      const [decision, drift, past] = await Promise.all([
        tool("adr_get", { decisionId }),
        checked ? tool("drift_list", { decisionId, latestOnly: true, limit: 200 }) : { findings: [] },
        checked ? tool("drift_history", { decisionId, limit: 100 }) : { evaluations: [] },
      ]);
      return { ...decision, drift, past: past.evaluations, rules: rulesOf(decision, drift) };
    })),
    Promise.all(reviews.map((p) => (["approved", "rejected"].includes(p.status) ? tool("review_get", { proposalId: p.proposalId }) : { proposal: p, approvals: [] }))),
    Promise.all(runs.map((run) => Promise.all(run.ids.map(record)))),
    Promise.all(files.map((f) => record(f.evidenceId))),
  ]);
  [page, health] = [setup, asked];
  runs.forEach((run, i) => { run.missing = missingLists(records[i]); });
  state = { decisions, reviews: answers, records: records.flat(), runs, evidence, files: fileRecords, items: readings([...fileRecords, ...records.flat()]) };
  draw();
}

const hints = () => ({ ...suggestions(state.items), policies: policyChoices(state.records), subscriptions: page.subscriptions, reads, ttl: page.evidenceTtlHours });

// ------------------------------------------------------------------------------------------------------- drawing

const when = (iso) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
const accepted = () => state.decisions.filter((d) => d.status === "accepted");
const isOpen = (review) => review.proposal.status === "open";

function lastRead() {
  if (!state.runs.length) return page.canRead ? "Azure has not been read since the app started." : "This app is not connected to Azure, so it cannot read it.";
  const oldest = state.runs.map((r) => r.at).sort()[0];
  return `Azure was last read on ${when(oldest)}.`;
}

function ruleLine(r) {
  const said = make("div", {}, make("div", { class: "strong" }, `${r.text}.`), make("div", { class: "soft small" }, `${r.why}`), r.verdict !== "supported" && make("div", { class: "soft small" }, `How serious: ${SEVERITIES[r.severity].toLowerCase()}.`));
  const total = r.counts.contradicted + r.counts.unknown;
  if (r.old || !r.hits.length) return make("li", {}, verdict(r), said);
  return make("li", {}, verdict(r), make("div", {}, said, more(`Show ${r.hits.length === 1 ? "it" : `all ${r.hits.length}`}`,
    make("ul", { class: "plain-list hits" }, r.hits.map((h) => make("li", {}, make("span", { class: `strong ${h.tone}` }, h.name), make("span", {}, h.said), make("span", { class: "mono soft small" }, h.id)))),
    r.hits.length < total && make("p", { class: "soft small" }, `The first ${r.hits.length} of ${total}. The report has them all.`))));
}

const ruleList = (rules) => make("ul", { class: "card rules" }, rules.map(ruleLine));

const W = 600;
const H = 100;

// The score of past checks as one line. The words above it say the check the pointer is on; the table holds every one.
function history(decision) {
  const { path, points } = trend(decision.past, W, H);
  if (points.length < 2) return null;
  const words = make("span", { class: "soft small" });
  const mark = shape("path", { class: "mark" });
  const line = shape("path", { class: "cross" });
  const show = (p) => {
    words.textContent = `${Math.round(p.score)} of 100 on ${when(p.at)}`;
    mark.setAttribute("d", `M${p.x} ${p.y}h0`);
    line.setAttribute("d", `M${p.x} 0V${H}`);
  };
  const latest = () => { show(points.at(-1)); line.setAttribute("d", ""); };
  latest();
  const plot = shape("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": `Score over the last ${points.length} checks, from ${Math.round(points[0].score)} to ${Math.round(points.at(-1).score)}` },
    shape("path", { class: "gridline", d: `M0 0H${W}M0 ${H / 2}H${W}M0 ${H}H${W}` }), line, shape("path", { class: "trend", d: path }), mark);
  plot.addEventListener("pointermove", (event) => {
    const box = plot.getBoundingClientRect();
    const x = ((event.clientX - box.left) / box.width) * W;
    show(points.reduce((best, p) => (Math.abs(p.x - x) < Math.abs(best.x - x) ? p : best)));
  });
  plot.addEventListener("pointerleave", latest);
  return make("div", { class: "card pad stack" }, make("div", { class: "row apart" }, make("div", { class: "strong" }, "Score, check by check"), words),
    make("div", { class: "plot" }, make("div", { class: "scale soft small", "aria-hidden": "true" }, make("span", {}, "100"), make("span", {}, "50"), make("span", {}, "0")), plot),
    more("Show as a table", make("div", { class: "scroll" }, make("table", { class: "plain-table" },
      make("thead", {}, make("tr", {}, ["When", "Score", "Hold", "Broken", "Not known"].map((h) => make("th", { scope: "col" }, h)))),
      make("tbody", {}, [...decision.past].reverse().map(({ evaluatedAt, summary: s }) => make("tr", {}, [when(evaluatedAt), s.score === null ? "–" : String(s.score), String(s.supported), String(s.contradicted), String(s.unknown)].map((c) => make("td", {}, c)))))))));
}

const go = (tab, then) => () => {
  location.hash = tab;
  showTab(); // before the rest, so that what it opens can take the focus
  then?.();
  draw();
  keepFocus();
};

// Someone who works by keyboard stays where they were. What they pressed may be gone, drawn afresh or hidden: then the
// focus goes to what was said, or to the heading.
function keepFocus(pressed) {
  if (pressed?.isConnected && pressed.offsetParent) return pressed.focus({ preventScroll: true });
  if (document.activeElement !== document.body && document.activeElement?.offsetParent) return;
  const target = [$("problem"), $("done"), ...document.querySelectorAll("main h1")].find((el) => el.offsetParent);
  if (!target) return;
  target.tabIndex = -1;
  target.focus({ preventScroll: true });
}

const lookAt = (kind, only = {}) => { view = { kind, only, sort: "", shown: ROWS, opened: new Set() }; $("search").value = ""; };

function tile(number, label, tone, onclick) {
  return make("button", { type: "button", class: "tile card", onclick }, make("span", { class: `figure ${number ? tone : ""}` }, String(number)), make("span", { class: "small" }, label));
}

function drawOverview() {
  $("unsaved").hidden = !health.ledger?.saveFailed;
  $("overruled").hidden = !health.ledger?.changesOverruled;
  const live = accepted();
  const rules = live.flatMap((d) => d.rules);
  const open = state.reviews.filter(isOpen).length;
  $("headline").textContent = headline(rules);
  $("last-read").textContent = lastRead();
  document.querySelectorAll("[data-last-read]").forEach((el) => { el.textContent = lastRead(); });
  $("read-what").replaceChildren(...(page.subscriptions.length > 1 ? [choose("What to read", { "": "Every subscription", ...Object.fromEntries(page.subscriptions.map((s) => [s, s])) }, readWhat, (v) => { readWhat = v; })] : []));
  const missing = state.runs.flatMap((r) => r.missing.map((m) => `${m}${state.runs.length > 1 ? `, for ${r.subscription}` : ""}.`));
  if (page.lastTimedRead && !page.lastTimedRead.whole) missing.push(`The timed read on ${when(page.lastTimedRead.at)} did not get everything. The app tries again in ${hoursWord(page.readEveryHours)}, or press “Read Azure now”.`);
  $("missing").hidden = !missing.length;
  $("missing").replaceChildren(...missing.map((m) => make("li", {}, m)));
  const serious = matching(state.items, "recommendation", "", { impact: "High" }).filter((i) => i.bad).length;
  const count = (kind) => matching(state.items, kind, "").length;
  $("tiles").hidden = !state.items.length;
  $("tiles").replaceChildren(
    tile(rules.filter((r) => r.verdict === "contradicted").length, "rules broken", "bad", () => $("checks").scrollIntoView()),
    tile(open, open === 1 ? "review waiting" : "reviews waiting", "warn", go("reviews", () => { reviewsShown = "open"; })),
    tile(serious, "high-impact recommendations", "bad", go("found", () => lookAt("recommendation", { impact: "High" }))),
    tile(count("retirement"), "services being retired", "warn", go("found", () => lookAt("retirement"))),
    tile(count("resource"), "resources", "", go("found", () => lookAt("resource"))));
  $("checks").replaceChildren(...live.map((d) => {
    const known = d.rules.filter((r) => r.verdict === "supported" || r.verdict === "contradicted").length;
    const nothing = d.rules.filter((r) => r.verdict === "not-applicable").length;
    const score = d.rules.some((r) => r.old) ? null : d.drift.summary?.score;
    return make("div", { class: "stack" },
      make("div", { class: "row apart" }, make("h2", {}, d.title), button("Change", go("decisions", () => change(d)), { "aria-label": `Change ${d.title}` })),
      make("div", { class: "card figures" },
        make("div", {}, make("div", { class: "strong" }, "Score"),
          make("div", { class: "figure" }, ...(score === null || score === undefined ? ["–"] : [String(score), make("span", {}, " of 100")])),
          make("div", { class: "soft small" }, "How much of what could be checked matches your rules. Serious rules count for more.")),
        make("div", {}, make("div", { class: "strong" }, "Checked"),
          make("div", { class: "figure" }, String(known), make("span", {}, ` of ${d.rules.length} ${d.rules.length === 1 ? "rule" : "rules"}`)),
          make("div", { class: "soft small" }, `A rule that could not be checked lowers this number, never the score.${nothing ? ` ${nothing === 1 ? "One rule has" : `${nothing} rules have`} nothing to check.` : ""}`))),
      ruleList([...d.rules].sort((a, b) => WORST.indexOf(a.verdict) - WORST.indexOf(b.verdict))), history(d) || "");
  }));
  $("waiting").textContent = open || "";
  $("waiting").closest("a").ariaLabel = open ? `Reviews, ${open} waiting` : null;
  const next = [];
  if (!live.length) {
    const drafts = state.decisions.some((d) => d.status === "draft" || d.status === "proposed");
    next.push(make("p", {}, drafts ? "You have a draft. Accept it and its rules are checked here." : "Add a decision to say what should stay true. Its rules are then checked here."),
      drafts ? button("Go to Decisions", go("decisions")) : button("Add a decision", go("decisions", addDecision)));
  }
  $("next").replaceChildren(...(next.length ? [make("div", { class: "row apart" }, ...next)] : []));
  $("kept").textContent = `${keepsRecords() ? "Records are saved, so a restart or an update keeps them." : "Records are kept only while the app is running. A restart or an update clears them, and you read Azure again. Save a decision to a file to keep it."} This page is a check on your own decisions, not an audit.`;
}

const WORST = ["contradicted", "unknown", "supported", "not-applicable"];

function drawFound() {
  const total = (k) => state.items.filter((i) => k === "all" || i.kind === k).length;
  $("kinds").replaceChildren(...Object.entries({ all: "All", ...KINDS }).map(([k, label]) => button(`${label} (${total(k)})`, () => {
    view = { ...view, kind: k, only: {}, shown: ROWS };
    drawFound();
    $("kinds").querySelector(`[data-kind="${k}"]`).focus();
  }, { "aria-pressed": String(k === view.kind), "data-kind": k })));
  const rows = matching(state.items, view.kind, "");
  const filter = (label, key, wordsFor = (v) => v) => {
    const values = valuesOf(rows, key);
    if (values.length < 2 && !view.only[key]) return null;
    return choose(label, { "": "Any", ...Object.fromEntries(values.map((v) => [v, wordsFor(v)])) }, view.only[key] || "", (v) => { view.only = { ...view.only, [key]: v }; view.shown = ROWS; drawRows(); });
  };
  $("narrow").replaceChildren(...[
    filter("About", "category", (v) => CATEGORIES[v] || v), filter("Impact", "impact"), filter("Resource group", "group"),
    view.kind === "resource" && filter("Region", "region"), view.kind === "resource" && filter("Type", "type"), filter("Subscription", "subscription"),
    choose("Order", { "": "Most important first", name: "Name", where: "Where" }, view.sort, (v) => { view.sort = v; drawRows(); }),
  ].filter(Boolean));
  drawFiles();
  drawRows();
}

const listed = () => sorted(matching(state.items, view.kind, $("search").value, view.only), view.sort);

function details(item) {
  const link = linkOf(item.link);
  const facts = Object.entries({ "Resource group": item.group, Type: item.type, Region: item.region, Size: item.sku, Tags: item.tags && Object.entries(item.tags).map(([k, v]) => `${k}=${v}`).join(", "), Subscription: item.subscription, Id: item.id }).filter(([, v]) => v);
  const makers = rulesFrom(item, policyChoices(state.records));
  return make("div", { class: "stack inner" },
    item.detail && item.detail !== item.text && make("p", {}, item.detail),
    item.todo && item.todo !== item.text && make("p", {}, make("strong", {}, "What to do: "), item.todo),
    item.benefit && make("p", {}, make("strong", {}, "What it gives you: "), item.benefit),
    link && make("p", {}, make("a", { href: link, target: "_blank", rel: "noreferrer noopener" }, "Read more at Microsoft")),
    make("dl", {}, facts.map(([k, v]) => [make("dt", {}, k), make("dd", { class: "mono small" }, v)])),
    makers.length > 0 && make("div", { class: "row" }, make("span", { class: "strong" }, "Make it a rule:"), makers.map((rule) => button(sentence(rule), go("decisions", () => editor.edit({ ...emptyDraft(page.subscriptions), title: sentence(rule).slice(0, 120), rules: [rule] }, hints()))))));
}

function drawRows() {
  const rows = listed();
  $("rows").replaceChildren(...rows.slice(0, view.shown).flatMap((r) => {
    const key = `${r.kind} ${r.id} ${r.text}`;
    const under = make("tr", { class: "under", hidden: !view.opened.has(key) }, make("td", { colSpan: 3 }));
    const fill = () => { if (!under.hidden && !under.firstChild.childNodes.length) under.firstChild.append(details(r)); };
    fill();
    const open = make("button", { type: "button", class: "opener strong", "aria-expanded": String(!under.hidden), onclick: () => {
      under.hidden = !under.hidden;
      open.setAttribute("aria-expanded", String(!under.hidden));
      view.opened[under.hidden ? "delete" : "add"](key);
      fill();
    } }, r.text);
    return [make("tr", {}, make("td", {}, r.label), make("td", {}, open, make("div", { class: `small ${r.bad ? "bad" : "soft"}` }, r.note)), make("td", {}, r.where)), under];
  }));
  $("no-rows").hidden = rows.length > 0;
  $("no-rows").textContent = !state.runs.length && !state.files.length ? "Nothing yet. Read Azure from the Overview." : state.items.length ? "Nothing matches." : "Azure answered, and there was nothing to list.";
  $("more-rows").hidden = rows.length <= view.shown;
  $("row-count").textContent = rows.length ? `Showing ${Math.min(rows.length, view.shown)} of ${rows.length}` : "";
  $("download-rows").disabled = !rows.length;
}

// ----------------------------------------------------------------------------------------------- inventory files

const COLUMNS = "id, name, type, location, resourceGroup, subscriptionId, tags, sku, zones, identity, kind, properties";
let fileFor = "";

function drawFiles() {
  $("file-count").textContent = state.files.length ? ` (${state.files.length} added)` : "";
  if (!fileFor || !page.subscriptions.includes(fileFor)) fileFor = page.subscriptions[0] || "";
  const query = make("pre", {});
  const write = () => { query.textContent = `az graph query --subscriptions ${fileFor || "YOUR-SUBSCRIPTION-ID"} --first 1000 --output json \\\n  -q "Resources | project ${COLUMNS}" > inventory.json\ndownload inventory.json`; };
  write();
  const picked = make("input", { type: "file", id: "file", accept: ".json,.tfstate,application/json" });
  const ofWhich = page.subscriptions.length ? page.subscriptions.length > 1 && choose("Which subscription is it from", Object.fromEntries(page.subscriptions.map((s) => [s, s])), fileFor, (v) => { fileFor = v; write(); })
    : make("label", {}, "Which subscription is it from", make("input", { type: "text", value: fileFor, placeholder: "The subscription's ID", oninput: (e) => { fileFor = e.target.value.trim(); write(); } }));
  $("files-body").replaceChildren(
    make("p", {}, "When the app reads Azure it gets each resource's name, type and region. It does not get settings, such as tags, encryption or zones. A file fills that in, so rules about settings can be checked."),
    make("ol", { class: "steps" },
      make("li", {}, "Open ", make("a", { href: "https://shell.azure.com", target: "_blank", rel: "noreferrer noopener" }, "Azure Cloud Shell"), " and choose Bash."),
      make("li", {}, "Paste this and press Enter. If it asks to install resource-graph, answer Y.", query, button("Copy", async (event) => { const b = event.currentTarget; await navigator.clipboard.writeText(query.textContent); b.textContent = "Copied"; })),
      make("li", {}, "Your browser downloads inventory.json. Choose it here.")),
    ...(ofWhich ? [ofWhich] : []),
    make("label", {}, "The file", picked),
    make("div", { class: "row" }, button("Add the file", act(() => addFile(picked.files[0])), { class: "main" }), make("span", { class: "soft small" }, "A Terraform state file, or a plan saved as JSON, works too. Passwords and keys in it are removed before it is kept.")),
    ...(state.files.length ? [make("ul", { class: "bullets" }, state.files.map((f) => make("li", {}, `${f.provenance.artifactName || fileWord(f.kind)}: ${f.correlations.length} resources, added ${when(f.retrievedAt)}${f.expiresAt ? `, counts until ${when(f.expiresAt)}` : ""}.`)))] : []));
}

async function addFile(file) {
  if (!file) throw new Refused("Choose a file first.");
  if (!fileFor) throw new Refused("Say which subscription the file is from.");
  const most = health.limits.maxUploadBytes || 5000000;
  const tooBig = `That file is too large. The most this app takes is ${Math.floor(most / 1000000)} MB. Leave “properties” out of the command, or ask for one resource group at a time.`;
  if (file.size > most) throw new Refused(tooBig);
  let payload;
  try {
    payload = JSON.parse(textOf(new Uint8Array(await file.arrayBuffer())));
  } catch {
    throw new Refused("That file is not JSON. Choose the inventory.json that Cloud Shell downloaded.");
  }
  const what = fileKind(payload);
  if (!what) throw new Refused("That file is not an inventory this app knows. It takes a Resource Graph export, a Terraform state file, or a Terraform plan saved as JSON.");
  const cut = payload.skip_token || payload.total_records > payload.count;
  const added = await tool("evidence_ingest", {
    kind: what, evidenceClass: "imported", payload, subject: { scope: "subscription", subscriptionId: fileFor }, provenance: { sourceType: "upload", artifactName: file.name.slice(0, 200) },
  });
  await checkAll();
  told(`Added ${file.name}: ${added.resourceCount} resources.${cut ? " There are more in Azure than the file holds, so what is missing from it stays not known." : ""}`);
}

// ----------------------------------------------------------------------------------------------------- decisions

const STATES = {
  draft: "Draft. It counts for nothing until someone accepts it.",
  proposed: "Proposed. It counts for nothing until someone accepts it.",
  accepted: "In use. Checked each time Azure is read.",
  superseded: "Replaced by a newer decision.",
  deprecated: "Taken out of use.",
  rejected: "Turned down.",
};

const change = (d, options) => editor.edit(draftOf(d, options), hints());
const addDecision = () => editor.pick(hints(), problem);

function decisionCard(d) {
  const waiting = d.status === "draft" || d.status === "proposed";
  const used = IN_USE.includes(d.status);
  const { subscriptionIds: subs, resourceGroupNames: groups } = d.scope;
  const replaces = waiting ? state.decisions.filter((other) => d.supersedes.includes(other.decisionId) && IN_USE.includes(other.status)).map((other) => `“${other.title}”`) : [];
  const start = async (event) => {
    if (!replaces.length || await sure(`Accept “${d.title}”? It replaces ${names(replaces, 20)}, which ${replaces.length === 1 ? "is" : "are"} no longer checked from then on. This cannot be undone.`, "Accept and replace")) await act(() => accept(d.decisionId))(event);
  };
  const report = (name, type) => act(async () => { saveFile(`${fileName(d.title)}-${name}`, (await tool("report_bundle", { decisionId: d.decisionId })).files[name], type); });
  return make("article", { class: "card pad stack" },
    make("div", { class: "row apart" },
      make("div", {}, make("h2", {}, d.title), make("p", { class: "soft" }, STATES[d.status] || `Status: ${d.status}.`)),
      waiting && button("Accept and start checking", start, { class: "main" })),
    replaces.length > 0 && make("p", { class: "note" }, `Accepting it replaces ${names(replaces, 20)}.`),
    d.context && make("p", {}, d.context),
    make("ul", { class: "bullets" }, d.rules.map((r) => make("li", {}, `${r.text}. `, d.status === "accepted" && make("span", { class: `strong ${r.tone}` }, r.word)))),
    make("p", { class: "soft small" }, `Covers ${groups.length ? `the resource groups ${names(groups, 5)}` : "every resource group"} in ${subs.length ? names(subs, 3) : "every subscription"}. Written ${when(d.createdAt)}${d.acceptedAt ? `, accepted ${when(d.acceptedAt)}` : ""}.`),
    make("div", { class: "row" },
      used && button("Change", () => change(d), { "aria-label": `Change ${d.title}` }),
      button("Copy", () => change(d, { copy: true }), { "aria-label": `Copy ${d.title}` }),
      button("Save to a file", () => { const { supersedes: _, ...keep } = toDecision(draftOf(d, { copy: true })); saveFile(`${fileName(d.title)}.json`, JSON.stringify({ ...keep, title: d.title }, null, 2), "application/json"); }, { "aria-label": `Save ${d.title} to a file` }),
      used && button(waiting ? "Discard" : "Take out of use", async (event) => {
        const yes = waiting ? "Discard it" : "Take it out of use";
        if (await sure(`${yes.replace("it", `“${d.title}”`)}? ${waiting ? "" : "Its rules are no longer checked and its open reviews are closed. "}It stays in the list of old decisions. This cannot be undone, but you can copy it.`, yes)) await act(() => tool("adr_retire", { decisionId: d.decisionId, ...actor() }))(event);
      })),
    d.status === "accepted" && d.drift.findings.length > 0 && more("Download a report", make("p", { class: "soft small" }, "The last check: every rule, every resource, and what was seen."),
      make("div", { class: "row" }, button("To read (Markdown)", report("report.md", "text/markdown")), button("For a spreadsheet (CSV)", report("findings.csv", "text/csv")), button("For a program (JSON)", report("report.json", "application/json")))));
}

function drawDecisions() {
  const used = state.decisions.filter((d) => IN_USE.includes(d.status));
  const old = state.decisions.filter((d) => !IN_USE.includes(d.status));
  $("decision-list").replaceChildren(...(used.length ? used.map(decisionCard) : [make("p", { class: "soft" }, "No decisions yet. Add one, and start from a ready-made set of rules if you like.")]),
    ...(old.length ? [more(`Old decisions (${old.length})`, old.map(decisionCard))] : []));
}

// ------------------------------------------------------------------------------------------------------- reviews

const SHOWN = { open: ["open"], answered: ["approved", "rejected"], closed: ["expired"] };

function drawReviews() {
  const byId = new Map(state.decisions.map((d) => [d.decisionId, d]));
  const typed = new Map([...document.querySelectorAll("#review-list textarea")].map((t) => [t.id, t.value]));
  const of = (key) => state.reviews.filter((r) => SHOWN[key].includes(r.proposal.status));
  $("review-kinds").replaceChildren(...Object.entries({ open: "Waiting", answered: "Answered", closed: "Closed" }).map(([key, label]) => button(`${label} (${of(key).length})`, () => {
    reviewsShown = key;
    drawReviews();
    $("review-kinds").querySelector(`[data-kind="${key}"]`).focus();
  }, { "aria-pressed": String(key === reviewsShown), "data-kind": key })));
  const list = of(reviewsShown);
  const none = { open: "Nothing to answer. A review appears here when a rule is broken.", answered: "Nothing has been answered yet.", closed: "None. A review closes by itself when its decision is replaced or taken out of use." };
  $("review-list").replaceChildren(...(list.length ? list.map((review) => {
    const p = review.proposal;
    const decision = byId.get(p.decisionId);
    const rules = decision?.rules.filter((r) => p.claimIds.includes(r.claimId)) || [];
    const where = names(p.impactedResourceIds.map(lastPart), 5);
    const hits = rules.flatMap((r) => r.hits).filter((h) => h.tone === "bad" && p.impactedResourceIds.some((id) => id.toLowerCase() === h.id.toLowerCase()));
    const id = `reason-${p.proposalId}`;
    const answer = review.approvals.at(-1);
    const decide = (choice) => act(() => tool("review_decide", { proposalId: p.proposalId, decision: choice, comment: $(id).value.trim(), seenEvidenceIds: p.evidenceIds, ...actor() }));
    return make("article", { class: "card pad stack" },
      make("div", {}, make("h2", {}, reviewTitle(p.title)), make("p", { class: "soft" }, `${decision ? `From the decision “${decision.title}”. ` : ""}Raised ${when(p.createdAt)}.`)),
      make("div", { class: "two" },
        make("div", {}, make("h3", {}, "What was found"),
          hits.length ? make("ul", { class: "bullets" }, hits.slice(0, 10).map((h) => make("li", {}, make("strong", {}, h.name), `: ${h.said}`)), hits.length > 10 && make("li", {}, `and ${hits.length - 10} more`)) : make("p", {}, where ? `On ${where}.` : "It applies to the subscription, not to one resource."),
          isOpen(review) && rules.length > 0 && rules.every((r) => r.verdict === "supported") && make("p", { class: "ok" }, "This rule holds again since the last reading.")),
        make("div", {}, make("h3", {}, "What is suggested"), make("ul", { class: "bullets" }, p.recommendedActions.map((a) => make("li", {}, a.action))))),
      isOpen(review) && make("label", { htmlFor: id }, "Your reason (optional)", make("textarea", { id, rows: 2, maxLength: 2000, value: typed.get(id) || "" })),
      isOpen(review) && make("div", { class: "row" }, button("Approve", decide("approve"), { class: "main" }), button("Decline", decide("reject")),
        make("span", { class: "soft small" }, "Approve: we will do this. You are asked again if a later check still finds it. Decline: we accept it as it is. You are asked again only if something new breaks the rule.")),
      p.status === "expired" && make("p", { class: "note" }, "Closed, because its decision was replaced or taken out of use."),
      answer && make("p", { class: "note" }, make("strong", {}, answer.decision === "approve" ? "Approved" : "Declined"), ` on ${when(answer.at)}. ${answer.comment ? `Reason: ${answer.comment}` : "No reason was given."}`));
  }) : [make("p", { class: "soft" }, none[reviewsShown])]));
}

// ------------------------------------------------------------------------------------------------------ settings

const hoursWord = (n) => (n % 24 ? `${n} ${n === 1 ? "hour" : "hours"}` : `${n / 24} ${n === 24 ? "day" : "days"}`);

function drawSettings() {
  const { limits } = health;
  const rows = [
    ["Version", health.version, "image_ref"],
    ["Who can sign in", signIn ? "People on the list" : "Anyone on this computer", "sign_in_user_object_ids"],
    ["Subscriptions it reads", page.subscriptions.join(", ") || "None", "reader_scopes"],
    ["Connected to Azure", page.canRead ? "Yes, and it can only read" : "No", ""],
    ["Reads Azure by itself", page.readEveryHours ? `Every ${hoursWord(page.readEveryHours)}` : "No, only when someone presses the button", "read_every_hours"],
    ["Records survive a restart", keepsRecords() ? "Yes" : "No", "keep_records"],
    ["A reading is kept for", limits.evidenceTtlHours ? hoursWord(limits.evidenceTtlHours) : "–", ""],
    ["Largest file it takes", limits.maxUploadBytes ? `${Math.floor(limits.maxUploadBytes / 1000000)} MB, ${limits.maxRows} rows` : "–", ""],
  ];
  $("settings-rows").replaceChildren(...rows.map((r) => make("tr", {}, r.map((c) => make("td", {}, c || "–")))));
  const word = (e) => (e.kind === "azure-mcp-result" ? KINDS[kindOf({ kind: e.kind, provenance: { tool: e.tool } })] || e.tool : fileWord(e.kind));
  $("record-rows").replaceChildren(...(state.evidence.length ? state.evidence.slice(0, 100).map((e) => make("tr", {}, [word(e), when(e.retrievedAt), e.expiresAt ? when(e.expiresAt) : "–"].map((c) => make("td", {}, c)))) : [make("tr", {}, make("td", { colSpan: 3 }, "None yet."))]));
}

function draw() {
  drawOverview();
  drawFound();
  drawDecisions();
  drawReviews();
  drawSettings();
}

function showTab() {
  const tab = TABS.includes(location.hash.slice(1)) ? location.hash.slice(1) : "overview";
  for (const name of TABS) $(name).hidden = name !== tab;
  document.querySelectorAll("nav a").forEach((a) => {
    if (a.hash === `#${tab}`) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  scrollTo(0, 0);
}

// Leaving a tab leaves what was said there.
function turnTo() {
  told("");
  problem("");
  showTab();
}

// -------------------------------------------------------------------------------------------------------- acting

function told(text) {
  $("done").hidden = !text;
  $("done").textContent = text || "";
}

function problem(text) {
  $("problem").hidden = !text;
  $("problem").textContent = text || "";
}

function welcome(note) {
  $("app").hidden = true;
  $("welcome").hidden = false;
  $("welcome-note").hidden = !note;
  $("welcome-note").textContent = note || "";
}

let busy = false;

// One thing at a time: run it, load what changed, and say what went wrong in words.
function act(work) {
  return async (event) => {
    event?.preventDefault();
    if (busy) {
      problem("Still working on the last thing you asked. Wait for it to finish, then try again.");
      return;
    }
    busy = true;
    const button = event?.submitter || event?.currentTarget;
    if (button) button.disabled = true;
    problem("");
    told("");
    try {
      let refused = null;
      try {
        await work();
      } catch (error) {
        if (!(error instanceof Refused)) throw error;
        refused = error;
      }
      await load(); // after a refusal too: part of the work may have been done, or someone else changed something
      if (refused) failed(refused);
    } catch (error) {
      failed(error);
    } finally {
      busy = false;
      if (button) button.disabled = false;
      keepFocus(button);
    }
  };
}

function failed(error) {
  if (error instanceof SignInNeeded) {
    forget();
    state = NOTHING;
    editor.close();
    draw();
    welcome(error.message);
    return;
  }
  if (!(error instanceof Refused)) console.error(error);
  problem(error instanceof Refused ? error.message : "Something went wrong on this page. Load it again.");
}

async function accept(decisionId) {
  await tool("adr_accept", { decisionId, ...actor() });
  if (state.evidence.length) await tool("drift_evaluate", { decisionId });
}

async function checkAll() {
  const { decisions } = await tool("adr_list", { status: "accepted", limit: 200 });
  for (const { decisionId } of decisions) await tool("drift_evaluate", { decisionId });
}

async function readAzure() {
  const wanted = page.subscriptions.filter((s) => !readWhat || s === readWhat);
  $("read").textContent = "Reading…";
  try {
    const wrong = [];
    for (const [i, subscription] of wanted.entries()) {
      $("last-read").textContent = `Reading Azure now${wanted.length > 1 ? `, subscription ${i + 1} of ${wanted.length}` : ""}. This can take a minute or two.`;
      try {
        const lists = unanswered((await tool("collection_run_azure", { subscriptionId: subscription, ...actor() })).run);
        if (lists.length) wrong.push({ subscription, lists });
      } catch (error) {
        if (!(error instanceof Refused)) throw error;
        wrong.push({ subscription, words: error.message }); // the others can still be read
      }
    }
    await checkAll();
    if (wrong.length) throw new Refused(readingProblem(wrong, wanted.length));
    told("Azure was read, and every decision in use was checked.");
  } finally {
    $("read").textContent = "Read Azure now";
    $("last-read").textContent = lastRead();
  }
}

async function save(use) {
  const needs = editor.missing();
  if (needs) throw new Refused(needs);
  const draft = editor.current();
  if (!draft.subscriptions.length && page.subscriptions.length) throw new Refused("Tick at least one subscription.");
  const { decisionId } = await tool("adr_create", { decision: toDecision(draft) });
  editor.close(); // it is saved from here on: pressing again must not save it twice
  const { replaces } = draft;
  if (replaces && replaces.status !== "accepted") await tool("adr_retire", { decisionId: replaces.decisionId, ...actor() });
  if (use) await accept(decisionId);
  told(use ? state.evidence.length ? "Saved. Its rules were checked." : "Saved. Its rules are checked when Azure is read." : "Saved as a draft.");
}

// ------------------------------------------------------------------------------------------------------ starting

async function open() {
  page = await ask("/api/page");
  reads = Object.fromEntries((await tool("detector_list")).detectors.map((d) => [d.detectorId, d.resourceTypes]));
  $("who").textContent = signIn ? personName() : "No sign-in on this computer";
  $("sign-out").hidden = !signIn;
  $("read").disabled = !page.canRead || !page.subscriptions.length;
  $("welcome").hidden = true;
  $("app").hidden = false;
  showTab();
  await load();
}

async function start() {
  $("sign-in").addEventListener("click", () => leaveToSignIn(signIn, { choose: true }));
  $("sign-out").addEventListener("click", () => failed(new SignInNeeded("You are signed out of this page. You may still be signed in to Microsoft in this browser.")));
  $("read").addEventListener("click", act(readAzure));
  $("search").addEventListener("input", () => { view.shown = ROWS; drawRows(); });
  $("more-rows").addEventListener("click", () => { view.shown += ROWS; drawRows(); });
  $("download-rows").addEventListener("click", () => saveFile("cloud-crawler-list.csv", csv(listed()), "text/csv"));
  $("add").addEventListener("click", addDecision);
  $("cancel").addEventListener("click", () => { editor.close(); $("add").focus(); });
  // Enter in a box would press the first button, which accepts the decision. That takes a press of the button itself.
  $("editor").addEventListener("keydown", (event) => { if (event.key === "Enter" && event.target.matches("input")) event.preventDefault(); });
  $("editor").addEventListener("submit", (event) => act(() => save(event.submitter?.value === "use"))(event));
  addEventListener("hashchange", turnTo);
  try {
    signIn = (await (await fetch("/web/config.json")).json()).signIn;
    if (signIn && !(await finishSignIn(signIn))) {
      if (wasSignedIn()) await leaveToSignIn(signIn);
      else welcome();
      return;
    }
    await open();
  } catch (error) {
    if (error instanceof SignInNeeded) return failed(error);
    $("app").hidden = false;
    failed(error);
  }
}

start();

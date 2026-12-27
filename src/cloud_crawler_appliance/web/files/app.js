import { SignInNeeded, bearer, finishSignIn, forget, leaveToSignIn, personName, wasSignedIn } from "/web/auth.js";
import {
  KINDS, headline, lastPart, matching, missingLists, names, newDecision, newestRuns, policyChoices, readingProblem, readings,
  refusalText, reviewTitle, rulesOf, unanswered,
} from "/web/logic.js";

const $ = (id) => document.getElementById(id);
const TABS = ["overview", "found", "decisions", "reviews"];
const ICONS = { ok: "M3 9.5l4 4 8-9", bad: "M4 4l10 10M14 4L4 14", warn: "M6 6.5a3 3 0 1 1 4.5 2.6c-1 .6-1.5 1.1-1.5 2.1M9 14.5v.1", soft: "M4 9h10" };

let signIn = null; // where to sign in; null when this appliance asks nobody (this computer only)
let page = { subscriptions: [], canRead: false };
let state = { decisions: [], reviews: [], records: [], runs: [], items: [] };
let kind = "all";

// Everything is put on the page as text, never as markup: names and descriptions come from Azure and from people.
function make(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") el.className = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key in el) el[key] = value;
    else el.setAttribute(key, value);
  }
  el.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

function verdict(rule) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 18 18");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[rule.tone]);
  svg.append(path);
  return make("span", { class: `verdict ${rule.tone}` }, svg, rule.word);
}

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

async function load() {
  const [listed, reviews, evidence] = await Promise.all([
    tool("adr_list", { limit: 200 }),
    tool("review_list", { status: null, limit: 200 }),
    tool("evidence_list", { kind: "azure-mcp-result", limit: 200 }),
  ]);
  const runs = newestRuns(evidence.evidence);
  const readAt = new Map(evidence.evidence.map((e) => [e.evidenceId, e.retrievedAt]));
  const [decisions, answers, records] = await Promise.all([
    Promise.all(listed.decisions.map(async ({ decisionId }) => {
      const [decision, drift] = await Promise.all([
        tool("adr_get", { decisionId }), tool("drift_list", { decisionId, latestOnly: true, limit: 200 }),
      ]);
      return { ...decision, drift, rules: rulesOf(decision, drift, readAt) };
    })),
    Promise.all(reviews.proposals.map((p) => (p.status === "open" ? { proposal: p, approvals: [] } : tool("review_get", { proposalId: p.proposalId })))),
    Promise.all(runs.map((run) => Promise.all(run.ids.map(async (evidenceId) => (await tool("evidence_get", { evidenceId })).evidence)))),
  ]);
  runs.forEach((run, i) => { run.missing = missingLists(records[i]); });
  state = { decisions, reviews: answers.reverse(), records: records.flat(), runs, items: readings(records.flat()) };
  draw();
}

// ------------------------------------------------------------------------------------------------------- drawing

const when = (iso) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
const accepted = () => state.decisions.filter((d) => d.status === "accepted");
const isOpen = (review) => review.proposal.status === "open";

function lastRead() {
  if (!state.runs.length) return page.canRead ? "Azure has not been read since the app started." : "This app is not connected to Azure, so it cannot read it.";
  const oldest = state.runs.map((r) => r.at).sort()[0];
  return `Azure was last read on ${when(oldest)}.`;
}

function ruleList(rules) {
  return make("ul", { class: "card rules" }, ...rules.map((r) => make("li", {}, verdict(r),
    make("div", {}, make("div", { class: "strong" }, `${r.text}.`), make("div", { class: "soft small" }, r.why)))));
}

function drawOverview() {
  const live = accepted();
  const rules = live.flatMap((d) => d.rules);
  $("headline").textContent = headline(rules);
  $("last-read").textContent = lastRead();
  document.querySelectorAll("[data-last-read]").forEach((el) => { el.textContent = lastRead(); });
  const missing = state.runs.flatMap((r) => r.missing.map((m) => `${m} did not come back${state.runs.length > 1 ? ` for ${r.subscription}` : ""}.`));
  $("missing").hidden = !missing.length;
  $("missing").replaceChildren(...missing.map((m) => make("li", {}, m)));
  $("checks").replaceChildren(...live.map((d) => {
    const known = d.rules.filter((r) => r.verdict !== "unknown").length;
    const score = d.rules.some((r) => r.old) ? null : d.drift.summary?.score;
    return make("div", {},
      make("h2", {}, d.title),
      make("div", { class: "card figures" },
        make("div", {}, make("div", { class: "strong" }, "Score"),
          make("div", { class: "figure" }, ...(score === null || score === undefined ? ["–"] : [String(score), make("span", {}, " of 100")])),
          make("div", { class: "soft small" }, "How much of what could be checked matches your rules. Serious rules count for more.")),
        make("div", {}, make("div", { class: "strong" }, "Checked"),
          make("div", { class: "figure" }, String(known), make("span", {}, ` of ${d.rules.length} ${d.rules.length === 1 ? "rule" : "rules"}`)),
          make("div", { class: "soft small" }, "A rule that could not be checked lowers this number, never the score."))),
      ruleList(d.rules));
  }));
  const open = state.reviews.filter(isOpen).length;
  $("waiting").textContent = open ? ` (${open})` : "";
  const next = [];
  if (!live.length) {
    const drafts = state.decisions.some((d) => d.status === "draft" || d.status === "proposed");
    next.push(make("p", {}, drafts ? "You have a draft. Accept it and its rules are checked here." : "Add a decision to say what should stay true. Its rules are then checked here."),
      make("button", { type: "button", onclick: () => { location.hash = "decisions"; } }, "Go to Decisions"));
  } else if (open) {
    next.push(make("p", {}, open === 1 ? "One review is waiting for your answer." : `${open} reviews are waiting for your answer.`),
      make("button", { type: "button", onclick: () => { location.hash = "reviews"; } }, "Go to Reviews"));
  }
  $("next").replaceChildren(...(next.length ? [make("div", { class: "row apart" }, ...next)] : []));
}

function drawFound() {
  const total = (k) => state.items.filter((i) => k === "all" || i.kind === k).length;
  $("kinds").replaceChildren(...Object.entries({ all: "All", ...KINDS }).map(([k, label]) => make("button", {
    type: "button", "aria-pressed": String(k === kind), "data-kind": k,
    onclick: () => { kind = k; drawFound(); $("kinds").querySelector(`[data-kind="${k}"]`).focus(); },
  }, `${label} (${total(k)})`)));
  drawRows();
}

function drawRows() {
  const rows = matching(state.items, kind, $("search").value);
  $("rows").replaceChildren(...rows.map((r) => make("tr", {}, make("td", {}, r.label),
    make("td", {}, make("div", { class: "strong" }, r.text), make("div", { class: `small ${r.bad ? "bad" : "soft"}` }, r.note)), make("td", {}, r.where))));
  $("no-rows").hidden = rows.length > 0;
  $("no-rows").textContent = !state.runs.length ? "Nothing yet. Read Azure from the Overview." : state.items.length ? "Nothing matches." : "Azure answered, and there was nothing to list.";
}

const STATES = {
  draft: "Draft. It counts for nothing until someone accepts it.",
  proposed: "Proposed. It counts for nothing until someone accepts it.",
  accepted: "Accepted. Checked each time Azure is read.",
};

function drawDecisions() {
  const choices = policyChoices(state.records);
  const held = $("policy").value;
  $("policy").replaceChildren(...choices.map((c) => make("option", { value: c.key }, c.name)));
  if (choices.some((c) => c.key === held)) $("policy").value = held;
  else if (held) $("rule-policy").checked = false; // the one chosen is gone: never save another in its place
  $("policy").choices = choices;
  $("rule-policy").disabled = !choices.length;
  if (!choices.length) $("rule-policy").checked = false;
  $("policy-none").hidden = choices.length > 0;
  $("policy-label").hidden = !$("rule-policy").checked;
  $("decision-list").replaceChildren(...(state.decisions.length ? state.decisions.map((d) => {
    const waiting = d.status === "draft" || d.status === "proposed";
    return make("article", { class: "card pad stack" },
      make("div", { class: "row apart" },
        make("div", {}, make("h2", {}, d.title), make("p", { class: "soft" }, STATES[d.status] || `Status: ${d.status}.`)),
        waiting && make("button", { type: "button", onclick: act(() => accept(d.decisionId)) }, "Accept this decision")),
      make("ul", { class: "bullets" }, ...d.rules.map((r) => make("li", {}, `${r.text}. `, waiting ? null : make("span", { class: `strong ${r.tone}` }, r.word)))));
  }) : [make("p", { class: "soft" }, "No decisions yet.")]));
}

function drawReviews() {
  const titles = new Map(state.decisions.map((d) => [d.decisionId, d]));
  const typed = new Map([...document.querySelectorAll("#review-list textarea")].map((t) => [t.id, t.value]));
  const inOrder = [...state.reviews.filter(isOpen), ...state.reviews.filter((r) => !isOpen(r))];
  $("review-list").replaceChildren(...(inOrder.length ? inOrder.map((review) => {
    const p = review.proposal;
    const decision = titles.get(p.decisionId);
    const rules = decision?.rules.filter((r) => p.claimIds.includes(r.claimId)) || [];
    const where = names(p.impactedResourceIds.map(lastPart), 5);
    const id = `reason-${p.proposalId}`;
    const answer = review.approvals.at(-1);
    const decide = (choice) => act(() => tool("review_decide", { proposalId: p.proposalId, decision: choice, comment: $(id).value.trim(), seenEvidenceIds: p.evidenceIds, ...actor() }));
    return make("article", { class: "card pad stack" },
      make("div", {}, make("h2", {}, reviewTitle(p.title)), decision && make("p", { class: "soft" }, `From the decision “${decision.title}”`)),
      make("div", { class: "two" },
        make("div", {}, make("h3", {}, "What was found"), make("p", {}, where ? `On ${where}.` : "It applies to the subscription, not to one resource."),
          isOpen(review) && rules.length > 0 && rules.every((r) => r.verdict === "supported") && make("p", { class: "ok" }, "This rule holds again since the last reading.")),
        make("div", {}, make("h3", {}, "What is suggested"), make("ul", { class: "bullets" }, ...p.recommendedActions.map((a) => make("li", {}, a.action))))),
      isOpen(review) && make("label", { htmlFor: id }, "Your reason (optional)", make("textarea", { id, rows: 2, maxLength: 2000, value: typed.get(id) || "" })),
      isOpen(review) && make("div", { class: "row" },
        make("button", { type: "button", class: "main", onclick: decide("approve") }, "Approve"),
        make("button", { type: "button", onclick: decide("reject") }, "Decline")),
      answer && make("p", { class: "note" }, make("strong", {}, answer.decision === "approve" ? "Approved" : "Declined"), ` on ${when(answer.at)}. ${answer.comment ? `Reason: ${answer.comment}` : "No reason was given."}`));
  }) : [make("p", { class: "soft" }, "Nothing to answer. A review appears here when a rule is broken.")]));
}

function draw() {
  drawOverview();
  drawFound();
  drawDecisions();
  drawReviews();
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

// -------------------------------------------------------------------------------------------------------- acting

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
    }
  };
}

function failed(error) {
  if (error instanceof SignInNeeded) {
    forget();
    state = { decisions: [], reviews: [], records: [], runs: [], items: [] };
    draw();
    welcome(error.message);
    return;
  }
  if (!(error instanceof Refused)) console.error(error);
  problem(error instanceof Refused ? error.message : "Something went wrong on this page. Load it again.");
}

async function accept(decisionId) {
  await tool("adr_accept", { decisionId, ...actor() });
  if (state.runs.length) await tool("drift_evaluate", { decisionId });
}

async function readAzure() {
  $("read").textContent = "Reading…";
  $("last-read").textContent = "Reading Azure now. This can take a minute or two.";
  try {
    const wrong = [];
    for (const subscription of page.subscriptions) {
      try {
        const lists = unanswered((await tool("collection_run_azure", { subscriptionId: subscription, ...actor() })).run);
        if (lists.length) wrong.push({ subscription, lists });
      } catch (error) {
        if (!(error instanceof Refused)) throw error;
        wrong.push({ subscription, words: error.message }); // the others can still be read
      }
    }
    for (const d of accepted()) await tool("drift_evaluate", { decisionId: d.decisionId });
    if (wrong.length) throw new Refused(readingProblem(wrong, page.subscriptions.length));
  } finally {
    $("read").textContent = "Read Azure now";
    $("last-read").textContent = lastRead();
  }
}

async function save() {
  const policy = $("rule-policy").checked ? $("policy").choices.find((c) => c.key === $("policy").value) : null;
  const wanted = { name: $("new-name").value.trim(), subscriptions: page.subscriptions, advisor: $("rule-advisor").checked, retirement: $("rule-retirement").checked, policy };
  if (!wanted.name) throw new Refused("Give the decision a name.");
  if (!wanted.advisor && !wanted.retirement && !policy) throw new Refused("Tick at least one rule.");
  await tool("adr_create", { decision: newDecision(wanted) });
  $("new").reset();
  openForm(false);
}

function openForm(open) {
  $("new").hidden = !open;
  $("add").setAttribute("aria-expanded", String(open));
  $("add").textContent = open ? "Close" : "Add a decision";
  $("policy-label").hidden = !$("rule-policy").checked;
  if (open) $("new-name").focus();
}

// ------------------------------------------------------------------------------------------------------ starting

async function open() {
  page = await ask("/api/page");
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
  $("search").addEventListener("input", drawRows);
  $("add").addEventListener("click", () => openForm($("new").hidden));
  $("rule-policy").addEventListener("change", () => { $("policy-label").hidden = !$("rule-policy").checked; });
  $("new").addEventListener("submit", act(save));
  addEventListener("hashchange", showTab);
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

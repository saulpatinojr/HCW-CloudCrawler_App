// Small pieces of page. Everything is put on it as text, never as markup: names come from Azure and from people.

export const $ = (id) => document.getElementById(id);
const ICONS = { ok: "M3 9.5l4 4 8-9", bad: "M4 4l10 10M14 4L4 14", warn: "M6 6.5a3 3 0 1 1 4.5 2.6c-1 .6-1.5 1.1-1.5 2.1M9 14.5v.1", soft: "M4 9h10" };

export function make(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null) continue;
    if (key === "class") el.className = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key in el && key !== "list") el[key] = value;
    else el.setAttribute(key, value);
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

export function draw(tag, attributes, ...children) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attributes)) el.setAttribute(key, value);
  el.append(...children);
  return el;
}

export const verdict = ({ tone, word }) => make("span", { class: `verdict ${tone}` },
  draw("svg", { viewBox: "0 0 18 18", "aria-hidden": "true" }, draw("path", { d: ICONS[tone] })), word);

export const button = (label, onclick, props = {}) => make("button", { type: "button", onclick, ...props }, label);

export function choose(label, options, value, onchange, props = {}) {
  const select = make("select", { ...props, onchange: () => onchange(select.value) }, Object.entries(options).map(([key, words]) => make("option", { value: key }, words)));
  select.value = value;
  return make("label", {}, label, select);
}

export const more = (title, ...body) => make("details", {}, make("summary", {}, title), make("div", { class: "stack inner" }, body));

export function saveFile(name, text, type = "text/plain") {
  const url = URL.createObjectURL(new Blob([text], { type: `${type};charset=utf-8` }));
  make("a", { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

export const fileName = (title) => title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "decision";

// Asks before something that cannot be taken back. True when the person said yes.
export function sure(question, yes) {
  return new Promise((done) => {
    const dialog = make("dialog", { class: "card pad", onclose: () => { dialog.remove(); done(dialog.returnValue === "yes"); } },
      make("form", { method: "dialog", class: "stack" }, make("p", {}, question),
        make("div", { class: "row" }, make("button", { value: "yes", class: "main" }, yes), make("button", { value: "no" }, "Cancel"))));
    document.body.append(dialog);
    dialog.showModal();
  });
}

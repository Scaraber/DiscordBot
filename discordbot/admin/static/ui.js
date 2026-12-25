// Building blocks. Everything from the server is set as text, never as HTML: the
// app shows what other people wrote.
import { ICONS } from "./icons.js";

export const $ = (id) => document.getElementById(id);
const real = (child) => child !== null && child !== undefined && child !== false && child !== "";

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (name === "vars") for (const [key, v] of Object.entries(value)) node.style.setProperty(key, v);
    else if (name in node && name !== "list" && name !== "form") node[name] = value;
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.flat(3).filter(real));
  return node;
}

export function svg(tag, props = {}, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(props)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

export const icon = (name) => svg("svg", { class: "icon", viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: ICONS[name] }));

/* ------------------------------------------------------------- formatting */
export const money = (usd) => "$" + (usd === 0 || usd >= 0.1 ? usd.toFixed(2) : usd < 0.0001 ? "0.0001" : usd.toFixed(4).replace(/0{1,2}$/, ""));
export const count = (n) => Math.round(n).toLocaleString("en-US");
export const plural = (n, one, many = one + "s") => `${count(n)} ${n === 1 ? one : many}`;
export const nice = (name) => name.replace(/[_-]+/g, " ").replace(/(^| )\S/g, (c) => c.toUpperCase());
export const shortModel = (model) => { const s = model.split("/").pop(); return s === "free" ? "any free model" : s; };

export const clock = (ts) => new Date(ts * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
export function dayName(ts) {
  const date = new Date(ts * 1000), midnight = new Date().setHours(0, 0, 0, 0);
  const days = Math.round((midnight - new Date(date).setHours(0, 0, 0, 0)) / 86400000);
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days === -1) return "Tomorrow";
  return date.toLocaleDateString([], Math.abs(days) < 7 ? { weekday: "long" } : { day: "numeric", month: "long" });
}
export function when(ts) {
  const day = dayName(ts);
  return day === "Today" ? clock(ts) : `${day}, ${clock(ts)}`;
}
export const ago = (ts) => dayName(ts) === "Today" ? clock(ts) : dayName(ts) === "Yesterday" ? "Yesterday"
  : new Date(ts * 1000).toLocaleDateString([], { day: "numeric", month: "short" });

/* ---------------------------------------------------------------- controls */
export function button(text, onclick, { kind = "", icon: name, label, ...rest } = {}) {
  const node = el("button", { type: "button", className: `button ${kind}${text ? "" : " only"}`, "aria-label": label, title: text ? null : label, ...rest },
    name && icon(name), text && el("span", {}, text));
  if (onclick) node.onclick = async (event) => {
    const result = onclick(event);
    if (!(result instanceof Promise)) return;
    node.classList.add("busy");
    try { await result; } finally { node.classList.remove("busy"); }
  };
  return node;
}

export const outLink = (href, text, className = "") => el("a", { href, className, target: "_blank", rel: "noopener noreferrer" }, text, icon("external-link"));

export function toggle(checked, onchange, label) {
  return el("input", { type: "checkbox", className: "switch", role: "switch", checked, "aria-label": label, title: label,
    onchange: (event) => onchange?.(event.target.checked, event.target) });
}

export function segmented(label, options, current, onpick) {
  const node = el("div", { className: "segmented", role: "group", "aria-label": label });
  for (const [value, text] of options) {
    node.append(el("button", { type: "button", "aria-pressed": String(value === current), onclick: () => {
      for (const b of node.children) b.setAttribute("aria-pressed", String(b.value === String(value)));
      onpick(value);
    }, value: String(value) }, text));
  }
  return node;
}

export function field(label, input, hint) {
  return el("label", { className: "field" }, el("span", { className: "name" }, label), input, hint && el("span", { className: "hint" }, hint));
}

export function meter(used, limit, label) {
  const share = limit > 0 ? Math.min(1, used / limit) : 0;
  return el("div", { className: "meter" + (limit > 0 && share >= 1 ? " full" : ""), role: "img", "aria-label": label, vars: { "--share": `${share * 100}%` } });
}

export function table(heads, rows) {
  const line = (tag, cells) => el("tr", {}, cells.map((c, i) => el(tag, { className: heads[i][1] || "" }, c)));
  return el("div", { className: "table", tabIndex: 0 }, el("table", {},
    el("thead", {}, line("th", heads.map((h) => h[0]))), el("tbody", {}, rows.map((r) => line("td", r)))));
}

export const empty = (title, text, action, art) => el("div", { className: "empty" }, art, el("h2", {}, title), text && el("p", {}, text), action);
export const page = (title, intro, actions, ...parts) => el("div", { className: "page" },
  el("header", { className: "head" }, el("div", {}, el("h1", {}, title), intro && el("p", { className: "soft" }, intro)),
    actions && el("div", { className: "row" }, actions)), ...parts);
export const section = (title, side, ...parts) => el("section", {}, el("div", { className: "row between" }, el("h2", {}, title), side), ...parts);
export const notice = (kind, text, action) => el("div", { className: `notice ${kind}` },
  icon(kind === "info" ? "info" : "triangle-alert"), el("p", {}, text), action);

/* --------------------------------------------- toasts, dialogs and menus */
export function say(text, bad = false) {
  const toast = el("div", { className: "toast" + (bad ? " bad" : "") }, icon(bad ? "triangle-alert" : "check"), el("p", {}, text));
  const home = [...document.querySelectorAll("dialog[open]")].at(-1) || document.body;   // a dialog covers everything else
  home.append($("toasts"));
  $("toasts").replaceChildren(toast);
  setTimeout(() => { toast.classList.add("leaving"); setTimeout(() => toast.remove(), 200); }, bad ? Math.max(6000, text.length * 75) : 2800);
}

// Shows a dialog. `build(close)` returns what is in it. Resolves with what close() was given.
export function dialog(title, build, className = "") {
  return new Promise((resolve) => {
    let result = null;
    const box = el("dialog", { className, "aria-label": title });
    const close = (value = null) => { result = value; box.close(); };
    box.append(el("div", { className: "dialog-head" }, el("h2", {}, title), button("", () => close(), { kind: "ghost", icon: "x", label: "Close" })), ...[build(close)].flat());
    let pressed = null;
    box.onpointerdown = (event) => { pressed = event.target; };
    box.onclick = (event) => { if (event.target === box && pressed === box) close(); };
    box.onclose = () => {
      if (box.contains($("toasts"))) document.body.append($("toasts"));
      box.remove();
      resolve(result);
    };
    document.body.append(box);
    box.showModal();
    box.querySelector("[autofocus]")?.focus();
  });
}

export const ask = (title, text, yes) => dialog(title, (close) => [el("p", { className: "soft" }, text),
  el("div", { className: "row end" }, button("Cancel", () => close(false)), button(yes, () => close(true), { kind: "danger", autofocus: true }))], "small");

export function menu(label, items) {
  const list = el("div", { className: "menu", role: "menu", hidden: true });
  const shut = () => { list.hidden = true; opener.setAttribute("aria-expanded", "false"); removeEventListener("pointerdown", outside, true); };
  const outside = (event) => { if (!wrap.contains(event.target)) shut(); };
  const opener = button("", () => {
    if (!list.hidden) { shut(); return; }
    list.hidden = false;
    opener.setAttribute("aria-expanded", "true");
    addEventListener("pointerdown", outside, true);
    list.querySelector("button")?.focus();
  }, { kind: "ghost", icon: "ellipsis", label, "aria-haspopup": "menu", "aria-expanded": "false" });
  for (const [text, name, onclick, kind] of items.filter(Boolean)) {
    list.append(el("button", { type: "button", role: "menuitem", className: kind || "", onclick: () => { shut(); onclick(); } }, icon(name), text));
  }
  const wrap = el("div", { className: "menu-wrap", onkeydown: (event) => {
    if (list.hidden) return;
    const all = [...list.children], at = all.indexOf(document.activeElement);
    if (event.key === "Escape") { shut(); opener.focus(); }
    else if (event.key === "ArrowDown") all[(at + 1) % all.length].focus();
    else if (event.key === "ArrowUp") all.at(at - 1).focus();
    else return;
    event.preventDefault();
  } }, opener, list);
  return wrap;
}

// The bar that appears at the bottom while something on the page is not saved.
export function saveBar(watched, changed, save, reset) {
  const bar = el("div", { className: "save-bar", inert: true },
    el("p", {}, "Unsaved changes"), button("Discard", () => { reset(); update(); }, { kind: "ghost" }),
    button("Save", () => submit(), { kind: "primary", title: "Ctrl+S" }));
  const update = () => { const on = changed(); bar.classList.toggle("on", on); bar.inert = !on; };
  const submit = async () => { if (changed()) await save(); update(); };
  watched.addEventListener("input", update);
  watched.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") { event.preventDefault(); submit(); }
  });
  return { bar, update };
}

const REASONS = {
  busy: "Busy", "daily quota": "Free quota used up", "no credit": "No credit left", rejected: "Key rejected",
  down: "Provider has a problem", off: "Paid use is off", limit: "Spending limit reached",
};
export const restText = (rest) => REASONS[rest.reason] + (rest.until ? `, ${rest.reason === "daily quota" ? "back" : "next try"} ${when(rest.until)}` : "");
export const restKind = (rest) => !rest ? "good" : ["rejected", "no credit"].includes(rest.reason) ? "bad" : ["off", "limit"].includes(rest.reason) ? "idle" : "warn";
export const state = (kind, ...text) => el("span", { className: `state ${kind}` }, text);

/* --------------------------------------------------------- faces and masks */
const COLORS = ["#8a2f4b", "#2f5d8a", "#3d7050", "#a05a1c", "#6a4a94", "#19707a", "#a33a2a", "#5f6528", "#8f3f86", "#3f51a3", "#7a4a35"];
function hash(text) {
  let h = 2166136261;
  for (const c of text) h = Math.imul(h ^ c.codePointAt(0), 16777619) >>> 0;
  return h;
}
const pick = (list, h, shift) => list[(h >>> shift) % list.length];
export const maskColor = (name) => pick(COLORS, hash(name), 21);

// A mask for every personality, always the same for the same name.
export function mask(name, size = 32) {
  const h = hash(name);
  const face = pick(["M4 4h24v11c0 8-5.500 13-12 13S4 23 4 15z", "M16 3c8 0 12 5 12 12 0 8-5 14-12 14S4 23 4 15C4 8 8 3 16 3z",
    "M5 6c7-3.500 15-3.500 22 0 1 12-3 19-11 23C8 25 4 18 5 6z", "M16 3l12 7v9c0 5-6 10-12 10S4 24 4 19v-9z"], h, 3);
  const eyes = pick([["M8.500 14c1.300-2 3.700-2 5 0M18.500 14c1.300-2 3.700-2 5 0", 0], ["M9 12.500l4.500 1.800M23 12.500l-4.500 1.800", 0],
    ["M11 13.200v.1M21 13.200v.1", 1], ["M8.500 13h5M18.500 13h5", 0]], h, 9);
  const mouth = pick(["M10.500 19.500c2.500 4 8.500 4 11 0", "M10.500 18.500h11c0 6.500-11 6.500-11 0z", "M11.500 21h9", "M11 20c3 2.500 7 2 10-1.500",
    "M14.500 21a1.500 1.800 0 1 0 3 0 1.500 1.800 0 1 0-3 0"], h, 15);
  const stroke = { stroke: "#fff", "stroke-linecap": "round", fill: "none" };
  return svg("svg", { class: "mask", viewBox: "0 0 32 32", width: size, height: size, "aria-hidden": "true" },
    svg("path", { d: face, fill: maskColor(name) }), svg("path", { d: face, class: "half" }),
    svg("path", { d: eyes[0], "stroke-width": eyes[1] ? 3.4 : 2, ...stroke }),
    svg("path", { d: mouth, "stroke-width": 2, ...stroke }));
}

export function face(name) {
  const letter = [...name].find((c) => /[\p{L}\p{N}]/u.test(c)) || "?";
  return el("span", { className: "face", "aria-hidden": "true", vars: { "--hue": pick(COLORS, hash(name), 5) } }, letter.toUpperCase());
}

/* ------------------------------------------------------------ written text */
const INLINE = /`([^`\n]+)`|\*\*(.+?)\*\*|(?<![\w*])[*_](\S(?:[^*_\n]*\S)?)[*_](?![\w*])|~~(.+?)~~|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>]+[^\s<>.,;:!?)"'])/g;
function inline(text) {
  const out = [];
  let at = 0;
  for (const m of text.matchAll(INLINE)) {
    out.push(text.slice(at, m.index));
    at = m.index + m[0].length;
    if (m[1]) out.push(el("code", {}, m[1]));
    else if (m[2]) out.push(el("strong", {}, inline(m[2])));
    else if (m[3]) out.push(el("em", {}, inline(m[3])));
    else if (m[4]) out.push(el("s", {}, inline(m[4])));
    else out.push(el("a", { href: m[6] || m[7], target: "_blank", rel: "noopener noreferrer" }, m[5] || m[7]));
  }
  out.push(text.slice(at));
  return out;
}

// The part of Markdown that Discord shows, built from elements.
export function written(text) {
  const root = el("div", { className: "written" });
  text.split(/```/).forEach((part, i) => {
    if (i % 2) { root.append(el("pre", {}, el("code", {}, part.replace(/^[\w+-]*\n/, "").trimEnd()))); return; }
    for (const block of part.split(/\n{2,}/)) {
      let list = null, lines = [];
      const flush = () => {
        if (lines.length) root.append(el("p", {}, lines.flatMap((l, n) => n ? [el("br"), ...inline(l)] : inline(l))));
        lines = [];
      };
      for (const line of block.replace(/^\n+|\n+$/g, "").split("\n")) {
        const item = line.match(/^\s*(?:[-*]|(\d+)[.)])\s+(.*)/), title = line.match(/^#{1,4}\s+(.*)/), quote = line.match(/^>\s?(.*)/);
        if (item) {
          const tag = item[1] ? "ol" : "ul";
          if (list?.localName !== tag) { flush(); list = el(tag, item[1] ? { start: Number(item[1]) } : {}); root.append(list); }
          list.append(el("li", {}, inline(item[2])));
          continue;
        }
        if (list && /^\s{2,}\S/.test(line)) { list.lastChild.append(" ", ...inline(line.trim()).filter(real)); continue; }
        list = null;
        if (title) { flush(); root.append(el("h3", {}, inline(title[1]))); }
        else if (quote) { flush(); root.append(el("blockquote", {}, inline(quote[1]))); }
        else if (line.trim()) lines.push(line);
      }
      flush();
    }
  });
  return root;
}

export function highlight(text, search) {
  if (!search) return [text];
  const at = text.toLowerCase().indexOf(search.toLowerCase());
  if (at < 0) return [text];
  const from = at > 40 ? at - 25 : 0;
  return [from ? "…" : "", text.slice(from, at), el("mark", {}, text.slice(at, at + search.length)), text.slice(at + search.length)];
}

export async function copy(text) {
  try { await navigator.clipboard.writeText(text); say("Copied."); } catch { say("The browser did not allow copying.", true); }
}

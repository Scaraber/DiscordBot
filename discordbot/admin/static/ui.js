// Building blocks. Everything from the server is set as text, never as HTML: the
// app shows what other people wrote.
export const $ = (id) => document.getElementById(id);

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (name in node && name !== "list" && name !== "form") node[name] = value;
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

export function svg(tag, props = {}, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(props)) node.setAttribute(name, value);
  node.append(...children);
  return node;
}

let hide;
export function say(text, bad = false) {
  const toast = $("toast");
  toast.textContent = text;
  toast.className = bad ? "on bad" : "on";
  clearTimeout(hide);
  hide = setTimeout(() => { toast.className = ""; }, bad ? Math.max(7000, text.length * 80) : 3000);
}

export function ask(title, text, yes) {
  $("ask-title").textContent = title;
  $("ask-text").textContent = text;
  $("ask-yes").textContent = yes;
  const dialog = $("ask");
  dialog.returnValue = "no";
  dialog.showModal();
  return new Promise((resolve) => dialog.addEventListener("close", () => resolve(dialog.returnValue === "yes"), { once: true }));
}

export const money = (usd) => "$" + (usd === 0 || usd >= 0.1 ? usd.toFixed(2) : usd.toFixed(4));
export const count = (n) => Math.round(n).toLocaleString("en-US");
export const plural = (n, one, many = one + "s") => `${count(n)} ${n === 1 ? one : many}`;
export const nice = (name) => name.replace(/[_-]+/g, " ").replace(/(^| )\S/g, (c) => c.toUpperCase());
export const shortModel = (model) => { const s = model.split("/").pop(); return s === "free" ? "any free model" : s; };

export function when(ts) {
  const date = new Date(ts * 1000), now = new Date();
  const time = date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  if (date.toDateString() === now.toDateString()) return time;
  const days = Math.abs(date - now) / 86400000;
  return date.toLocaleDateString([], days < 6 ? { weekday: "short" } : { day: "numeric", month: "short" }) + ", " + time;
}

export function button(text, onclick, kind = "quiet", label) {
  return el("button", { type: "button", className: kind, onclick, "aria-label": label }, text);
}

export function toggle(text, checked, onchange, label) {
  const input = el("input", { type: "checkbox", role: "switch", checked, "aria-label": label });
  if (onchange) input.onchange = () => onchange(input.checked, input);
  return el("label", { className: "switch" }, input, text);
}

export function table(heads, rows) {
  const line = (tag, cells) => el("tr", {}, cells.map((c, i) => el(tag, { className: heads[i][1] || "" }, c)));
  return el("div", { className: "table" }, el("table", {},
    el("thead", {}, line("th", heads.map((h) => h[0]))), el("tbody", {}, rows.map((r) => line("td", r)))));
}

const REASONS = {
  busy: "Busy", "daily quota": "Free quota used up", "no credit": "Account has no credit", rejected: "Key rejected",
  down: "Provider has a problem", off: "Paid use is off", limit: "Spending limit reached",
};
export function restText(rest) {
  return REASONS[rest.reason] + (rest.until ? `, tries again ${when(rest.until)}` : "");
}

// A mask for every personality, always the same for the same name.
const COLORS = ["#8a2f4b", "#2f5d8a", "#3d7050", "#a05a1c", "#6a4a94", "#19707a", "#9a3b2b", "#5a6030"];
export function mask(name, size = 32) {
  let h = 2166136261;
  for (const c of name) h = Math.imul(h ^ c.codePointAt(0), 16777619) >>> 0;
  const pick = (list, shift) => list[(h >>> shift) % list.length];
  const face = pick(["M4 4h24v11c0 8-5.500 13-12 13S4 23 4 15z", "M16 3c8 0 12 5 12 12 0 8-5 14-12 14S4 23 4 15C4 8 8 3 16 3z",
    "M5 6c7-3.500 15-3.500 22 0 1 12-3 19-11 23C8 25 4 18 5 6z", "M16 3l12 7v9c0 5-6 10-12 10S4 24 4 19v-9z"], 3);
  const eyes = pick([["M8.500 14c1.300-2 3.700-2 5 0M18.500 14c1.300-2 3.700-2 5 0", 0], ["M9 12.500l4.500 1.800M23 12.500l-4.500 1.800", 0],
    ["M11 13.200v.1M21 13.200v.1", 1], ["M8.500 13h5M18.500 13h5", 0]], 9);
  const mouth = pick(["M10.500 19.500c2.500 4 8.500 4 11 0", "M11 22.500c2.500-3 7.500-3 10 0", "M11.500 21h9", "M11 20c3 2.500 7 2 10-1.500",
    "M14.500 21a1.500 1.800 0 1 0 3 0 1.500 1.800 0 1 0-3 0"], 15);
  const stroke = { stroke: "#fff", "stroke-linecap": "round", fill: "none" };
  return svg("svg", { class: "mask", viewBox: "0 0 32 32", width: size, height: size, "aria-hidden": "true" },
    svg("path", { d: face, fill: pick(COLORS, 21) }),
    svg("path", { d: eyes[0], "stroke-width": eyes[1] ? 3.4 : 2, ...stroke }),
    svg("path", { d: mouth, "stroke-width": 2, ...stroke }));
}

export function barChart(days) {
  const narrow = innerWidth < 640, every = narrow ? 4 : 3;
  const width = narrow ? 360 : 800, height = 176, left = 30, bottom = 24, top = 8;
  const most = Math.max(...days.map((d) => d.messages));
  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000].find((s) => most <= s * 4) || Math.ceil(most / 4);
  const max = Math.max(step * Math.ceil(most / step), step * 2);
  const y = (v) => top + (height - top - bottom) * (1 - v / max);
  const slot = (width - left) / days.length, bar = Math.min(24, slot * .6);
  const label = (d, long) => new Date(d.day + "T12:00").toLocaleDateString([], long ? { weekday: "long", day: "numeric", month: "long" } : { day: "numeric", month: "short" });
  const tip = el("div", { className: "tip", hidden: true });
  const art = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": `Messages per day, last ${days.length} days` });
  for (let v = 0; v <= max; v += step) {
    const text = svg("text", { x: left - 8, y: y(v) + 4, "text-anchor": "end" });
    text.textContent = count(v);
    art.append(svg("line", { class: "grid", x1: left, x2: width, y1: y(v), y2: y(v) }), text);
  }
  days.forEach((d, i) => {
    const x = left + slot * i + (slot - bar) / 2, h = y(0) - y(d.messages), r = Math.min(4, h);
    if (h) art.append(svg("path", { class: "bar", d: `M${x} ${y(0)}v${-(h - r)}q0 ${-r} ${r} ${-r}h${bar - 2 * r}q${r} 0 ${r} ${r}v${h - r}z` }));
    if (i % every === (days.length - 1) % every) {
      const text = svg("text", { x: x + bar / 2, y: height - 4, "text-anchor": "middle" });
      text.textContent = label(d);
      art.append(text);
    }
    const hit = svg("rect", { class: "hit", x: left + slot * i, y: top, width: slot, height: height - top - bottom });
    hit.addEventListener("pointerenter", () => {
      tip.textContent = `${label(d, true)}: ${plural(d.messages, "message")}`;
      tip.hidden = false;
      const box = art.getBoundingClientRect(), half = tip.offsetWidth / 2;
      tip.style.left = `${Math.min(box.width - half, Math.max(half, (left + slot * (i + .5)) / width * box.width))}px`;
      tip.style.top = `${y(d.messages) / height * box.height - 6}px`;
    });
    hit.addEventListener("pointerleave", () => { tip.hidden = true; });
    art.append(hit);
  });
  return el("div", { className: "stack" }, el("div", { className: "chart" }, art, tip),
    el("details", { className: "small" }, el("summary", {}, "Show as table"),
      table([["Day"], ["Messages", "num"]], days.map((d) => [label(d, true), count(d.messages)]))));
}

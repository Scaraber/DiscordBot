// Bars per day, one or two series stacked. A tooltip on hover, and a table for everyone else.
import { count, el, svg, table } from "./ui.js";

const long = { weekday: "long", day: "numeric", month: "long" }, short = { day: "numeric", month: "short" };
const label = (day, style) => new Date(day + "T12:00").toLocaleDateString([], style);

export function barChart(days, series, title) {
  const narrow = innerWidth < 700, width = narrow ? 350 : 680, height = 200, left = 28, bottom = 26, top = 8;
  const total = (d) => series.reduce((sum, s) => sum + d[s.key], 0);
  const most = Math.max(...days.map(total));
  if (!most) return el("p", { className: "soft" }, "Nothing to show yet.");
  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000].find((s) => most <= s * 4) || Math.ceil(most / 4);
  const max = Math.max(step * Math.ceil(most / step), step * 2);
  const y = (v) => top + (height - top - bottom) * (1 - v / max);
  const slot = (width - left) / days.length, bar = Math.min(26, slot * .62);
  const every = Math.ceil(days.length / (narrow ? 4 : 6));
  const tip = el("div", { className: "tip", hidden: true });
  const art = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": title });
  for (let v = 0; v <= max; v += step) {
    const text = svg("text", { x: left - 8, y: y(v) + 4, "text-anchor": "end" });
    text.textContent = count(v);
    art.append(svg("line", { class: v ? "grid" : "grid base", x1: left, x2: width, y1: y(v), y2: y(v) }), text);
  }
  days.forEach((d, i) => {
    const x = left + slot * i + (slot - bar) / 2, group = svg("g", { class: "day" });
    group.append(svg("rect", { class: "hit", x: left + slot * i, y: top, width: slot, height: height - top - bottom, rx: 6 }));
    let base = 0;
    const shown = series.filter((s) => d[s.key]);
    shown.forEach((s, n) => {
      const from = y(base) - (n ? 2 : 0), h = Math.max(1, from - y(base + d[s.key])), r = n === shown.length - 1 ? Math.min(4, h) : 0;
      group.append(svg("path", { class: `bar ${s.kind || ""}`, d: `M${x} ${from}v${-(h - r)}q0 ${-r} ${r} ${-r}h${bar - 2 * r}q${r} 0 ${r} ${r}v${h - r}z` }));
      base += d[s.key];
    });
    if (i % every === (days.length - 1) % every) {
      const text = svg("text", { x: x + bar / 2, y: height - 5, "text-anchor": i === days.length - 1 && slot < 40 ? "end" : "middle" });
      if (i === days.length - 1 && slot < 40) text.setAttribute("x", width);
      text.textContent = label(d.day, short);
      art.append(text);
    }
    group.addEventListener("pointerenter", () => {
      tip.replaceChildren(el("strong", {}, label(d.day, long)), ...series.map((s) => el("span", {}, s.text(d))));
      tip.hidden = false;
      const box = art.getBoundingClientRect(), half = tip.offsetWidth / 2;
      tip.style.left = `${Math.min(box.width - half, Math.max(half, (left + slot * (i + .5)) / width * box.width))}px`;
      tip.style.top = `${y(total(d)) / height * box.height - 8}px`;
    });
    group.addEventListener("pointerleave", () => { tip.hidden = true; });
    art.append(group);
  });
  return el("div", { className: "chart" }, series.length > 1 && el("div", { className: "legend" }, series.map((s) => el("span", { className: s.kind || "" }, s.name))),
    el("div", { className: "plot" }, art, tip),
    el("details", {}, el("summary", {}, "Show as a table"), table([["Day"], ...series.map((s) => [s.name, "num"])], days.map((d) => [label(d.day, long), ...series.map((s) => count(d[s.key]))]))));
}

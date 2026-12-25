// What may be used up: money, and each person's messages.
import { barChart } from "./charts.js";
import { call, run, shell, unsaved } from "./core.js";
import { ask, button, count, el, empty, face, field, mask, meter, money, notice, page, saveBar, section, segmented, shortModel, table, toggle, when } from "./ui.js";

const presets = (options, pick) => el("div", { className: "row chips" }, options.map(([text, values]) => button(text, () => pick(values), { kind: "chip" })));
function numbers(inputs, start, save) {
  let saved = false;
  const changed = () => !saved && Object.entries(inputs).some(([key, input]) => input.valueAsNumber !== start[key]);
  unsaved.check = changed;
  const box = el("div", { className: "stack" });
  const { bar, update } = saveBar(box, changed, async () => {
    if (await save(Object.fromEntries(Object.entries(inputs).map(([key, input]) => [key, input.valueAsNumber])))) { saved = true; shell.refresh(); }
  }, () => set(start));
  const set = (values) => { for (const [key, value] of Object.entries(values)) if (inputs[key]) inputs[key].value = value; update(); };
  return { box, bar, set };
}

/* ---------------------------------------------------------------- spending */
let range = "month";
function drawSpending(s) {
  const dollars = (value, max) => el("input", { type: "number", min: 0, max, step: "0.01", value });
  const inputs = { daily: dollars(s.daily, 1000), monthly: dollars(s.monthly, 10000) };
  const { box, bar, set } = numbers(inputs, s, (values) => run("spending/save", values, "Limits saved."));
  box.append(presets([["Never pay", { daily: 0 }], ["Careful, $0.10 a day", { daily: 0.1, monthly: 2 }], ["Relaxed, $0.50 a day", { daily: 0.5, monthly: 10 }]], set),
    el("div", { className: "fields" }, field("Most per day, in $", inputs.daily), field("Most per month, in $", inputs.monthly)));
  const amount = (title, used, limit) => el("div", {}, el("p", { className: "soft" }, title), el("p", { className: "figure" }, money(used), el("span", { className: "soft" }, limit ? ` of ${money(limit)}` : " and paid use is off")), meter(used, limit, `${title}: ${money(used)} of ${money(limit)}`));

  const list = el("div", { className: "stack" });
  const fill = () => {
    const rows = s.usage[range], sum = (free) => rows.filter((r) => r.free === free).reduce((a, r) => a + r.list_usd, 0);
    list.replaceChildren(...(rows.length ? [el("p", {}, `You paid ${money(sum(false))}. The free answers would have cost ${money(sum(true))} at normal prices.`),
      table([["Model"], ["Answers", "num"], ["Failed", "num"], ["Tokens in", "num"], ["Tokens out", "num"], ["Cost", "num"]], rows.map((r) => [
        el("span", {}, el("strong", {}, shortModel(r.model)), " ", el("span", { className: "soft small" }, r.title)), count(r.calls), r.failed ? count(r.failed) : "", count(r.tokens_in), count(r.tokens_out), r.free ? "Free" : money(r.list_usd)]))] :
      [el("p", { className: "soft" }, "No answers yet.")]));
  };
  fill();
  return page("Spending", "Paid models stop when either limit is reached. Free ones keep answering.", null,
    s.free_only && notice("info", "The key list in use allows only free models, so nothing is spent whatever the limits say.", el("a", { href: "#/keys", className: "button" }, "Open keys")),
    el("div", { className: "panel pair" }, amount("Today", s.today, s.daily), amount("This month", s.month, s.monthly)),
    section("Limits", null, box, bar, el("p", { className: "soft small" }, "An answer that is already being written when a limit is reached is finished. The bot can't see whether a key you added under Free has billing turned on, so set a limit at the provider too.")),
    section("Answers per day", el("span", { className: "soft small" }, "Last 30 days"), barChart(s.days, [
      { key: "free", name: "Free", text: (d) => `${count(d.free)} free` }, { key: "paid", name: "Paid", kind: "second", text: (d) => `${count(d.paid)} paid, ${money(d.usd)}` }], "Answers per day, last 30 days")),
    section("By model", segmented("Time", [["today", "Today"], ["month", "30 days"]], range, (value) => { range = value; fill(); }), list));
}
export const spending = { load: () => call("spending"), draw: drawSpending };

/* ------------------------------------------------------------------ people */
function drawPeople(s) {
  const number = (value, more) => el("input", { type: "number", min: 1, step: 1, value, ...more });
  const inputs = { messages: number(s.messages), window_hours: number(s.window_hours, { max: 168, step: "any" }), weekly_messages: number(s.weekly_messages) };
  const save = (values, enabled) => run("people/save", { ...values, enabled }, enabled ? "Limits saved." : "Limits are off.");
  const { box, bar, set } = numbers(inputs, s, (values) => save(values, s.enabled));
  box.append(presets([["Strict", { messages: 10, window_hours: 5, weekly_messages: 50 }], ["Fair", { messages: 30, window_hours: 5, weekly_messages: 200 }], ["Generous", { messages: 80, window_hours: 5, weekly_messages: 600 }]], set),
    el("div", { className: "fields" }, field("Messages", inputs.messages), field("Every how many hours", inputs.window_hours), field("Messages per week", inputs.weekly_messages)));
  const usage = (title, w) => el("div", {}, el("p", { className: "row between small" }, el("span", {}, title), el("span", { className: "soft" }, `${count(w.used)} of ${count(w.limit)}`)),
    meter(w.used, w.limit, `${title}: ${count(w.used)} of ${count(w.limit)}`), el("p", { className: "soft small" }, w.used ? `Refills ${when(w.ends)}` : "Full"));
  return page("People", "A fair share for everyone. Whoever runs out is told when they can write again, and that reply costs you nothing.", null,
    section("Limits per person", toggle(s.enabled, async (on, input) => { if (await save(s, on)) shell.refresh(); else input.checked = !on; }, "Limit how much each person can write"),
      s.enabled ? [box, bar, el("p", { className: "soft small" }, "A heavy message, such as one in a long chat or with a web search, counts as up to 10. The time starts with someone's first message.")] :
        el("p", { className: "soft" }, "Off. Everyone can write as much as they like.")),
    section("This week", s.list.length > 0 && button("Reset everyone", async () => {
      if (await ask("Reset everyone?", "Everybody gets their full share back right away.", "Reset everyone") && await run("people/reset", { everyone: true }, "Everyone has their full share again.")) shell.refresh();
    }, { icon: "rotate-ccw" }), s.list.length ? el("div", { className: "persons" }, s.list.map((p) => el("div", {}, face(p.name),
      el("strong", { className: "clip" }, p.name), usage("Now", p.windows[0]), usage("Week", p.windows[1]),
      button("", async () => { if (await run("people/reset", { id: p.id }, `${p.name} can write again.`)) shell.refresh(); }, { kind: "ghost", icon: "rotate-ccw", label: `Reset ${p.name}` })))) :
      empty("Nobody yet", "Whoever writes to the bot shows up here with what they have used.", null, mask("audience", 72))));
}
export const people = { load: () => call("people"), draw: drawPeople };

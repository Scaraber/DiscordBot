import { chatRow } from "./chats.js";
import { barChart } from "./charts.js";
import { call, link } from "./core.js";
import { el, icon, mask, meter, money, nice, notice, plural, restKind, restText, section, shortModel, state } from "./ui.js";

const open = (text, view) => el("a", { href: `#/${view}`, className: "button" }, text);

function setup(s) {
  const running = Boolean(s.status.seen);
  const steps = [
    [s.discord_token, "Add your Discord token", "It lets the bot sign in. It is checked with Discord right away.", open("Add token", "keys")],
    [s.order.length > 0, "Add a free AI key", "Google or Groq is enough to start.", open("Add key", "keys")],
    [running, "Start the bot", ["Type ", el("code", {}, "run --discord"), " in the bot's folder."], null],
  ];
  if (steps.every(([done]) => done)) return null;
  const next = steps.findIndex(([done]) => !done);
  return el("section", { className: "panel setup" }, el("h2", {}, "Before the first show"),
    el("ol", {}, steps.map(([done, title, text, action], i) => el("li", { className: done ? "done" : i === next ? "next" : "" },
      el("span", { className: "tick" }, done ? icon("check") : String(i + 1)), el("div", {}, el("strong", {}, title), !done && el("p", { className: "soft" }, text)), i === next && action))));
}

function draw(s) {
  const today = s.days.at(-1).messages, name = s.status.name || "Your bot", running = Boolean(s.status.seen);
  const first = !running && s.recent.length === 0;
  const doing = !s.keeps_chats ? "Chat history is off, so messages are not counted." : today ?
    `${plural(today, "message")} answered today${s.today.spent ? ` for ${money(s.today.spent)}` : ", all for free"}.` : "Nobody has written yet today.";
  const steps = first || !s.discord_token || !s.order.length ? setup(s) : null;
  return el("div", { className: "page wide" },
    el("header", { className: "greeting" }, el("a", { href: link("personalities", s.persona), title: `Edit ${nice(s.persona)}` }, mask(s.persona, 84)),
      el("div", {}, el("h1", {}, running ? `${name} is on stage` : first ? "Welcome backstage" : `${name} is resting`),
        el("p", { className: "soft" }, running || !first ? doing : "Three steps and your bot can go on."))),
    s.problem && notice("bad", s.problem, open("Open keys", "keys")),
    steps,
    s.pending_skills.length > 0 && notice("info", `${plural(s.pending_skills.length, "skill")} waiting for your approval.`, open("Review", "skills")),
    el("div", { className: "split" },
      el("div", { className: "stack-l" },
        section("Messages", el("span", { className: "soft small" }, "Last 14 days"),
          barChart(s.days, [{ key: "messages", name: "Messages", text: (d) => plural(d.messages, "message") }], "Messages per day, last 14 days")),
        section("Latest chats", s.recent.length > 0 && el("a", { href: "#/chats", className: "small" }, "All chats"),
          s.recent.length ? el("div", { className: "rows" }, s.recent.map((c) => chatRow(c))) :
            el("p", { className: "soft" }, "Chats show up here once someone writes to the bot."))),
      el("aside", { className: "panel stack-l" },
        el("section", {}, el("div", { className: "row between" }, el("h2", {}, "Spent today"), el("a", { href: "#/spending", className: "small" }, "Limits")),
          el("p", { className: "figure" }, money(s.today.spent), el("span", { className: "soft" }, s.today.limit ? ` of ${money(s.today.limit)}` : " and paid use is off")),
          meter(s.today.spent, s.today.limit, `${money(s.today.spent)} of ${money(s.today.limit)}`),
          s.today.saved > 0 && el("p", { className: "soft small" }, `Free models did work worth ${money(s.today.saved)}.`)),
        el("section", {}, el("h2", {}, "Who answers next"),
          s.order.length ? el("ol", { className: "lineup" }, s.order.map((o) => el("li", {},
            el("div", {}, el("strong", {}, shortModel(o.model)), el("span", { className: "soft small" }, `${o.title}${o.free ? "" : ", paid"}`)),
            state(restKind(o.resting), o.resting ? restText(o.resting) : "Ready")))) : el("p", { className: "soft" }, "No AI key yet."),
          s.order.length > 1 && el("p", { className: "soft small" }, "If one can't answer, the next takes over within the same message.")))));
}

export const overview = { live: true, load: ({ background }) => call("overview", {}, background), draw };

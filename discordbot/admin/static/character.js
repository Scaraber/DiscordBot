// What the bot is: personalities, the prompt around them, and learned skills.
import { call, go, link, run, shell, unsaved } from "./core.js";
import { ask, button, copy, count, dialog, el, empty, field, icon, mask, maskColor, menu, nice, notice, page, plural, saveBar, section, written } from "./ui.js";

const tokens = (text) => Math.round(text.length / 4);
const autosize = (area) => { area.style.height = "auto"; area.style.height = `${area.scrollHeight + 2}px`; };
function script(props) {
  const area = el("textarea", { ...props, className: "script" });
  area.addEventListener("input", () => { const top = scrollY; autosize(area); scrollTo(0, top); });
  new ResizeObserver(([entry]) => { if (entry.contentRect.width) autosize(area); }).observe(area);
  return area;
}
const stage = (name, size) => el("div", { className: "stage", vars: { "--spot": maskColor(name) } }, mask(name, size));

/* ----------------------------------------------------------- personalities */
const cast = (s) => page("Personalities", "The characters your bot can play. Anyone can switch with /persona in Discord.",
  el("a", { href: "#/personalities/+new", className: "button primary" }, icon("plus"), "New personality"),
  el("ul", { className: "cast" }, s.personas.map((p) => el("li", {}, el("a", { href: link("personalities", p.name) }, stage(p.name, 88),
    el("div", {}, el("h2", {}, nice(p.name), p.name === s.default && el("span", { className: "tag" }, "Default")),
      el("p", { className: "soft" }, p.description || p.start), p.answers > 0 && el("p", { className: "soft small" }, plural(p.answers, "answer")))))),
    el("li", {}, el("a", { href: "#/personalities/+new", className: "new" }, el("span", { className: "face channel" }, icon("plus")), el("p", {}, "Write a new character")))));

let copied = null;            // text for the editor when a personality is duplicated
function editor(p, isNew) {
  const start = { name: p.name, description: p.description, prompt: p.prompt };
  const name = el("input", { maxLength: 60, value: isNew && copied ? "" : p.name, placeholder: "Grumpy wizard", autocomplete: "off" });
  const description = el("input", { maxLength: 300, value: p.description, placeholder: "One line, shown when choosing" });
  const prompt = script({ maxLength: 20000, value: p.prompt, placeholder: "You are a retired wizard who finds everything after the year 1300 disappointing. You sigh a lot, but you always help in the end." });
  const shown = el("div"), size = el("p", { className: "soft small" });
  const update = () => {
    const who = isNew ? name.value.trim().toLowerCase().replace(/[^a-z0-9_-]/g, "-") : p.name;
    shown.replaceChildren(stage(who || "somebody new", 112));
    size.textContent = prompt.value ? `About ${count(tokens(prompt.value))} tokens, sent with every message.` : "Every name gets its own mask.";
  };
  name.addEventListener("input", update);
  prompt.addEventListener("input", update);
  update();

  let saved = false;
  const changed = () => !saved && ((isNew && name.value !== start.name) || description.value !== start.description || prompt.value !== start.prompt);
  const save = async () => {
    const done = await run("personas/save", { name: isNew ? name.value : p.name, description: description.value, prompt: prompt.value, new: isNew },
      isNew ? "Created." : "Saved. The bot uses it from the next message.");
    if (!done) return;
    saved = true;
    copied = null;
    if (isNew) go(link("personalities", done.name).slice(1)); else shell.refresh();
  };
  const form = el("div", { className: "stack" }, isNew && field("Name", name), field("Description", description), field("How it talks and behaves", prompt));
  const { bar, update: check } = saveBar(form, changed, save, () => { description.value = start.description; prompt.value = start.prompt; name.value = start.name; autosize(prompt); update(); });
  unsaved.check = changed;

  const look = (v) => dialog(`Version ${v.number}`, (close) => [el("div", { className: "reading" }, written(v.prompt)),
    el("div", { className: "row end" }, button("Close", () => close()), button("Put this in the editor", () => {
      prompt.value = v.prompt; description.value = v.description; autosize(prompt); update(); check(); close();
    }, { kind: "primary", icon: "rotate-ccw" }))]);
  return el("div", { className: "page wide" },
    el("a", { className: "crumb", href: "#/personalities" }, icon("arrow-left"), "Personalities"),
    el("header", { className: "head" }, el("h1", {}, isNew ? "New personality" : nice(p.name), p.default && el("span", { className: "tag" }, "Default")),
      !isNew && el("div", { className: "row" }, !p.default && button("Make default", async () => {
        if (await run("personas/default", { name: p.name }, `${nice(p.name)} is the default now.`)) shell.refresh();
      }, { icon: "star" }), menu("More", [
        ["Duplicate", "copy", () => { copied = { name: "", description: description.value, prompt: prompt.value, versions: [] }; go("/personalities/+new"); }],
        ["Show in the prompt", "scroll-text", () => go(link("prompt", p.name).slice(1))],
        !p.default && ["Remove", "trash-2", async () => {
          if (await ask(`Remove ${nice(p.name)}?`, "It disappears from the list. Its text stays in the bot's data folder.", "Remove") && await run("personas/remove", { name: p.name }, "Removed.")) { saved = true; go("/personalities"); }
        }, "danger-text"]]))),
    el("div", { className: "split editor" }, el("div", {}, form, bar),
      el("aside", { className: "stack" }, shown, size,
        p.versions.length > 0 && el("section", {}, el("h2", {}, "Earlier versions"), el("div", { className: "rows" },
          p.versions.map((v) => el("button", { type: "button", className: "line", onclick: () => look(v) }, icon("history"), el("span", { className: "clip" }, `Version ${v.number}`), el("span", { className: "soft small" }, `${count(tokens(v.prompt))} tokens`))))))));
}

export const personalities = {
  load: ({ arg }) => arg === "+new" ? copied || { name: "", description: "", prompt: "", versions: [] } : arg ? call("personas/open", { name: arg }) : call("personas"),
  draw: (data, arg) => arg ? editor(data, arg === "+new") : cast(data),
};

/* ------------------------------------------------------------------ prompt */
function promptPage(s) {
  const rules = el("textarea", { maxLength: 8000, rows: 4, value: s.house_rules, placeholder: "Always answer in English.\nNever talk about politics." });
  const length = el("input", { type: "number", min: 0, max: 20000, step: 1, value: s.max_reply_chars });
  let saved = false;
  const changed = () => !saved && (rules.value !== s.house_rules || length.valueAsNumber !== s.max_reply_chars);
  unsaved.check = changed;
  const form = el("div", { className: "stack" }, field("House rules", rules, "Added to every personality."), field("Longest reply, in characters", length, "0 means no limit."));
  const { bar } = saveBar(form, changed, async () => {
    if (await run("prompt/save", { name: s.name, house_rules: rules.value, max_reply_chars: length.valueAsNumber }, "Saved. The bot follows this from the next message.")) { saved = true; shell.refresh(); }
  }, () => { rules.value = s.house_rules; length.value = s.max_reply_chars; });
  const largest = Math.max(...s.parts.map((p) => p.text.length));
  return page("Prompt", `Everything the bot is told before it reads a message: about ${count(s.tokens)} tokens. Shorter is cheaper and faster.`,
    button("Copy all", () => copy(s.parts.map((p) => p.text).join("\n\n")), { icon: "copy" }),
    section("Your rules", null, form, bar),
    section("What the bot reads", el("select", { "aria-label": "Personality", className: "inline", onchange: (e) => go(link("prompt", e.target.value).slice(1)) },
      s.names.map((n) => el("option", { value: n, selected: n === s.name }, nice(n)))),
      el("div", { className: "parts" }, s.parts.map((p) => el("details", { name: "part" }, el("summary", {}, el("strong", {}, p.title),
        el("span", { className: "weight", vars: { "--share": `${p.text.length / largest * 100}%` } }), el("span", { className: "soft small num" }, `${count(tokens(p.text))} tokens`), icon("chevron-down")),
        el("div", { className: "reading" }, written(p.text)))))));
}
export const prompt = { load: ({ arg }) => call("prompt", arg ? { name: arg } : {}), draw: promptPage };

/* ------------------------------------------------------------------ skills */
const skillRows = (list, name) => el("div", { className: "rows" }, list.map((s) => el("a", { className: "line tall", href: link("skills", s.name) },
  el("span", { className: "face channel" }, icon(name)), el("span", {}, el("strong", {}, nice(s.name)), el("span", { className: "soft small" }, s.description)), icon("chevron-right"))));

function skillList(s) {
  const none = !s.pending.length && !s.live.length;
  return page("Skills", "Things the bot learned to do. It can't use a new one until you approve it.", null,
    none && empty("Nothing learned yet", "Ask the bot in Discord to learn something, for example to rate chess openings. It looks for a skill or writes one, and it waits here for your approval.", null, mask("skills", 72)),
    s.pending.length > 0 && section("Waiting for you", null, skillRows(s.pending, "sparkles")),
    s.live.length > 0 && section("In use", null, skillRows(s.live, "check")));
}

function skill(s) {
  const change = async (what, done) => { if (await run("skills/change", { name: s.name, change: what }, done)) go("/skills"); };
  return el("div", { className: "page" }, el("a", { className: "crumb", href: "#/skills" }, icon("arrow-left"), "Skills"),
    el("header", { className: "head" }, el("h1", {}, nice(s.name)), el("div", { className: "row" }, s.live ? button("Turn off", () => change("off", "Turned off. It waits for approval again.")) : [
      button("Delete", async () => { if (await ask(`Delete ${nice(s.name)}?`, "The skill is erased. This can't be undone.", "Delete")) await change("reject", "Deleted."); }, { icon: "trash-2" }),
      button("Approve", () => change("approve", "Approved. The bot can use it in a few seconds."), { kind: "primary", icon: "check" })])),
    !s.live && notice("info", "Read it before you approve it. The bot will do what it says."),
    el("div", { className: "panel reading" }, written(s.text.replace(/^---\s*\n[\s\S]*?\n---\s*\n/, ""))),
    s.files.length > 0 && section("Other files in this skill", null, el("ul", {}, s.files.map((f) => el("li", {}, el("code", {}, f))))));
}
export const skills = { load: ({ arg }) => arg ? call("skills/open", { name: arg }) : call("skills"), draw: (data, arg) => arg ? skill(data) : skillList(data) };

import { badge, call, render, run, watchChanges } from "./app.js";
import { ask, barChart, button, count, el, mask, money, nice, plural, restText, say, shortModel, table, toggle, when } from "./ui.js";

const page = (title, intro, ...parts) => el("div", { className: "view" },
  el("header", { className: "stack" }, el("h1", {}, title), intro && el("p", { className: "soft" }, intro)), ...parts);
const section = (title, ...parts) => el("section", {}, title && el("h2", {}, title), ...parts);
const go = (hash) => { location.hash = hash; };
const link = (view, id) => `#/${view}/${encodeURIComponent(id)}`;

// A form that turns its fields into JSON and calls the server.
function form(props, onsubmit, ...children) {
  return el("form", { ...props, onsubmit: async (event) => {
    event.preventDefault();
    const save = event.target.querySelector("button:not([type=button])");
    save.disabled = true;
    await onsubmit(event.target.elements);
    save.disabled = false;
  } }, ...children);
}

/* ---------------------------------------------------------------- overview */
async function overview({ background }) {
  const s = await call("overview", {}, background);
  const today = s.days.at(-1).messages, notices = [];
  const notice = (text, action, alarm) => notices.push(el("div", { className: "notice" + (alarm ? " alarm" : "") }, el("p", {}, text), action));
  const open = (text, view) => el("a", { href: `#/${view}` }, text);
  if (s.problem) notice(s.problem, open("Open keys", "keys"), true);
  if (!s.order.length) notice("The bot has no AI key yet, so it can't answer. A free Google or Groq key is enough to start.", open("Add a key", "keys"), true);
  if (!s.discord_token) notice("There is no Discord token yet, so the bot can't join your server.", open("Add the token", "keys"), true);
  if (s.pending_skills.length) notice(`${plural(s.pending_skills.length, "skill")} waiting for your approval.`, open("Review skills", "skills"));
  for (const w of s.warnings) notice(w.charAt(0).toUpperCase() + w.slice(1), open("Open spending", "spending"));

  const cost = s.today.spent ? `They cost ${money(s.today.spent)}.` : today ? "They cost nothing." : "";
  const lede = `${s.status.seen ? `${s.status.name || "The bot"} is on stage` : "The bot is not running"}. ` +
    (!s.keeps_chats ? "Chat history is off, so messages are not counted." : today ? `${plural(today, "message")} answered today. ${cost}` : "Nobody has written to it yet today.");
  return {
    status: s.status, live: true, pending: s.pending_skills.length,
    node: el("div", { className: "view" },
      el("h1", { className: "lede" }, lede), ...notices,
      section("Messages per day", barChart(s.days)),
      s.order.length > 0 && section("Who answers next",
        el("p", { className: "soft" }, "Free models first, then the cheapest paid one. If one can't answer, the next takes over within the same message."),
        el("ol", { className: "order" }, s.order.map((o) => el("li", { className: o.resting ? "resting" : "" },
          el("span", {}, `${shortModel(o.model)} `, el("span", { className: "soft" }, `${o.title}${o.free ? "" : ", paid"}`)),
          el("span", { className: "small" }, o.resting ? restText(o.resting) : [el("span", { className: "dot good" }), "Ready"]))))),
      section("Latest chats", s.recent.length ? el("ul", { className: "chat-list" }, s.recent.map(chatLink)) :
        el("p", { className: "soft" }, "Chats appear here once someone writes to the bot."))),
  };
}

/* ------------------------------------------------------------------- chats */
const chatLink = (c, current) => el("li", {}, el("a", { href: link("chats", c.id), "aria-current": current === c.id && "true" },
  el("span", { className: "top" }, el("strong", { className: "clip" }, c.title), el("span", { className: "soft small" }, when(c.ts))),
  el("span", { className: "soft small clip" }, `${c.user_name}: ${c.text}`)));

const turn = (m) => el("article", { className: "turn" },
  el("div", { className: "said" }, el("p", { className: "small soft" }, `${m.user_name}, ${when(m.ts)}`), el("p", { className: "words" }, m.text)),
  el("div", { className: "answer" }, mask(m.persona, 32), el("div", {}, el("p", { className: "small soft" }, nice(m.persona)),
    el("p", { className: "words" + (m.ok ? "" : " bad") }, m.reply || "(No text, only an action such as a reaction.)"))));

let search = "";
async function chats({ argument, background }) {
  const [list, opened] = await Promise.all([call("chats", { search }, background), argument ? call("chats/open", { id: argument }, background) : null]);
  const chat = list.chats.find((c) => c.id === argument);
  const items = el("ul", { className: "chat-list" });
  const fill = (rows) => items.replaceChildren(...(rows.length ? rows.map((c) => chatLink(c, argument)) :
    [el("li", { className: "empty" }, search ? "No chat contains that." : list.keep_days ? "Chats appear here once someone writes to the bot." : "Chat history is off.")]));
  fill(list.chats);
  let wait;
  const box = el("input", { type: "search", placeholder: "Search chats", value: search, "aria-label": "Search chats", oninput: () => {
    clearTimeout(wait);
    wait = setTimeout(async () => { search = box.value; const found = await run("chats", { search }); if (found) fill(found.chats); }, 250);
  } });
  const keep = form({ className: "stack" }, async (f) => { if (await run("chats/keep", { days: f.days.valueAsNumber }, "Saved.")) render(); },
    el("label", {}, "Delete chats after (days)", el("span", { className: "row" }, el("input", { name: "days", type: "number", min: 0, max: 3650, step: 1, required: true, value: list.keep_days }), el("button", { className: "quiet" }, "Save")),
      el("span", { className: "hint" }, "0 keeps no history. People can't see that you can read this, so tell your server.")));
  const everything = button("Delete all chats", async () => {
    if (await ask("Delete all chats?", "The whole history is erased. This can't be undone.", "Delete all") && await run("chats/delete", { everything: true }, "All chats deleted.")) { go("/chats"); render(); }
  }, "bare");
  const side = el("div", { className: "chat-side stack" }, el("h1", {}, "Chats"), box, items,
    el("details", { className: "small" }, el("summary", {}, "How long chats are kept"), el("div", { className: "stack" }, keep, list.chats.length > 0 && everything)));

  let talk = el("div", { className: "empty" }, list.chats.length ? "Choose a chat to read it." : "");
  if (opened) {
    const turns = el("div", { className: "talk" }, opened.messages.map(turn));
    const earlier = button("Show earlier messages", async () => {
      const more = await run("chats/open", { id: argument, before: Number(turns.dataset.first) });
      if (!more) return;
      turns.prepend(...more.messages.map(turn));
      if (more.messages.length) turns.dataset.first = more.messages[0].id;
      earlier.hidden = !more.more;
    });
    turns.dataset.first = opened.messages[0]?.id ?? 0;
    earlier.hidden = !opened.more;
    talk = el("div", { className: "talk" }, el("div", { className: "row between" },
      el("div", { className: "stack" }, el("a", { className: "back", href: "#/chats" }, "All chats"), el("h2", {}, chat?.title || "Chat")),
      button("Delete chat", async () => {
        if (await ask("Delete this chat?", "Its history is erased here. Discord keeps its own messages.", "Delete") && await run("chats/delete", { id: argument }, "Chat deleted.")) go("/chats");
      })), earlier, turns);
  }
  return {
    live: true,
    node: el("div", { className: "view wide" }, el("div", { className: "chats" + (opened ? " reading" : "") }, side, talk)),
    after: () => { if (opened && !background) scrollTo(0, document.body.scrollHeight); },
  };
}

/* ----------------------------------------------------------- personalities */
async function personalities({ argument }) {
  if (argument) return persona(argument);
  const s = await call("personas");
  return { node: page("Personalities", "The characters your bot can play. Anyone can switch between them in Discord with /persona.",
    el("ul", { className: "cast" },
      s.personas.map((p) => el("li", {}, el("a", { href: link("personalities", p.name) }, mask(p.name, 56),
        el("div", { className: "stack" }, el("h2", {}, nice(p.name)), el("p", { className: "soft small" }, p.description || p.start),
          p.name === s.default && el("p", { className: "small good" }, "Default"))))),
      el("li", {}, el("a", { href: "#/personalities/+new" }, mask("somebody new", 56),
        el("div", { className: "stack" }, el("h2", {}, "New personality"), el("p", { className: "soft small" }, "Write a character of your own.")))))) };
}

async function persona(name) {
  const isNew = name === "+new";
  const p = isNew ? { name: "", description: "", prompt: "", versions: [] } : await call("personas/open", { name });
  const fields = {
    name: el("input", { name: "name", required: true, maxLength: 60, value: p.name, placeholder: "grumpy-wizard" }),
    description: el("input", { name: "description", maxLength: 300, value: p.description, placeholder: "One line, shown when choosing" }),
    prompt: el("textarea", { name: "prompt", className: "script", required: true, maxLength: 20000, value: p.prompt,
      placeholder: "You are a retired wizard who finds everything after the year 1300 disappointing. You sigh a lot, but you always help in the end." }),
  };
  const face = el("span", {}, mask(p.name || "somebody new", 64));
  fields.name.oninput = () => face.replaceChildren(mask(fields.name.value || "somebody new", 64));
  let saved = false;
  watchChanges(() => !saved && Object.entries(fields).some(([key, field]) => field.value !== p[key]));
  const editor = form({ className: "stack" }, async (f) => {
    const done = await run("personas/save", { name: isNew ? f.name.value : name, description: f.description.value, prompt: f.prompt.value, new: isNew }, "Saved. The bot uses it from the next message.");
    if (!done) return;
    saved = true;
    if (isNew) go(link("personalities", done.name).slice(1)); else render();
  },
    isNew && el("label", {}, "Name", fields.name), el("label", {}, "Description", fields.description),
    el("label", {}, "How it talks and behaves", fields.prompt),
    el("div", { className: "row" }, el("button", {}, isNew ? "Create personality" : "Save changes"),
      !isNew && !p.default && button("Make default", async () => { if (await run("personas/default", { name }, `${nice(name)} is the default now.`)) { saved = true; render(); } }),
      !isNew && !p.default && button("Remove", async () => {
        if (await ask(`Remove ${nice(name)}?`, "It disappears from the list. Its text stays in the bot's data folder.", "Remove") && await run("personas/remove", { name }, "Removed.")) { saved = true; go("/personalities"); }
      }, "bare")));
  return { node: el("div", { className: "view" },
    el("header", { className: "row" }, face, el("div", {}, el("a", { className: "small", href: "#/personalities" }, "All personalities"),
      el("h1", {}, isNew ? "New personality" : nice(name)), p.default && el("p", { className: "small good" }, "Default: used until someone switches"))),
    editor,
    p.versions.length > 0 && section("Earlier versions", el("ul", { className: "lines" }, p.versions.map((v) => el("li", {}, el("details", {},
      el("summary", {}, `Version ${v.number}`), el("div", { className: "stack" }, el("p", { className: "words" }, v.prompt),
        el("div", {}, button("Put this text in the editor", () => { fields.prompt.value = v.prompt; fields.description.value = v.description; fields.prompt.focus(); say("Check it, then save."); })))))))) ) };
}

/* ------------------------------------------------------------------ prompt */
async function prompt({ argument }) {
  const s = await call("prompt", argument ? { name: argument } : {});
  const rules = el("textarea", { name: "house_rules", maxLength: 8000, value: s.house_rules, placeholder: "Always answer in English. Never talk about politics." });
  const length = el("input", { name: "max_reply_chars", type: "number", min: 0, max: 20000, step: 1, required: true, value: s.max_reply_chars });
  let saved = false;
  watchChanges(() => !saved && (rules.value !== s.house_rules || length.valueAsNumber !== s.max_reply_chars));
  return { node: page("Prompt", `Everything the bot is told before it reads a message, about ${count(s.tokens)} tokens. Shorter means cheaper and faster.`,
    section("Your rules", form({ className: "stack" }, async (f) => {
      if (await run("prompt/save", { name: s.name, house_rules: f.house_rules.value, max_reply_chars: f.max_reply_chars.valueAsNumber }, "Saved. The bot follows this from the next message.")) { saved = true; render(); }
    }, el("label", {}, "House rules, added to every personality", rules),
      el("label", {}, "Longest reply, in characters", length, el("span", { className: "hint" }, "0 means no limit.")),
      el("div", {}, el("button", {}, "Save rules")))),
    section("What the bot reads", el("label", {}, "As this personality", el("select", { onchange: (e) => go(link("prompt", e.target.value).slice(1)) },
      s.names.map((n) => el("option", { value: n, selected: n === s.name }, nice(n))))),
      el("div", {}, s.parts.map((p) => el("details", { className: "script-part", open: p.title === "Personality" }, el("summary", {}, p.title), el("pre", {}, p.text)))),
      el("a", { href: link("personalities", s.name) }, `Edit ${nice(s.name)}`))) };
}

/* ------------------------------------------------------------------ skills */
async function skills({ argument }) {
  if (argument) return skill(argument);
  const s = await call("skills");
  const list = (names) => el("ul", { className: "lines" }, names.map((n) => el("li", { className: "row between" }, el("a", { href: link("skills", n) }, n))));
  return { pending: s.pending.length, node: page("Skills", "Instructions the bot found or wrote to learn something new. It can't use one until you approve it.",
    section("Waiting for approval", s.pending.length ? list(s.pending) : el("p", { className: "soft" }, "Nothing is waiting. Ask the bot in Discord to learn something and it appears here.")),
    section("In use", s.live.length ? list(s.live) : el("p", { className: "soft" }, "No skills are in use yet."))) };
}

async function skill(name) {
  const s = await call("skills/open", { name });
  const change = async (what, done) => { const r = await run("skills/change", { name, change: what }, done); if (r) { badge(r.pending.length); go("/skills"); } };
  return { node: page(s.name, s.live ? "In use" : "Waiting for approval. Read it first: the bot will follow what it says.",
    el("div", { className: "row" }, s.live ? button("Turn off", () => change("off", "Turned off. It waits for approval again.")) : [
      button("Approve", () => change("approve", "Approved. The bot can use it in a few seconds."), ""),
      button("Delete", async () => { if (await ask(`Delete ${name}?`, "The skill is erased. This can't be undone.", "Delete")) change("reject", "Deleted."); })]),
    el("div", { className: "panel words" }, s.text),
    s.files.length > 0 && section("Other files in this skill", el("ul", {}, s.files.map((f) => el("li", {}, el("code", {}, f))))),
    el("a", { href: "#/skills" }, "All skills")) };
}

/* -------------------------------------------------------------------- keys */
async function keys({ argument }) {
  let s = await call("keys");
  const root = el("div", { className: "view" });
  let checked = null;
  let selected = Number(argument) || s.lists.find((l) => l.active).id;
  const act = async (path, body, done) => { const next = await run(path, body, done); if (next) { s = next; draw(); } return next; };

  function keyRow(k) {
    const state = !k.on ? el("span", { className: "soft" }, "Off") : k.resting ? el("span", { className: ["rejected", "no credit"].includes(k.resting.reason) ? "bad" : "warn" }, restText(k.resting)) :
      el("span", { className: "soft" }, k.answers ? `${plural(k.answers, "answer")} in 30 days, last ${when(k.last)}` : "Not used yet");
    const label = `${k.label || "Key"} ending in ${k.end}`;
    return el("div", { className: "key" },
      el("div", {}, el("p", {}, k.label && `${k.label} `, el("code", {}, `…${k.end}`)), el("p", { className: "small row" }, state,
        k.on && k.resting && button("Try now", () => act("keys/retry", { id: k.id }, "It is tried again with the next message."), "bare"))),
      toggle("In use", k.on, (on) => act("keys/switch", { id: k.id, on }, on ? "Key turned on." : "Key turned off."), `${label} in use`),
      button("Remove", async () => { if (await ask("Remove this key?", `${label} is erased here. To make it useless everywhere, also delete it at the provider.`, "Remove")) act("keys/remove", { id: k.id }, "Key removed."); }, "bare", `Remove ${label}`));
  }
  function addKey(prefix, name, list, saved = "Saved, encrypted. The bot uses it in a few seconds.") {
    return form({ className: "add" }, async (f) => {
      const value = f.value.value;
      f.value.value = "";
      await act("keys/add", { prefix, value, label: f.label?.value || "", list }, saved);
    }, el("input", { name: "value", type: "password", autocomplete: "off", required: true, placeholder: "Paste a key", "aria-label": `New key for ${name}` }),
      list && el("input", { name: "label", className: "label", maxLength: 60, placeholder: "Note (optional)", "aria-label": `Note for the ${name} key` }), el("button", { className: "quiet" }, "Add key"));
  }
  function provider(p) {
    const mine = s.keys.filter((k) => k.prefix === p.prefix && k.list === selected);
    return el("div", { className: "provider" },
      el("div", { className: "row between" }, el("h3", {}, p.name), p.link.startsWith("https://") && el("a", { className: "small", href: p.link, target: "_blank", rel: "noopener noreferrer" }, "Get a key")),
      el("p", { className: "small soft" }, p.models.map(shortModel).join(", ")), mine.map(keyRow), p.prefix ? addKey(p.prefix, p.name, selected) : el("p", { className: "small" }, "Needs no key."));
  }
  // Asks Discord about the saved token whenever the page is shown.
  const discord = el("div", { className: "stack", role: "status" });
  async function checkDiscord() {
    const line = (color, ...text) => el("p", { className: "small" }, el("span", { className: `dot ${color}` }), ...text);
    const out = (href, text) => el("a", { href, target: "_blank", rel: "noopener noreferrer" }, text);
    const again = button("Check again", checkDiscord, "bare");
    discord.replaceChildren(el("p", { className: "small soft" }, "Checking with Discord"));
    const mine = checked;
    let d;
    try { d = await call("keys/discord"); } catch (error) { discord.replaceChildren(line("bad", error.message), el("div", {}, again)); return; }
    if (mine !== checked) return;                  // the token was changed meanwhile
    if (d.state === "none") discord.replaceChildren();
    else if (d.state === "refused") discord.replaceChildren(line("bad", "Discord no longer accepts this token. Reset it in the ", out(d.portal, "developer portal"), " and add the new one."), el("div", {}, again));
    else if (d.state === "unknown") discord.replaceChildren(line("warn", "Discord could not be reached, so the token is not checked yet."), el("div", {}, again));
    else discord.replaceChildren(line("good", `The token works. It belongs to ${d.name}.`),
      ...(d.missing.length ? [line("warn", `Before the bot can start, turn on ${d.missing.join(" and ")} in its `, out(d.settings, "Discord settings"), " and save.")] : []),
      ...(d.servers === 0 ? [line("warn", `${d.name} is in no server yet. `, out(d.invite, "Invite it to yours"))] : []),
      ...(d.missing.length || d.servers === 0 ? [el("div", {}, again)] : []));
  }
  function shared(prefix, title, text, saved, status) {
    const mine = s.keys.filter((k) => k.prefix === prefix);
    return el("div", { className: "provider" }, el("h3", {}, title), el("p", { className: "small soft" }, text), mine.map((k) => el("div", { className: "key" }, el("p", {}, el("code", {}, `…${k.end}`)),
      el("span"), button("Remove", async () => { if (await ask("Remove it?", `The ${title.toLowerCase()} is erased here.`, "Remove")) act("keys/remove", { id: k.id }, "Removed."); }, "bare", `Remove ${title}`))), status, addKey(prefix, title, null, saved));
  }

  function draw() {
    const token = s.keys.find((k) => k.prefix === "DISCORD_TOKEN")?.id;
    if (token !== checked) { checked = token; checkDiscord(); }
    const list = s.lists.find((l) => l.id === selected) || s.lists.find((l) => l.active);
    selected = list.id;
    root.replaceChildren(
      el("header", { className: "stack" }, el("h1", {}, "Keys"), el("p", { className: "soft" }, "Saved encrypted on this computer. They go in here but never come out: you only see the last four characters.")),
      ...(s.problem ? [el("div", { className: "notice alarm" }, el("p", {}, s.problem))] : []),
      ...(s.env_file.count ? [el("div", { className: "notice" }, el("p", {}, `${plural(s.env_file.count, "key")} still in ${s.env_file.path}, as plain text that any program can read.`),
        button("Move into the encrypted store", async () => {
          if (await ask("Move the keys?", `They are encrypted and saved here, then their lines are removed from ${s.env_file.path}. The bot keeps working.`, "Move keys")) act("keys/import", {}, "Moved.");
        }))] : []),
      section("Discord", shared("DISCORD_TOKEN", "Discord token", "Lets the bot sign in to Discord. A new one takes effect when the bot restarts.", "Token saved, encrypted.", discord)),
      section("Key lists",
        el("p", { className: "soft" }, "Keep several sets of keys and switch between them. The bot uses one list at a time."),
        el("div", { className: "tabs" }, s.lists.map((l) => el("button", { type: "button", "aria-pressed": String(l.id === selected), onclick: () => { selected = l.id; draw(); } }, l.name + (l.active ? " (in use)" : ""))),
          button("New list", () => { const f = root.querySelector("#new-list"); f.hidden = false; f.elements.name.focus(); })),
        form({ id: "new-list", className: "add", hidden: true }, async (f) => { const next = await act("lists/add", { name: f.name.value }, "List created."); if (next) { selected = next.lists.at(-1).id; draw(); } },
          el("input", { name: "name", required: true, maxLength: 40, placeholder: "Name of the new list", "aria-label": "Name of the new list" }), el("button", {}, "Create list")),
        el("div", { className: "panel stack" },
          form({ className: "fields" }, (f) => act("lists/edit", { id: list.id, name: f.name.value, mode: f.mode.value }, "List saved."),
            el("label", {}, "Name", el("input", { name: "name", required: true, maxLength: 40, value: list.name })),
            el("label", {}, "Which models may answer", el("select", { name: "mode" }, el("option", { value: "cheapest", selected: list.mode === "cheapest" }, "Free first, then the cheapest paid"), el("option", { value: "free_only", selected: list.mode === "free_only" }, "Only free ones"))),
            el("button", { className: "quiet" }, "Save list")),
          !list.active && el("div", { className: "row" }, button("Use this list", () => act("lists/use", { id: list.id }, `The bot switches to ${list.name} in a few seconds.`), ""),
            button("Delete list", async () => { if (await ask(`Delete ${list.name}?`, "The list and its keys are erased.", "Delete list")) act("lists/remove", { id: list.id }, "List deleted."); }, "bare")))),
      section("Free", el("p", { className: "soft" }, "One key from each provider gets you the most. A second key from the same account shares its quota, and opening extra accounts for more can get you banned."),
        el("div", {}, s.providers.filter((p) => p.free).map(provider))),
      section("Paid", el("p", { className: "soft" }, "Used only when no free model can answer, cheapest first, and only within your ", el("a", { href: "#/spending" }, "spending limits"), "."),
        el("div", {}, s.providers.filter((p) => !p.free).map(provider))),
      section("Web search", el("div", {}, shared("TAVILY_API_KEY", "Tavily key", "Better web search. Without it the bot searches with DuckDuckGo."))));
  }
  draw();
  return { node: root };
}

/* ---------------------------------------------------------------- spending */
function meter(name, used, limit) {
  const bar = el("span");
  bar.style.width = `${limit ? Math.min(100, used / limit * 100) : 0}%`;
  return el("div", { className: "stack" }, el("p", { className: "row between" }, name, el("span", { className: "soft" }, `${money(used)} of ${money(limit)}`)), el("div", { className: "meter", "aria-hidden": "true" }, bar));
}
function usage(title, rows) {
  if (!rows.length) return section(title, el("p", { className: "soft" }, "No answers yet."));
  const sum = (free) => rows.filter((r) => r.free === free).reduce((a, r) => a + r.list_usd, 0);
  return section(title, el("p", {}, `You paid ${money(sum(false))}. At normal prices, the free answers would have cost ${money(sum(true))}.`),
    table([["Model"], ["Answers", "num"], ["Failed", "num"], ["Tokens in", "num"], ["Tokens out", "num"], ["Cost", "num"]],
      rows.map((r) => [el("span", {}, `${shortModel(r.model)} `, el("span", { className: "soft" }, r.title)), count(r.calls), count(r.failed), count(r.tokens_in), count(r.tokens_out), r.free ? "Free" : money(r.list_usd)])));
}
async function spending() {
  const s = await call("spending");
  const field = (name, text, value, max) => el("label", {}, text, el("input", { name, type: "number", min: 0, max, step: "0.01", required: true, value }));
  return { node: page("Spending", "The bot stops using paid models when either limit is reached. Free ones keep answering.",
    s.free_only && el("div", { className: "notice" }, el("p", {}, "The key list in use allows only free models, so nothing is spent whatever the limits say."), el("a", { href: "#/keys" }, "Open keys")),
    section("Limits", el("div", { className: "panel stack" }, meter("Today", s.today, s.daily), meter("This month", s.month, s.monthly)),
      form({ className: "fields" }, async (f) => { if (await run("spending/save", { daily: f.daily.valueAsNumber, monthly: f.monthly.valueAsNumber }, "Limits saved.")) render(); },
        field("daily", "Per day, in $", s.daily, 1000), field("monthly", "Per month, in $", s.monthly, 10000), el("button", {}, "Save limits")),
      el("p", { className: "small soft" }, "0 means never spend money. An answer that is already being written when a limit is reached is finished. The bot can't see whether a key under Free belongs to an account with billing turned on, so also set a limit at the provider.")),
    usage("Today", s.usage.today), usage("Last 30 days", s.usage.month)) };
}

/* ------------------------------------------------------------------ people */
async function people() {
  const s = await call("people");
  const field = (name, text, value, more) => el("label", {}, text, el("input", { name, type: "number", min: 1, step: 1, required: true, value, ...more }));
  const enabled = toggle("Limit how much each person can write", s.enabled, null);
  enabled.firstChild.name = "enabled";
  const save = async (f) => { if (await run("people/save", { enabled: f.enabled.checked, messages: f.messages.valueAsNumber, window_hours: f.window_hours.valueAsNumber, weekly_messages: f.weekly_messages.valueAsNumber }, "Limits saved.")) render(); };
  const used = (w) => `${count(w.used)} of ${count(w.limit)}`;
  return { node: page("People", "A fair share for everyone. Someone who has used theirs up is told when they can write again, and that reply costs you nothing.",
    section("Limits per person", form({ className: "stack" }, save, enabled, el("div", { className: "fields" },
      field("messages", "Messages", s.messages), field("window_hours", "Every how many hours", s.window_hours, { max: 168, step: "any" }), field("weekly_messages", "Messages per week", s.weekly_messages), el("button", {}, "Save limits"))),
      el("p", { className: "small soft" }, "A heavy message, such as one in a long chat or with a web search, counts as up to 10. The time starts with someone's first message.")),
    section("Who has used what", s.list.length ? [table([["Person"], ["Now", "num"], ["Refills"], ["This week", "num"], ["Refills"], ["", "num"]], s.list.map((p) => [
      el("span", {}, p.name), ...p.windows.flatMap((w) => [el("span", { className: w.used >= w.limit ? "bad" : "" }, used(w)), w.used ? when(w.ends) : ""]),
      button("Reset", async () => { if (await run("people/reset", { id: p.id }, `${p.name} can write again.`)) render(); }, "bare", `Reset ${p.name}`)])),
      el("div", {}, button("Reset everyone", async () => { if (await ask("Reset everyone?", "Everybody gets their full share back right away.", "Reset everyone") && await run("people/reset", { everyone: true }, "Everyone has their full share again.")) render(); }))] :
      el("p", { className: "soft" }, "Nobody has written to the bot in the last week."))) };
}

export const views = { overview, chats, personalities, prompt, skills, keys, spending, people };

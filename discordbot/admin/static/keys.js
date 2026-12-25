import { call, run } from "./core.js";
import { ask, button, dialog, el, field, icon, menu, notice, outLink, page, plural, restKind, restText, section, shortModel, state, toggle, when } from "./ui.js";

let selected = 0;             // the key list being looked at

function draw(s) {
  const root = el("div"), discord = el("div", { className: "stack-s", role: "status" });
  let checked = null;
  if (!s.lists.some((l) => l.id === selected)) selected = s.lists.find((l) => l.active).id;
  const act = async (path, body, done) => { const next = await run(path, body, done); if (next) { s = next; show(); } return next; };

  /* ------------------------------------------------------------- adding */
  const addDialog = (title, prefix, { href, list, saved = "Saved, encrypted. The bot uses it in a few seconds.", hint } = {}) => dialog(title, (close) => {
    const value = el("input", { type: "password", autocomplete: "off", required: true, autofocus: true, placeholder: "Paste it here", spellcheck: false });
    const label = el("input", { maxLength: 60, placeholder: "For example: server project" });
    const save = el("button", { className: "button primary" }, el("span", {}, "Save"));
    return el("form", { className: "stack", onsubmit: async (event) => {
      event.preventDefault();
      save.classList.add("busy");
      const ok = await act("keys/add", { prefix, value: value.value, label: label.value, list }, saved);
      save.classList.remove("busy");
      if (ok) close(true); else value.select();
    } }, href && el("p", {}, outLink(href, "Get one here")), hint && el("p", { className: "soft" }, hint), field("Key", value), list && field("Note, if you like", label),
      el("p", { className: "soft small with-icon" }, icon("lock"), "Saved encrypted on this computer. Nobody can read it here again, not even you."),
      el("div", { className: "row end" }, button("Cancel", () => close()), save));
  }, "small");
  const remove = async (title, text, id) => { if (await ask(title, text, "Remove")) await act("keys/remove", { id }, "Removed."); };

  /* -------------------------------------------------------------- rows */
  function keyRow(k) {
    const about = !k.on ? state("idle", "Off") : k.resting ? state(restKind(k.resting), restText(k.resting)) :
      k.answers ? state("good", `${plural(k.answers, "answer")} in 30 days, last ${when(k.last)}`) : state("idle", "Not used yet");
    const name = `${k.label || "Key"} ending in ${k.end}`;
    return el("div", { className: "key" + (k.on ? "" : " off") }, toggle(k.on, (on) => act("keys/switch", { id: k.id, on }, on ? "Key turned on." : "Key turned off."), `Use ${name}`),
      el("div", {}, el("p", {}, k.label && `${k.label} `, el("code", {}, `••••${k.end}`)), about),
      menu(`More for ${name}`, [k.on && k.resting && ["Try it now", "refresh-cw", () => act("keys/retry", { id: k.id }, "It is tried again with the next message.")],
        ["Remove", "trash-2", () => remove("Remove this key?", `${name} is erased here. To make it useless everywhere, also delete it at the provider.`, k.id), "danger-text"]]));
  }
  function provider(p) {
    const mine = s.keys.filter((k) => k.prefix === p.prefix && k.list === selected);
    return el("div", { className: "provider" + (mine.length ? " has" : "") }, el("span", { className: "face tile", "aria-hidden": "true" }, p.name[0]),
      el("div", { className: "what" }, el("strong", {}, p.name), el("span", { className: "soft small" }, p.models.map(shortModel).join(", "))),
      p.prefix ? button(mine.length ? "" : "Add key", () => addDialog(`Add a key for ${p.name}`, p.prefix, { list: selected, href: p.link.startsWith("https://") && p.link }),
        { icon: "plus", kind: mine.length ? "ghost" : "", label: `Add a key for ${p.name}` }) : state("good", "Needs no key"),
      mine.length > 0 && el("div", { className: "keys" }, mine.map(keyRow)));
  }
  function single(prefix, title, text, options, extra) {
    const mine = s.keys.find((k) => k.prefix === prefix);
    const add = () => addDialog(mine ? `Replace the ${title}` : `Add the ${title}`, prefix, options);
    return el("div", { className: "provider has" }, el("span", { className: "face tile", "aria-hidden": "true" }, icon(options.icon)), el("div", { className: "what" }, el("strong", {}, title[0].toUpperCase() + title.slice(1)), el("span", { className: "soft small" }, text)),
      mine ? menu(`More for the ${title}`, [["Replace", "refresh-cw", add], ["Remove", "trash-2", () => remove(`Remove the ${title}?`, "It is erased here.", mine.id), "danger-text"]]) :
        button("Add", add, { icon: "plus", label: `Add the ${title}` }),
      (mine || extra) && el("div", { className: "keys" }, mine && el("div", { className: "key" }, icon("lock"), el("p", {}, el("code", {}, `••••${mine.end}`))), extra));
  }

  /* ----------------------------------------------------------- discord */
  // Asks Discord about the saved token whenever the page is shown.
  async function checkDiscord() {
    const again = button("Check again", checkDiscord, { kind: "tiny", icon: "refresh-cw" });
    const mine = checked;
    discord.replaceChildren(state("busy", "Checking with Discord"));
    let d;
    try { d = await call("keys/discord"); } catch (error) { discord.replaceChildren(state("bad", error.message), again); return; }
    if (mine !== checked) return;                  // the token was changed meanwhile
    if (d.state === "none") discord.replaceChildren();
    else if (d.state === "refused") discord.replaceChildren(state("bad", "Discord no longer accepts this token. Reset it in the ", outLink(d.portal, "developer portal"), " and add the new one."), again);
    else if (d.state === "unknown") discord.replaceChildren(state("warn", "Discord could not be reached, so the token is not checked yet."), again);
    else discord.replaceChildren(state("good", `The token works. It belongs to ${d.name}.`),
      ...(d.missing.length ? [state("warn", `Before the bot can start, turn on ${d.missing.join(" and ")} in its `, outLink(d.settings, "Discord settings"), " and save.")] : []),
      ...(d.servers === 0 ? [state("warn", `${d.name} is in no server yet. `, outLink(d.invite, "Invite it to yours"))] : []),
      ...(d.missing.length || d.servers === 0 ? [again] : []));
  }

  /* ------------------------------------------------------------- lists */
  const listDialog = (list) => dialog(list ? "Edit list" : "New key list", (close) => {
    const name = el("input", { required: true, maxLength: 40, value: list?.name || "", autofocus: true, placeholder: "Weekend" });
    const mode = el("select", {}, el("option", { value: "cheapest", selected: list?.mode !== "free_only" }, "Free first, then the cheapest paid"),
      el("option", { value: "free_only", selected: list?.mode === "free_only" }, "Only free ones"));
    return el("form", { className: "stack", onsubmit: async (event) => {
      event.preventDefault();
      let id = list?.id;
      if (!list) {
        const next = await run("lists/add", { name: name.value });
        if (!next) return;
        id = selected = next.lists.at(-1).id;
      }
      if (await act("lists/edit", { id, name: name.value, mode: mode.value }, list ? "List saved." : "List created.")) close();
    } }, field("Name", name), field("Which models may answer", mode), el("div", { className: "row end" }, button("Cancel", () => close()), el("button", { className: "button primary" }, list ? "Save" : "Create list")));
  }, "small");

  function show() {
    const token = s.keys.find((k) => k.prefix === "DISCORD_TOKEN")?.id;
    if (token !== checked) { checked = token; checkDiscord(); }
    const list = s.lists.find((l) => l.id === selected) || s.lists.find((l) => l.active);
    selected = list.id;
    root.replaceChildren(page("Keys", "Saved encrypted on this computer. They go in here but never come out again.", null,
      s.problem && notice("bad", s.problem),
      s.env_file.count > 0 && notice("warn", `${plural(s.env_file.count, "key")} still in ${s.env_file.path}, as plain text that any program can read.`,
        button("Move them here", async () => {
          if (await ask("Move the keys?", `They are encrypted and saved here, then their lines are removed from ${s.env_file.path}. The bot keeps working.`, "Move keys")) await act("keys/import", {}, "Moved.");
        })),
      section("Connections", null, el("div", { className: "providers" },
        single("DISCORD_TOKEN", "Discord token", "Lets the bot sign in. A new one takes effect when the bot restarts.",
          { icon: "messages-square", saved: "Token saved, encrypted.", href: "https://discord.com/developers/applications", hint: "Open your app, then Bot, then Reset Token." }, discord),
        single("TAVILY_API_KEY", "Tavily key", "Optional. Better web search than the built-in DuckDuckGo.", { icon: "search", href: "https://app.tavily.com" }))),
      section("AI keys", el("div", { className: "row" }, s.lists.length > 1 && el("div", { className: "segmented", role: "group", "aria-label": "Key list" },
        s.lists.map((l) => el("button", { type: "button", "aria-pressed": String(l.id === selected), onclick: () => { selected = l.id; show(); } }, l.name, l.active && el("span", { className: "live", title: "In use" })))),
        menu("Key lists", [["Edit this list", "pencil", () => listDialog(list)], ["New list", "plus", () => listDialog()],
          !list.active && ["Delete this list", "trash-2", async () => { if (await ask(`Delete ${list.name}?`, "The list and its keys are erased.", "Delete list")) await act("lists/remove", { id: list.id }, "List deleted."); }, "danger-text"]])),
        el("div", { className: "row between soft" }, el("p", {}, list.mode === "free_only" ? "Only free models may answer with this list." : "Free models answer first, then the cheapest paid one."),
          !list.active && button(`Switch to ${list.name}`, () => act("lists/use", { id: list.id }, `The bot switches to ${list.name} in a few seconds.`), { kind: "primary" })),
        el("h3", {}, "Free"), el("div", { className: "providers" }, s.providers.filter((p) => p.free).map(provider)),
        el("p", { className: "soft small" }, "One key from each gets you the most. A second key from the same account shares its quota, and opening extra accounts can get you banned."),
        el("h3", {}, "Paid"), el("div", { className: "providers" }, s.providers.filter((p) => !p.free).map(provider)),
        el("p", { className: "soft small" }, list.mode === "free_only" ? "Not used while this list allows only free models." : ["Used only when no free model can answer, and within your ", el("a", { href: "#/spending" }, "spending limits"), "."]))));
  }
  show();
  return root;
}

export const keys = { load: () => call("keys"), draw };

// The frame around the pages: sign-in, sidebar, moving between pages, quick search.
import { personalities, prompt, skills } from "./character.js";
import { chats, place, searchChats } from "./chats.js";
import { call, go, link, setSession, shell, signedIn, unsaved } from "./core.js";
import { overview } from "./home.js";
import { keys } from "./keys.js";
import { people, spending } from "./limits.js";
import { $, ask, button, el, empty, icon, mask, nice, segmented } from "./ui.js";

const views = { overview, chats, personalities, prompt, skills, keys, spending, people };
const NAV = [["overview", "layout-dashboard"], ["chats", "messages-square"], null, ["personalities", "drama"], ["prompt", "scroll-text"], ["skills", "sparkles"],
  null, ["keys", "key-round"], ["spending", "wallet"], ["people", "users"]];
const title = (name) => name[0].toUpperCase() + name.slice(1);
const EVERY = 10000;
let info = { status: {}, pending: 0, recent: [], personas: [] };

/* ------------------------------------------------------------------- frame */
shell.gate = (text) => {
  setSession("");
  clearTimeout(timer);
  document.querySelectorAll("dialog").forEach((d) => d.close());
  $("app").hidden = true;
  $("gate").hidden = false;
  $("gate-text").textContent = text;
};

const drawer = (open) => { $("side").classList.toggle("open", open); $("shade").classList.toggle("on", open); };

function setTheme(value) {
  document.documentElement.dataset.theme = value;
  localStorage.setItem("theme", value);
}
function toggleSide() {
  const side = document.documentElement.dataset.side === "open" ? "rail" : "open";
  document.documentElement.dataset.side = side;
  localStorage.setItem("side", side);
}
async function lock() {
  if (!await mayLeave()) return;
  await call("lock").catch(() => {});
  shell.gate("Locked. You can close this tab.");
}

const live = { recent: el("div", { className: "recent" }), count: el("span", { className: "count", hidden: true }), status: el("div", { className: "status" }) };
function frame() {
  const nav = el("nav", { "aria-label": "Pages" }, NAV.map((item) => {
    if (!item) return el("hr");
    const node = el("a", { href: `#/${item[0]}`, title: title(item[0]) }, icon(item[1]), el("span", {}, title(item[0])), item[0] === "skills" && live.count);
    node.dataset.view = item[0];
    return node;
  }));
  $("side").replaceChildren(
    el("div", { className: "brand" }, el("a", { href: "#/overview" }, el("img", { src: "/logo.svg", alt: "", width: 28, height: 28 }), el("span", {}, "Backstage")),
      button("", toggleSide, { kind: "ghost", icon: "panel-left", label: "Fold the menu (Ctrl+B)" })),
    el("button", { type: "button", className: "find", onclick: palette, title: "Search (Ctrl+K)" }, icon("search"), el("span", {}, "Search"), el("kbd", {}, "Ctrl K")),
    nav, live.recent,
    el("div", { className: "foot" }, live.status, el("div", { className: "row between" },
      segmented("Colors", [["light", icon("sun")], ["system", icon("monitor")], ["dark", icon("moon")]], document.documentElement.dataset.theme, setTheme),
      button("", lock, { kind: "ghost", icon: "lock", label: "Lock and close" }))));
  for (const [node, name] of [...$("side").querySelectorAll(".segmented button")].map((b, i) => [b, ["Light", "Like the system", "Dark"][i]])) { node.title = name; node.setAttribute("aria-label", name); }
  $("topbar").replaceChildren(button("", () => drawer(true), { kind: "ghost", icon: "menu", label: "Open the menu" }), el("span", { id: "here" }), button("", palette, { kind: "ghost", icon: "search", label: "Search" }));
  $("shade").onclick = () => drawer(false);
}

function drawInfo() {
  const on = Boolean(info.status.seen), at = location.hash;
  live.status.className = "status" + (on ? " on" : "");
  live.status.title = on ? "Running" : "Not running";
  live.status.replaceChildren(el("i"), el("span", { className: "clip" }, on ? `${info.status.name || "The bot"} is running` : "Bot is not running"));
  live.count.hidden = !info.pending;
  live.count.textContent = info.pending;
  live.recent.replaceChildren(...(info.recent.length ? [el("h2", {}, "Recent chats"), ...info.recent.map((c) =>
    el("a", { className: "clip", href: link("chats", c.id), "aria-current": at === link("chats", c.id) && "page" }, place(c.title).name))] : []));
}
async function updateInfo(background) {
  const next = await call("shell", {}, background);
  if (JSON.stringify(next, (k, v) => k === "seen" ? Boolean(v) : v) !== JSON.stringify(info, (k, v) => k === "seen" ? Boolean(v) : v)) { info = next; drawInfo(); }
}

/* ------------------------------------------------------------------- pages */
async function mayLeave() {
  if (unsaved.check?.() && !await ask("Leave without saving?", "Your changes to this page will be lost.", "Leave")) return false;
  unsaved.check = null;
  return true;
}
addEventListener("beforeunload", (event) => { if (unsaved.check?.()) event.preventDefault(); });

let current = "", timer, turn = 0, shown = "";
async function route() {
  if (location.hash === current) return;
  const wanted = location.hash;
  if (!await mayLeave()) { history.replaceState(null, "", current); return; }
  current = wanted;
  await show();
}

const compared = (data) => JSON.stringify(data, (key, value) => key === "seen" ? Boolean(value) : value);
function paint(view, data, arg, fresh) {
  const main = $("main"), kept = new Map([...main.querySelectorAll("[data-keep]")].map((n) => [n.dataset.keep, n]));
  const before = scrollY;
  const node = view.draw(data, arg);
  const places = [...kept].map(([key, n]) => [key, n.scrollTop, n.scrollHeight - n.scrollTop - n.clientHeight < 60]);
  main.className = (view.flush ? "flush" : "") + (fresh ? " enter" : "");
  main.replaceChildren(node);
  for (const n of main.querySelectorAll("[data-keep]")) {
    const old = places.find(([key]) => key === n.dataset.keep), end = n.dataset.end;
    if (end && (fresh || !old || old[2])) n.scrollTop = n.scrollHeight;
    else if (old && (!fresh || !end)) n.scrollTop = old[1];
  }
  scrollTo(0, fresh ? 0 : before);
  shown = compared(data);
}

async function show(refresh = false) {
  const [name, ...rest] = (location.hash.slice(2) || "overview").split("/");
  const id = views[name] ? name : "overview", view = views[id], mine = ++turn;
  clearTimeout(timer);
  let arg = "", slow;
  if (!refresh) {
    drawer(false);
    document.title = `${title(id)} | Backstage`;
    $("here").textContent = title(id);
    for (const a of $("side").querySelectorAll("nav a")) if (a.dataset.view === id) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    drawInfo();
    slow = setTimeout(() => { if (mine === turn) $("main").replaceChildren(el("div", { className: "page loading", "aria-label": "Loading" }, el("i"), el("i"), el("i"), el("i"))); }, 250);
  }
  try {
    arg = decodeURIComponent(rest.join("/"));
    const data = await view.load({ arg, background: false });
    if (mine !== turn || !signedIn()) return;
    clearTimeout(slow);
    unsaved.check = null;
    paint(view, data, arg, !refresh);
    updateInfo(true).catch(() => {});
  } catch (error) {
    clearTimeout(slow);
    if (mine === turn && signedIn()) $("main").replaceChildren(empty("This page could not be loaded", error.message, el("a", { href: "#/overview", className: "button" }, "Go to the overview"), mask("oh no", 72)));
  }
  schedule(view, arg, mine);
}
shell.refresh = () => show(true);

// Refreshes by itself, but never under someone's hands.
function schedule(view, arg, mine) {
  timer = setTimeout(async () => {
    if (mine !== turn || !signedIn()) return;
    if (!document.hidden) {
      try {
        await updateInfo(true);
        const data = view.live && await view.load({ arg, background: true });
        const main = $("main"), typing = main.contains(document.activeElement) && document.activeElement.matches("input, textarea, select");
        const busy = typing || getSelection().toString() || document.querySelector("dialog[open], .menu:not([hidden]), main details[open]");
        if (mine === turn && data && !busy && compared(data) !== shown) paint(view, data, arg, false);
      } catch { /* the next round tries again */ }
    }
    if (mine === turn && signedIn()) schedule(view, arg, mine);
  }, EVERY);
}

/* ------------------------------------------------------------ quick search */
function palette() {
  if (document.querySelector("dialog[open]")) return;
  drawer(false);
  const fixed = [
    ...NAV.filter(Boolean).map(([name, i]) => ({ text: title(name), icon: icon(i), run: () => go(`/${name}`) })),
    ...info.personas.map((name) => ({ text: nice(name), note: "Personality", icon: mask(name, 22), run: () => go(link("personalities", name).slice(1)) })),
    { text: "New personality", icon: icon("plus"), run: () => go("/personalities/+new") },
    ...[["Light colors", "sun", "light"], ["Dark colors", "moon", "dark"], ["Colors like the system", "monitor", "system"]].map(([text, i, value]) => ({ text, icon: icon(i), run: () => { setTheme(value); frame(); drawInfo(); show(true); } })),
    { text: "Lock and close", icon: icon("lock"), run: lock },
  ];
  const box = el("dialog", { className: "palette", "aria-label": "Search" }), list = el("div", { role: "listbox", id: "found" });
  const input = el("input", { type: "text", placeholder: "Search pages, personalities and chats", role: "combobox", "aria-expanded": "true", "aria-controls": "found", autocomplete: "off" });
  let items = [], at = 0, wait, asked = 0;
  const mark = () => [...list.querySelectorAll("[role=option]")].forEach((n, i) => {
    n.setAttribute("aria-selected", String(i === at));
    if (i === at) { n.scrollIntoView({ block: "nearest" }); input.setAttribute("aria-activedescendant", n.id); }
  });
  const choose = (item) => { box.close(); item.run(); };
  const fill = (found = []) => {
    const q = input.value.trim().toLowerCase();
    items = [...fixed.filter((i) => i.text.toLowerCase().includes(q)).slice(0, q ? 8 : 8), ...found];
    at = Math.min(at, Math.max(0, items.length - 1));
    list.replaceChildren(...(items.length ? items.map((item, i) => el("div", { role: "option", id: `found-${i}`, onclick: () => choose(item), onpointermove: () => { if (at !== i) { at = i; mark(); } } },
      item.icon, el("span", { className: "clip" }, item.text), item.note && el("span", { className: "soft small clip" }, item.note))) : [el("p", { className: "soft" }, "Nothing found.")]));
    mark();
  };
  input.oninput = () => {
    at = 0;
    fill();
    clearTimeout(wait);
    const text = input.value.trim(), mine = ++asked;
    if (text.length > 1) wait = setTimeout(async () => {
      const found = await call("chats", { search: text }).catch(() => ({ chats: [] }));
      if (mine === asked) fill(found.chats.slice(0, 8).map((c) => ({ text: place(c.title).name, note: `${c.user_name}: ${c.text}`, icon: icon("messages-square"), run: () => { searchChats(text); go(link("chats", c.id).slice(1)); } })));
    }, 180);
  };
  input.onkeydown = (event) => {
    if (event.key === "ArrowDown") at = (at + 1) % items.length;
    else if (event.key === "ArrowUp") at = (at - 1 + items.length) % items.length;
    else if (event.key === "Enter") { if (items[at]) choose(items[at]); }
    else return;
    event.preventDefault();
    mark();
  };
  box.onclick = (event) => { if (event.target === box) box.close(); };
  box.onclose = () => box.remove();
  box.append(el("div", { className: "find-box" }, icon("search"), input, el("kbd", {}, "Esc")), list);
  document.body.append(box);
  box.showModal();
  fill();
}

addEventListener("keydown", (event) => {
  if (!signedIn() || !(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;
  const act = { k: palette, b: toggleSide }[event.key.toLowerCase()];
  if (act) { event.preventDefault(); act(); }
});
addEventListener("keydown", (event) => { if (event.key === "Escape") drawer(false); });

/* ------------------------------------------------------------------- start */
const code = location.hash.startsWith("#code=") ? location.hash.slice(6) : "";
if (code) history.replaceState(null, "", "/");       // keep the link out of the address bar
frame();
addEventListener("hashchange", route);
try {
  if (code) setSession((await call("login", { code })).session);
  if (signedIn()) {
    info = await call("shell");
    $("gate").hidden = true;
    $("app").hidden = false;
    current = location.hash;
    await show();
  } else {
    shell.gate("Open the link shown in the terminal to sign in.");
  }
} catch (error) {
  shell.gate(error.message);
}

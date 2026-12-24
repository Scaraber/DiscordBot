import { $, ask, el, say, svg } from "./ui.js";
import { views } from "./views.js";

const ICONS = {
  overview: "M4 13h7V4H4zM13 20h7v-9h-7zM4 20h7v-4H4zM13 8h7V4h-7z",
  chats: "M4 5h16v11H9l-5 4z",
  personalities: "M4 4h16v8c0 5-3.500 8-8 8s-8-3-8-8zM8 10h2M14 10h2M9 14c2 2 4 2 6 0",
  prompt: "M6 3h9l4 4v14H6zM9 11h7M9 15h7",
  skills: "M12 3l2.600 5.600L20.500 9.300l-4.300 4.100 1.100 6L12 16.500 6.700 19.400l1.100-6L3.500 9.300l5.900-.7z",
  keys: "M14.500 9.500a4 4 0 1 0-3.600 4L13 15.500h2v2h2v2h3v-3.500zM9.500 9.500v.01",
  spending: "M3 6h18v12H3zM12 9.500a2.500 2.500 0 1 0 0 5 2.500 2.500 0 0 0 0-5zM6 9v.01M18 15v.01",
  people: "M9 11a3.500 3.500 0 1 0 0-7 3.500 3.500 0 0 0 0 7zM2.500 20c0-4 3-6 6.500-6s6.500 2 6.500 6M16 4.500a3.500 3.500 0 0 1 0 6.500M18 14.500c2.200.8 3.500 2.700 3.500 5.500",
};
const NAMES = Object.keys(ICONS);
const title = (name) => name.charAt(0).toUpperCase() + name.slice(1);

let session = sessionStorage.getItem("session") || "";
let timer, shown = 0;

function gate(text) {
  session = "";
  sessionStorage.removeItem("session");
  clearTimeout(timer);
  $("app").hidden = true;
  $("gate").hidden = false;
  $("gate-text").textContent = text;
}

export async function call(path, body = {}, background = false) {
  let response;
  try {
    response = await fetch("/api/" + path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Session": session, ...(background ? { "X-Background": "1" } : {}) },
      body: JSON.stringify(body),
    });
  } catch {
    const text = "The admin app has stopped. It does that after 15 minutes without use. Start it again for a new link.";
    gate(text);
    throw new Error(text);
  }
  const data = await response.json();
  if (response.status === 401) gate(data.error);
  if (!response.ok) throw new Error(data.error);
  return data;
}

// Runs an action from a button. Returns its result, or null after showing the error.
export async function run(path, body, done) {
  try {
    const data = await call(path, body);
    if (done) say(done);
    return data;
  } catch (error) {
    say(error.message, true);
    return null;
  }
}

// Unsaved text: a view sets this to a function that says whether there is any.
const guard = { dirty: null };
export const watchChanges = (fn) => { guard.dirty = fn; };
addEventListener("beforeunload", (event) => { if (guard.dirty?.()) event.preventDefault(); });

function foot(status) {
  const on = Boolean(status.seen);
  $("online").replaceChildren(el("span", { className: "dot " + (on ? "good" : "soft") }),
    on ? `${status.name || "Bot"} is running` : "Bot is not running");
}

let current = "";
async function route() {
  if (location.hash === current) return;
  if (guard.dirty?.() && !await ask("Leave without saving?", "Your changes to this page will be lost.", "Leave")) {
    history.replaceState(null, "", current);
    return;
  }
  current = location.hash;
  await render();
}

export async function render(background = false) {
  const [name, ...rest] = (location.hash.slice(2) || "overview").split("/");
  const view = views[name] ? name : "overview";
  const argument = rest.length ? decodeURIComponent(rest.join("/")) : "";
  const turn = background ? shown : ++shown;
  clearTimeout(timer);
  if (!background) guard.dirty = null;
  try {
    const page = await views[view]({ argument, background });
    if (turn !== shown || !session) return;
    if (page.status) foot(page.status);
    const main = $("main"), typing = background && main.contains(document.activeElement) && document.activeElement.matches("input, textarea, select");
    if (!typing && !(background && getSelection().toString())) {
      main.replaceChildren(page.node);
      if (!background) {
        scrollTo(0, 0);
        document.title = `${title(view)} | Backstage`;
        $("here").textContent = title(view);
        for (const link of $("nav").querySelectorAll("a")) {
          if (link.dataset.view === view) link.setAttribute("aria-current", "page");
          else link.removeAttribute("aria-current");
        }
        $("side").classList.remove("open");
        $("menu").setAttribute("aria-expanded", "false");
      }
      page.after?.();
    }
    if (page.pending !== undefined) badge(page.pending);
    if (page.live) timer = setTimeout(() => render(true), 15000);
  } catch (error) {
    if (turn === shown && session) {
      if (background) timer = setTimeout(() => render(true), 15000);
      else $("main").replaceChildren(el("div", { className: "view" }, el("h1", {}, "This page could not be loaded"), el("p", {}, error.message)));
    }
  }
}

export function badge(pending) {
  const link = $("nav").querySelector("[data-view=skills]");
  link.querySelector(".count")?.remove();
  if (pending) link.append(el("span", { className: "count", title: "Waiting for approval" }, String(pending)));
}

function frame() {
  $("nav").replaceChildren(...NAMES.flatMap((name) => {
    const icon = svg("svg", { viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": 1.7, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" },
      svg("path", { d: ICONS[name] }));
    const link = el("a", { href: `#/${name}` }, icon, title(name));
    link.dataset.view = name;
    return name === "keys" ? [el("div", { className: "gap" }), link] : [link];
  }));
  $("menu").onclick = () => {
    const open = $("side").classList.toggle("open");
    $("menu").setAttribute("aria-expanded", String(open));
  };
  $("lock").onclick = async () => {
    if (guard.dirty?.() && !await ask("Leave without saving?", "Your changes to this page will be lost.", "Leave")) return;
    guard.dirty = null;
    await call("lock").catch(() => {});
    gate("Locked. You can close this tab.");
  };
  addEventListener("hashchange", route);
}

const code = location.hash.startsWith("#code=") ? location.hash.slice(6) : "";
if (code) history.replaceState(null, "", "/");       // keep the link out of the address bar
frame();
try {
  if (code) {
    session = (await call("login", { code })).session;
    sessionStorage.setItem("session", session);
  }
  if (session) {
    foot((await call("overview")).status);
    $("gate").hidden = true;
    $("app").hidden = false;
    current = location.hash;
    await render();
  } else {
    gate("Open the link shown in the terminal to sign in.");
  }
} catch (error) {
  $("gate-text").textContent = error.message;
}

import { call, go, link, run, shell } from "./core.js";
import { $, ago, ask, button, clock, copy, dayName, dialog, el, empty, face, field, highlight, icon, mask, menu, nice, written } from "./ui.js";

// "#general, My Server" and "Direct message, mira" are how the bot names conversations.
export function place(title) {
  const [first, ...rest] = title.split(", ");
  if (first === "Direct message") return { name: rest.join(", "), where: "Direct message", person: true };
  return { name: first.replace(/^#/, ""), where: rest.join(", "), person: false };
}
const badge = (p) => p.person ? face(p.name) : el("span", { className: "face channel", "aria-hidden": "true" }, icon("hash"));

export function chatRow(chat, current, search) {
  const p = place(chat.title);
  const line = search && !chat.text.toLowerCase().includes(search.toLowerCase()) && chat.reply?.toLowerCase().includes(search.toLowerCase()) ?
    [`${nice(chat.persona)}: `, highlight(chat.reply, search)] : [`${chat.user_name}: `, highlight(chat.text, search)];
  return el("a", { className: "chat-row", href: link("chats", chat.id), "aria-current": current === chat.id && "true" }, badge(p),
    el("span", { className: "clip" }, el("strong", {}, p.name), p.where && !p.person && el("span", { className: "soft small" }, ` ${p.where}`)),
    el("span", { className: "soft small time" }, ago(chat.ts)), el("span", { className: "soft clip preview" }, ...line.flat()));
}

function group(ts) {
  const day = dayName(ts);
  if (day === "Today" || day === "Yesterday") return day;
  return Date.now() / 1000 - ts < 7 * 86400 ? "Last 7 days" : "Earlier";
}

function messages(list) {
  const out = [];
  let day = "", speaker = "";
  for (const m of list) {
    if (dayName(m.ts) !== day) {
      day = dayName(m.ts);
      speaker = "";
      out.push(el("div", { className: "day-line" }, el("span", {}, day)));
    }
    out.push(el("article", { className: "said" }, speaker === m.user_id ? el("span") : face(m.user_name),
      el("div", {}, speaker !== m.user_id && el("p", { className: "who" }, el("strong", {}, m.user_name), el("time", {}, clock(m.ts))), el("div", { className: "bubble" }, m.text ? written(m.text) : "(No text, only an attachment.)"))));
    speaker = "";
    out.push(el("article", { className: "answer" + (m.ok ? "" : " failed") }, el("a", { href: link("personalities", m.persona), tabIndex: -1 }, mask(m.persona, 32)),
      el("div", {}, el("p", { className: "who" }, el("strong", {}, nice(m.persona)), !m.ok && el("span", { className: "bad" }, "Could not answer"),
        m.reply && button("", () => copy(m.reply), { kind: "ghost tiny", icon: "copy", label: "Copy answer" })),
        m.reply ? written(m.reply) : el("p", { className: "soft" }, "(No text, only an action such as a reaction.)"))));
  }
  return out;
}

const keepDialog = (days, any) => dialog("Chat history", (close) => {
  const input = el("input", { type: "number", min: 0, max: 3650, step: 1, required: true, value: days, autofocus: true });
  return el("form", { onsubmit: async (event) => {
    event.preventDefault();
    if (await run("chats/keep", { days: input.valueAsNumber }, "Saved.")) { close(); shell.refresh(); }
  } }, field("Delete chats after this many days", input, "0 keeps no history at all."),
    el("p", { className: "soft small" }, "People can't see that you can read their chats with the bot, so tell your server."),
    el("div", { className: "row between" }, any ? button("Delete everything", async () => {
      if (await ask("Delete all chats?", "The whole history is erased. This can't be undone.", "Delete all") && await run("chats/delete", { everything: true }, "All chats deleted.")) { close(); go("/chats"); shell.refresh(); }
    }, { kind: "danger-text", icon: "trash-2" }) : el("span"), el("button", { className: "button primary" }, "Save")));
}, "small");

let search = "";
async function load({ arg, background }) {
  const [list, opened] = await Promise.all([call("chats", { search }, background), arg ? call("chats/open", { id: arg }, background) : null]);
  return { ...list, opened };
}

function draw(data, arg) {
  const items = el("nav", { className: "scroll", "aria-label": "Chats" });
  items.dataset.keep = "list";
  const fill = (chats) => {
    const out = [];
    let last = "";
    for (const chat of chats) {
      if (group(chat.ts) !== last) { last = group(chat.ts); out.push(el("h3", {}, last)); }
      out.push(chatRow(chat, arg, search));
    }
    items.replaceChildren(...(out.length ? out : [el("p", { className: "soft pad" }, search ? `Nothing contains "${search}".` : data.keep_days ? "Chats show up here once someone writes to the bot." : "Chat history is off.")]));
  };
  fill(data.chats);
  let wait;
  const box = el("input", { type: "search", placeholder: "Search messages and names", value: search, "aria-label": "Search chats", oninput: () => {
    clearTimeout(wait);
    wait = setTimeout(async () => { search = box.value.trim(); const found = await run("chats", { search }); if (found) fill(found.chats); }, 200);
  } });
  const side = el("div", { className: "chat-side" }, el("div", { className: "row between pad" }, el("h1", {}, "Chats"),
    button("", () => keepDialog(data.keep_days, data.chats.length > 0), { kind: "ghost", icon: "history", label: "How long chats are kept" })),
    el("div", { className: "search pad" }, icon("search"), box), items);

  let talk = el("div", { className: "chat-main" }, empty(data.chats.length ? "Pick a chat" : "No chats yet",
    data.chats.length ? "Everything people wrote to the bot, and what it said back." : data.keep_days ? "Once someone writes to the bot, you can read along here." : "Turn chat history on to read along.", null, mask("somebody new", 72)));
  if (data.opened) {
    const all = data.opened.messages, title = data.chats.find((c) => c.id === arg)?.title || all[0]?.title || "Chat", p = place(title);
    const turns = el("div", { className: "turns" }, messages(all));
    const earlier = button("Show earlier messages", async () => {
      const more = await run("chats/open", { id: arg, before: all[0].id });
      if (!more) return;
      const from = scroller.scrollHeight;
      all.unshift(...more.messages);
      turns.replaceChildren(...messages(all));
      scroller.scrollTop += scroller.scrollHeight - from;
      earlier.hidden = !more.more;
    }, { hidden: !data.opened.more });
    const scroller = el("div", { className: "scroll" }, el("div", { className: "talk" }, earlier, all.length ? turns : el("p", { className: "soft" }, "This chat was deleted.")));
    scroller.dataset.keep = "talk";
    scroller.dataset.end = "yes";
    const down = button("", () => scroller.scrollTo({ top: scroller.scrollHeight, behavior: "smooth" }), { kind: "to-end", icon: "arrow-down", label: "Newest messages" });
    scroller.onscroll = () => down.classList.toggle("on", scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight > 300);
    talk = el("div", { className: "chat-main" }, el("header", {}, el("a", { className: "button ghost only back", href: "#/chats", "aria-label": "All chats" }, icon("arrow-left")), badge(p),
      el("div", { className: "clip" }, el("h2", { className: "clip" }, p.name), p.where && el("p", { className: "soft small clip" }, p.where)),
      menu("Chat options", [["Delete chat", "trash-2", async () => {
        if (await ask("Delete this chat?", "Its history is erased here. Discord keeps its own messages.", "Delete") && await run("chats/delete", { id: arg }, "Chat deleted.")) go("/chats");
      }, "danger-text"]])), scroller, down);
  }
  return el("div", { className: "chats" + (data.opened ? " open" : "") }, side, talk);
}

export const chats = { live: true, flush: true, load, draw };
export const searchChats = (text) => { search = text; };

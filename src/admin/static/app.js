"use strict";
// Everything from the server is set as text, never as HTML: people's Discord names are shown here.
const $ = (id) => document.getElementById(id);

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function say(text, bad = false) {
  $("message").textContent = text;
  $("message").className = bad ? "bad" : "";
}

async function call(path, body = {}) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Session": sessionStorage.getItem("session") || "" },
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (response.status === 401) {
    sessionStorage.removeItem("session");
    $("main").hidden = $("lock").hidden = true;
  }
  if (!response.ok) throw new Error(data.error);
  return data;
}

async function act(path, body, done) {
  try {
    show(await call(path, body));
    say(done);
    return true;
  } catch (error) {
    say(error instanceof TypeError ? "The admin page has stopped. Start it again for a new link." : error.message, true);
    return false;
  }
}

const money = (usd) => "$" + (usd === 0 || usd >= 0.1 ? usd.toFixed(2) : usd.toFixed(4));
const count = (n) => n.toLocaleString("en-US");

function button(text, onclick, label) {
  const node = el("button", { type: "button", textContent: text, onclick });
  if (label) node.setAttribute("aria-label", label);
  return node;
}

// A second click confirms, so that a slip does not delete anything.
function confirmButton(text, sure, run, label) {
  const node = button(text, () => {
    if (node.textContent === sure) return run();
    node.textContent = sure;
    node.removeAttribute("aria-label");
    setTimeout(() => { node.textContent = text; if (label) node.setAttribute("aria-label", label); }, 4000);
  }, label);
  return node;
}

function table(caption, heads, rows) {
  const cells = (tag, row) => row.map((value, i) => {
    const cell = el(tag, { className: heads[i].num ? "num" : "" });
    cell.append(value);
    return cell;
  });
  return el("div", { className: "table" }, el("table", {},
    ...(caption ? [el("caption", { textContent: caption })] : []),
    el("thead", {}, el("tr", {}, ...cells("th", heads.map((h) => h.text)))),
    el("tbody", {}, ...rows.map((row) => el("tr", {}, ...cells("td", row))))));
}

function provider(p) {
  const head = el("div", { className: "provider-head" },
    el("h3", { textContent: p.name.replaceAll("_", " ") }),
    el("span", { className: "note", textContent: `${p.free ? "Free" : "Paid"}: ${p.models.join(", ")}` }));
  if (p.link.startsWith("https://")) {
    head.append(el("a", { href: p.link, target: "_blank", rel: "noopener noreferrer", textContent: "Get a key" }));
  }
  const box = el("div", { className: "provider" }, head);
  for (const key of p.keys) {
    const on = el("input", { type: "checkbox", checked: key.on });
    on.onchange = () => act("/api/keys/switch", { name: key.name, on: on.checked },
      `${key.name} is ${on.checked ? "on" : "off"}.`);
    box.append(el("div", { className: "key" },
      el("code", { textContent: `${key.name} …${key.end}` }),
      el("label", {}, on, "In use"),
      confirmButton("Remove", "Really remove?", () => act("/api/keys/remove", { name: key.name }, `${key.name} removed.`),
        `Remove ${key.name}`)));
  }
  if (p.needs_key) {
    const value = el("input", { type: "password", autocomplete: "off", required: true, placeholder: "Paste a key" });
    value.setAttribute("aria-label", `New key for ${p.name}`);
    const form = el("form", { className: "key" }, value, el("button", { textContent: "Add key" }));
    form.onsubmit = async (event) => {
      event.preventDefault();
      const typed = value.value;
      value.value = "";
      await act("/api/keys/add", { provider: p.name, value: typed }, "Key saved.");
    };
    box.append(form);
  } else {
    box.append(el("p", { className: "note", textContent: "Needs no key." }));
  }
  return box;
}

function person(p) {
  const used = (w) => `${count(Math.round(w.used))} of ${count(w.limit)}`;
  const [short, week] = p.windows;
  const refill = (w) => w.used ? new Date(w.ends * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" }) : "";
  return [p.name, used(short), refill(short), used(week), refill(week),
    button("Reset", () => act("/api/people/reset", { id: p.id }, `${p.name} can write again.`), `Reset ${p.name}`)];
}

function usageTable(title, rows) {
  if (!rows.length) return el("p", { textContent: `${title}: no calls yet.` });
  const saved = rows.filter((r) => r.free).reduce((sum, r) => sum + r.list_usd, 0);
  const spent = rows.filter((r) => !r.free).reduce((sum, r) => sum + r.list_usd, 0);
  return table(`${title}: spent ${money(spent)}. The free calls would have cost ${money(saved)}.`,
    [{ text: "Model" }, { text: "Calls", num: true }, { text: "Failed", num: true }, { text: "Tokens in", num: true },
      { text: "Tokens out", num: true }, { text: "Cost", num: true }],
    rows.map((r) => [`${r.provider.replaceAll("_", " ")}, ${r.model.split("/").pop()}`, count(r.calls), count(r.failed),
      count(r.tokens_in), count(r.tokens_out), r.free ? "free" : money(r.list_usd)]));
}

function show(s) {
  $("main").hidden = $("lock").hidden = false;
  $("order").textContent = s.order ? `Order now: ${s.order}` : "No model can be used yet. Add a key below.";
  $("warnings").replaceChildren(...s.warnings.map((w) => el("li", { textContent: w })));
  $("providers").replaceChildren(...s.providers.map(provider));
  $("key-file").textContent = `Keys are stored in ${s.key_file}.` +
    (s.old_key_file ? ` The bot no longer reads ${s.old_key_file}. Delete it, because it still holds keys.` : "");

  $("spent").textContent = `Spent today: ${money(s.spending.today)} of ${money(s.spending.daily)}. ` +
    `This month: ${money(s.spending.month)} of ${money(s.spending.monthly)}.`;
  $("spending").daily.value = s.spending.daily;
  $("spending").monthly.value = s.spending.monthly;

  const form = $("people");
  form.enabled.checked = s.people.enabled;
  for (const name of ["messages", "window_hours", "weekly_messages"]) form[name].value = s.people[name];
  $("people-list").replaceChildren(...(s.people.list.length ? [
    table("", [{ text: "Person" }, { text: "Used now", num: true }, { text: "Refills" }, { text: "This week", num: true },
      { text: "Refills" }, { text: "" }], s.people.list.map(person)),
    el("p", {}, confirmButton("Reset everyone", "Really reset everyone?",
      () => act("/api/people/reset", { everyone: true }, "Everyone's limits are reset."))),
  ] : [el("p", { textContent: "Nobody has used any of their messages yet." })]));

  $("usage").replaceChildren(usageTable("Today", s.usage.today), usageTable("Last 30 days", s.usage.month));
}

$("spending").onsubmit = (event) => {
  event.preventDefault();
  const f = event.target;
  act("/api/spending", { daily: f.daily.valueAsNumber, monthly: f.monthly.valueAsNumber }, "Spending limits saved.");
};
$("people").onsubmit = (event) => {
  event.preventDefault();
  const f = event.target;
  act("/api/people", { enabled: f.enabled.checked, messages: f.messages.valueAsNumber,
    window_hours: f.window_hours.valueAsNumber, weekly_messages: f.weekly_messages.valueAsNumber }, "Limits per person saved.");
};
$("lock").onclick = async () => {
  await call("/api/lock").catch(() => {});
  sessionStorage.removeItem("session");
  $("main").hidden = $("lock").hidden = true;
  say("Locked. You can close this tab.");
};

(async () => {
  const code = location.hash.slice(1);
  history.replaceState(null, "", "/");       // keep the link out of the address bar and history
  try {
    if (code) sessionStorage.setItem("session", (await call("/api/login", { code })).session);
    if (!sessionStorage.getItem("session")) return say("Open the link shown in the terminal to sign in.");
    show(await call("/api/state"));
  } catch (error) {
    say(error.message, true);
  }
})();

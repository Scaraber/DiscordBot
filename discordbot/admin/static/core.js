// Talking to the server, and what every page shares.
import { say } from "./ui.js";

let session = sessionStorage.getItem("session") || "";
export const signedIn = () => Boolean(session);

// app.js fills these in.
export const shell = { gate() {}, refresh() {} };

export function setSession(value) {
  session = value;
  if (value) sessionStorage.setItem("session", value);
  else sessionStorage.removeItem("session");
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
    const text = "Backstage has stopped. It does that after 15 minutes without use. Start it again for a new link.";
    shell.gate(text);
    throw new Error(text);
  }
  const data = await response.json();
  if (response.status === 401) shell.gate(data.error);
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

export const link = (view, id) => `#/${view}/${encodeURIComponent(id)}`;
export const go = (hash) => { location.hash = hash; };

// Unsaved text: a page sets this to a function that says whether there is any.
export const unsaved = { check: null };

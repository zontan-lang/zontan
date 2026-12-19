const COMMANDS = "click, input, submit, key, fire, window, message_js, visit, respond, drop, wait, item or show";
const VOID_TAGS = new Set(["area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"]);

const caseName = new URLSearchParams(location.search).get("case");
history.replaceState(null, "", "/");

const realSetTimeout = window.setTimeout.bind(window);
const realFetch = window.fetch.bind(window);
const realPushState = history.pushState.bind(history);
const realToggleAttribute = Element.prototype.toggleAttribute;

const stdout = [];
const stderr = [];
const say = (line) => stdout.push(line);
console.log = (line) => stdout.push(String(line));
console.error = (line) => stderr.push(String(line));

let finished = false;
async function finish(code) {
  if (finished) return;
  finished = true;
  await realFetch("/stderr", { method: "POST", body: stderr.map((line) => line + "\n").join("") });
  await realFetch(`/done?exit=${code}`, { method: "POST", body: stdout.map((line) => line + "\n").join("") });
}

class ScriptError extends Error {}

const pending = [];
const moduleUrl = new URL(`/${caseName}.wasm`, location.href).href;
window.fetch = (url, init) => {
  if (String(url) === moduleUrl) return realFetch(url, init);
  say(`request ${init?.method ?? "GET"} ${url}`);
  return new Promise((resolve, reject) => pending.push({ resolve, reject }));
};

let clock = 0;
let issued = 0;
let timers = [];
window.setTimeout = (fn, ms) => {
  timers.push({ due: clock + (ms ?? 0), order: issued++, fn });
  return issued;
};

history.pushState = (state, title, path) => {
  realPushState(state, title, path);
  say(`go ${path}`);
};

Object.defineProperty(document, "title", {
  set(text) {
    say(`title ${text}`);
  },
  get() {
    return "";
  },
});

const flagNames = new WeakMap();
Element.prototype.toggleAttribute = function (name, force) {
  if (!flagNames.has(this)) flagNames.set(this, new Set());
  flagNames.get(this).add(name);
  return realToggleAttribute.call(this, name, force);
};

window.addEventListener("zontanabort", () => finish(1));

function settled() {
  return new Promise((resolve) => realSetTimeout(() => requestAnimationFrame(() => resolve()), 0));
}

function escapeText(text) {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

function escapeAttr(text) {
  return escapeText(text).replaceAll('"', "&quot;");
}

function isToggle(element) {
  return element.localName === "input" && (element.type === "checkbox" || element.type === "radio");
}

function hasLiveValue(element) {
  return (element.localName === "input" && !isToggle(element)) || element.localName === "textarea" || element.localName === "select";
}

function openTag(element) {
  const tag = element.localName;
  const recorded = flagNames.get(element) ?? new Set();
  const attributes = [];
  const flags = [];
  const liveValue = hasLiveValue(element);
  for (const { name, value } of element.attributes) {
    if (name === "checked" && isToggle(element)) continue;
    if (name === "value" && liveValue) continue;
    if (recorded.has(name)) flags.push(name);
    else attributes.push([name, value]);
  }
  if (isToggle(element) && element.checked) flags.push("checked");
  if (liveValue && (element.hasAttribute("value") || element.value !== "")) attributes.push(["value", element.value]);
  attributes.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  flags.sort();
  return `<${tag}${attributes.map(([name, value]) => ` ${name}="${escapeAttr(value)}"`).join("")}${flags.map((name) => ` ${name}`).join("")}>`;
}

function nodeHtml(node) {
  if (node.nodeType === Node.TEXT_NODE) return escapeText(node.data);
  if (node.nodeType !== Node.ELEMENT_NODE) return "";
  const open = openTag(node);
  if (VOID_TAGS.has(node.localName)) return open;
  return open + [...node.childNodes].map(nodeHtml).join("") + `</${node.localName}>`;
}

function pageHtml(selector) {
  if (selector === "") return [...document.body.childNodes].map(nodeHtml).join("");
  const element = document.body.querySelector(selector);
  if (!element) throw new ScriptError(`no element matches \`${selector}\``);
  return nodeHtml(element);
}

function splitWord(text) {
  const space = text.indexOf(" ");
  return space < 0 ? [text, ""] : [text.slice(0, space), text.slice(space + 1)];
}

function unescape(text) {
  let out = "";
  const chars = [...text];
  for (let at = 0; at < chars.length; at++) {
    if (chars[at] !== "\\") {
      out += chars[at];
      continue;
    }
    const escaped = chars[at + 1] ?? "";
    if (escaped === "n") out += "\n";
    else if (escaped === "t") out += "\t";
    else if (escaped === "\\") out += "\\";
    else throw new ScriptError(`\`\\${escaped}\` is not an escape; use \\n, \\t or \\\\`);
    at++;
  }
  return out;
}

function shownText(text) {
  return text.replaceAll("\\", "\\\\").replaceAll("\n", "\\n").replaceAll("\t", "\\t");
}

const printSend = (name) => (text) => say(`send_js ${name} ${shownText(text)}`);
const handlers = new Proxy({}, {
  getOwnPropertyDescriptor: (_, name) => ({ value: printSend(name), configurable: true }),
  get: (_, name) => printSend(name),
});

function needs(word, what, value) {
  if (value === "") throw new ScriptError(`\`${word}\` needs ${what}`);
  return value;
}

function wholeNumber(word, text) {
  if (!/^\+?[0-9]+$/.test(text)) throw new ScriptError(`\`${word}\` needs a whole number, not \`${text}\``);
  return Number(text);
}

function find(selector) {
  const element = document.body.querySelector(selector);
  if (!element) throw new ScriptError(`no element matches \`${selector}\``);
  return element;
}

function answerOldest() {
  const request = pending.shift();
  if (!request) throw new ScriptError("no request is waiting for an answer");
  return request;
}

async function advance(millis) {
  const until = clock + millis;
  while (true) {
    const due = timers.filter((timer) => timer.due <= until).sort((a, b) => a.due - b.due || a.order - b.order)[0];
    if (!due) break;
    timers = timers.filter((timer) => timer !== due);
    clock = due.due;
    due.fn();
    await settled();
  }
  clock = until;
}

async function playLine(line) {
  if (line.trim() === "" || line.startsWith("#")) return false;
  const [word, rest] = splitWord(line);
  const args = splitWord(rest);
  if (word === "click") {
    find(needs(word, "a selector", rest)).click();
  } else if (word === "input") {
    const element = find(needs(word, "a selector", args[0]));
    element.value = unescape(args[1]);
    element.dispatchEvent(new Event("input", { bubbles: true }));
  } else if (word === "submit") {
    find(needs(word, "a selector", rest)).dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
  } else if (word === "key") {
    const element = find(needs(word, "a selector", args[0]));
    element.dispatchEvent(new KeyboardEvent("keydown", { key: needs(word, "a key", args[1]), bubbles: true }));
  } else if (word === "fire") {
    const element = find(needs(word, "a selector", args[0]));
    element.dispatchEvent(new Event(needs(word, "an event name", args[1]), { bubbles: true }));
  } else if (word === "window") {
    window.dispatchEvent(new KeyboardEvent(needs(word, "an event name", args[0]), { key: args[1] }));
  } else if (word === "message_js") {
    page.send(needs(word, "a name", args[0]), unescape(args[1]));
  } else if (word === "visit") {
    realPushState(null, "", needs(word, "a path", rest));
    window.dispatchEvent(new PopStateEvent("popstate"));
  } else if (word === "respond") {
    const status = wholeNumber(word, args[0]);
    const body = unescape(args[1]);
    answerOldest().resolve({ status, headers: new Headers(), text: () => Promise.resolve(body) });
  } else if (word === "drop") {
    answerOldest().reject(new TypeError("dropped"));
  } else if (word === "wait") {
    await advance(wholeNumber(word, rest));
  } else if (word === "item") {
    localStorage.setItem(needs(word, "a key", args[0]), unescape(args[1]));
  } else if (word === "show") {
    say(pageHtml(rest));
    return true;
  } else {
    throw new ScriptError(`unknown command \`${word}\`; use ${COMMANDS}`);
  }
  return false;
}

let page = null;

async function play() {
  const { mount } = await import(`/${caseName}.js`);
  document.body.replaceChildren();
  page = await mount(document.body, handlers);
  await settled();
  const script = await (await realFetch(`/${caseName}.script`)).text();
  const lines = script.split("\n");
  if (lines.at(-1) === "") lines.pop();
  let shown = false;
  for (const [index, line] of lines.entries()) {
    if (finished) return;
    try {
      shown = (await playLine(line)) || shown;
    } catch (problem) {
      if (!(problem instanceof ScriptError)) throw problem;
      stderr.push(`error: script line ${index + 1}: ${problem.message}`);
      return finish(1);
    }
    await settled();
  }
  if (finished) return;
  if (!shown) say(pageHtml(""));
  return finish(0);
}

play().catch((problem) => {
  stderr.push(`harness: ${problem?.stack ?? problem}`);
  finish(1);
});

const ZONTAN_SVG = "http://www.w3.org/2000/svg";
const ZONTAN_STATIC_RC_HIGH = 0xe00000;
const ZONTAN_NOSYS = -38;
const ZONTAN_FILE_IMPORTS = ["open", "read_fd", "close", "fchmod", "exec", "spawn_test", "wait_test", "access", "mkdir", "unlink", "rmdir", "getdents"];
const ZONTAN_PARKED = Symbol("parked");
const ZONTAN_EXITED = Symbol("exited");
const ZONTAN_ID = Symbol("id");
const ZONTAN_HANDLERS = Symbol("handlers");
const ZONTAN_MESSAGE = 1;
const ZONTAN_FRAME = 2;
const ZONTAN_TYPED = 32;
const ZONTAN_TOGGLED = 64;
const ZONTAN_UNREACHABLE = 1;
const ZONTAN_SCRIPT_EVENT = "js:";

async function zontanMount(root, compiled, handlers) {
  const module = await compiled;
  const decoder = new TextDecoder();
  const encoder = new TextEncoder();
  const nodes = [root];
  const cached = new Map();
  const output = { 1: { text: "", show: console.log }, 2: { text: "", show: console.error } };
  let exports = null;
  let memory = null;
  let dead = false;
  let report = "";
  let answer = new Uint8Array(0);
  let framePending = false;
  let here = null;
  let mounted;
  const resolved = new Promise((resolve) => { mounted = resolve; });

  const words = () => new Int32Array(memory.buffer);
  const view = () => new DataView(memory.buffer);

  let byteView = new Uint8Array(0);
  let wordView = new Uint32Array(0);

  function shortAscii(start, length) {
    let text = "";
    for (let i = start; i < start + length; i++) {
      const byte = byteView[i];
      if (byte > 127) return null;
      text += String.fromCharCode(byte);
    }
    return text;
  }

  function readStr(address) {
    if (byteView.length === 0) {
      byteView = new Uint8Array(memory.buffer);
      wordView = new Uint32Array(memory.buffer);
    }
    const isStatic = wordView[(address + 4) >>> 2] === ZONTAN_STATIC_RC_HIGH;
    if (isStatic) {
      const hit = cached.get(address);
      if (hit !== undefined) return hit;
    }
    const length = wordView[(address + 8) >>> 2];
    const start = address + 16;
    const quick = length <= 24 ? shortAscii(start, length) : null;
    const text = quick ?? decoder.decode(byteView.subarray(start, start + length));
    if (isStatic) cached.set(address, text);
    return text;
  }

  function newStr(text) {
    const bytes = encoder.encode(text);
    const address = exports.web_text(bytes.length) >>> 0;
    new Uint8Array(memory.buffer, address + 16, bytes.length).set(bytes);
    return address;
  }

  function flushOutput(fd, text) {
    const stream = output[fd];
    if (!stream) return;
    const lines = (stream.text + text).split("\n");
    stream.text = lines.pop();
    for (const line of lines) stream.show(line);
  }

  function abort(text) {
    dead = true;
    for (const fd of [1, 2]) if (output[fd].text !== "") flushOutput(fd, "\n");
    window.dispatchEvent(new CustomEvent("zontanabort", { detail: text }));
  }

  function enter(name, ...args) {
    if (dead) return 0;
    report = "";
    try {
      return exports[name](...args);
    } catch (thrown) {
      if (thrown === ZONTAN_PARKED) return 0;
      if (thrown !== ZONTAN_EXITED) abort(report + String(thrown));
      return 0;
    }
  }

  function scheduleFrame() {
    if (framePending || dead) return;
    framePending = true;
    requestFrame();
  }

  function requestFrame() {
    const frame = () => {
      if (!framePending) return;
      framePending = false;
      enter("web_frame");
    };
    if (document.hidden) setTimeout(frame, 0);
    else requestAnimationFrame(frame);
  }

  function answered(flags) {
    if (flags & ZONTAN_FRAME) scheduleFrame();
    return flags;
  }

  function eventBits(event, target) {
    const toggles = event.type === "click" && target instanceof HTMLInputElement && (target.type === "checkbox" || target.type === "radio");
    return (target?.checked ? 1 : 0) | (event.shiftKey ? 2 : 0) | (event.ctrlKey ? 4 : 0) | (event.altKey ? 8 : 0) | (event.metaKey ? 16 : 0)
      | (event.type === "input" ? ZONTAN_TYPED : 0) | (toggles ? ZONTAN_TOGGLED : 0) | ((event.button ?? 0) << 8);
  }

  function deliver(event, handler, targetId, given) {
    if (dead) return 0;
    const target = event.target;
    const value = given ?? (typeof target?.value === "string" ? target.value : "");
    return answered(enter("web_event", targetId, handler, newStr(value), newStr(event.key ?? ""), eventBits(event, target), event.clientX ?? 0, event.clientY ?? 0));
  }

  function elementHandler(handler) {
    return (event) => {
      const flags = deliver(event, handler, event.target?.[ZONTAN_ID] ?? 0);
      const plain = event.button === 0 && !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey;
      if (event.type === "submit" || (flags & ZONTAN_MESSAGE && event.type === "click" && plain && event.currentTarget.localName === "a")) {
        event.preventDefault();
      }
    };
  }

  function noticeField(event) {
    const id = event.target?.[ZONTAN_ID];
    if (id && eventBits(event, event.target) & (ZONTAN_TYPED | ZONTAN_TOGGLED)) deliver(event, 0, id);
  }

  function created(id, node) {
    node[ZONTAN_ID] = id;
    nodes[id] = node;
  }

  function toSvg(node) {
    if (node.nodeType !== 1 || node.namespaceURI === ZONTAN_SVG) return node;
    const svg = document.createElementNS(ZONTAN_SVG, node.localName);
    for (const attribute of node.attributes) svg.setAttribute(attribute.name, attribute.value);
    for (const child of [...node.childNodes]) svg.append(toSvg(child));
    for (const [name, listener] of Object.entries(node[ZONTAN_HANDLERS] ?? {})) svg.addEventListener(name, listener);
    svg[ZONTAN_HANDLERS] = node[ZONTAN_HANDLERS];
    created(node[ZONTAN_ID], svg);
    return svg;
  }

  function insert(parent, node, before) {
    const svgParent = parent.namespaceURI === ZONTAN_SVG && parent.localName !== "foreignObject";
    const child = svgParent ? toSvg(node) : node;
    if (child !== node) node.replaceWith(child);
    parent.insertBefore(child, before === 0 ? null : nodes[before]);
  }

  function release(node) {
    for (let child = node.firstChild; child !== null; child = child.nextSibling) release(child);
    nodes[node[ZONTAN_ID]] = undefined;
  }

  function setAttr(node, name, value) {
    node.setAttribute(name, value);
    if (name === "value" && "value" in node && node.value !== value) node.value = value;
  }

  function setFlag(node, name, on) {
    node.toggleAttribute(name, on);
    if (typeof node[name] === "boolean" && node[name] !== on) node[name] = on;
  }

  function listen(node, handler, name) {
    const listener = elementHandler(handler);
    node[ZONTAN_HANDLERS] ??= {};
    node[ZONTAN_HANDLERS][name] = listener;
    node.addEventListener(name, listener);
  }

  function unlisten(node, name) {
    node.removeEventListener(name, node[ZONTAN_HANDLERS][name]);
    delete node[ZONTAN_HANDLERS][name];
  }

  function applyPatches(list) {
    const at = list >>> 0;
    const all = words();
    const count = all[(at + 8) >> 2];
    const word = (i) => all[((at + 16) >> 2) + 2 * i];
    let i = 0;
    while (i < count) {
      const op = word(i);
      const id = word(i + 1);
      if (op === 1) created(id, document.createElement(readStr(word(i + 2))));
      else if (op === 2) created(id, document.createTextNode(readStr(word(i + 2))));
      else if (op === 3) nodes[id].data = readStr(word(i + 2));
      else if (op === 4) setAttr(nodes[id], readStr(word(i + 2)), readStr(word(i + 3)));
      else if (op === 5) nodes[id].removeAttribute(readStr(word(i + 2)));
      else if (op === 6) setFlag(nodes[id], readStr(word(i + 2)), word(i + 3) !== 0);
      else if (op === 7) listen(nodes[id], word(i + 2), readStr(word(i + 3)));
      else if (op === 8) unlisten(nodes[id], readStr(word(i + 3)));
      else if (op === 9) insert(nodes[id], nodes[word(i + 2)], word(i + 3));
      else if (op === 10) {
        nodes[id].remove();
        release(nodes[id]);
        i += 2;
        continue;
      } else if (op === 11) {
        for (let child = nodes[id].firstChild; child !== null; child = child.nextSibling) release(child);
        nodes[id].replaceChildren();
        i += 2;
        continue;
      } else throw new Error(`zontan: unknown patch operation ${op}`);
      i += op <= 3 || op === 5 ? 3 : 4;
    }
  }

  function fetchInit(method, headers, body) {
    const init = { method, headers: headers === "" ? [] : headers.split("\n").map((line) => {
      const colon = line.indexOf(":");
      return [line.slice(0, colon).trim(), line.slice(colon + 1).trim()];
    }) };
    if (body !== "" || (method !== "GET" && method !== "HEAD")) init.body = body;
    return init;
  }

  function startFetch(id, method, url, headers, body) {
    const respond = (status, headerText, text, failure) => {
      if (!dead) answered(enter("web_response", id, status, newStr(headerText), newStr(text), failure));
    };
    let request;
    try {
      request = fetch(url, fetchInit(method, headers, body));
    } catch {
      request = Promise.reject();
    }
    request.then(
      async (response) => respond(response.status, [...response.headers].map(([name, value]) => `${name}: ${value}`).join("\n"), await response.text(), 0),
      () => respond(0, "", "", ZONTAN_UNREACHABLE),
    );
  }

  function storage() {
    try {
      return window.localStorage;
    } catch {
      return null;
    }
  }

  function wasmFrames() {
    const limit = Error.stackTraceLimit;
    Error.stackTraceLimit = Infinity;
    const stack = new Error().stack ?? "";
    Error.stackTraceLimit = limit;
    return stack.split("\n").map((line) => /wasm-function\[\d+\]:0x([0-9a-f]+)/.exec(line)).filter(Boolean).map((found) => parseInt(found[1], 16));
  }

  function callSites() {
    const section = WebAssembly.Module.customSections(module, "zontan.call_sites")[0];
    const pairs = section ? new Uint32Array(section) : [];
    const sites = new Map();
    for (let at = 0; at < pairs.length; at += 2) sites.set(pairs[at], pairs[at + 1]);
    return sites;
  }

  const env = {
    write(fd, ptr, len) {
      const text = decoder.decode(new Uint8Array(memory.buffer, ptr, len));
      if (fd === 2) report += text;
      flushOutput(fd, text);
    },
    write_fd(fd, ptr, len) {
      if (!output[fd]) return ZONTAN_NOSYS;
      flushOutput(fd, decoder.decode(new Uint8Array(memory.buffer, ptr, len)));
      return len;
    },
    read: () => 0,
    exit(code) {
      if (code !== 0) abort(report);
      dead = true;
      throw ZONTAN_EXITED;
    },
    trace(ptr, depth) {
      const sites = callSites();
      const calls = wasmFrames().map((offset) => sites.get(offset)).filter((site) => site !== undefined);
      const outermost = calls.slice(Math.max(0, calls.length - depth));
      new BigInt64Array(memory.buffer, ptr, outermost.length).set(outermost.map(BigInt));
      return outermost.length;
    },
    arg_count: () => 0,
    arg_len: () => 0,
    arg_copy() {},
    clock: (id) => BigInt(Math.round(id === 0 ? (performance.timeOrigin + performance.now()) * 1e6 : performance.now() * 1e6)),
    entropy: () => crypto.getRandomValues(new BigInt64Array(1))[0],
    sleep() {},
    web_apply: applyPatches,
    web_park() {
      throw ZONTAN_PARKED;
    },
    web_fetch: (id, method, url, headers, body) => startFetch(id, readStr(method), readStr(url), readStr(headers), readStr(body)),
    web_timer: (id, millis) => setTimeout(() => answered(enter("web_timer_done", id)), millis),
    web_focus: (node) => nodes[node]?.focus(),
    web_listen(listener, event) {
      const name = readStr(event);
      const fromScript = name.startsWith(ZONTAN_SCRIPT_EVENT);
      window.addEventListener(name, (fired) => {
        if (!fromScript) deliver(fired, listener, 0);
        else if (typeof fired.detail === "string") queueMicrotask(() => deliver(fired, listener, 0, fired.detail));
      });
    },
    web_item_get(key) {
      const value = storage()?.getItem(readStr(key));
      if (value == null) return -1;
      answer = encoder.encode(value);
      return answer.length;
    },
    web_item_set(key, value) {
      try {
        storage()?.setItem(readStr(key), readStr(value));
      } catch {}
    },
    web_item_remove: (key) => storage()?.removeItem(readStr(key)),
    web_path() {
      answer = encoder.encode(here ?? location.pathname + location.search + location.hash);
      return answer.length;
    },
    web_go(path) {
      const target = readStr(path);
      try {
        history.pushState(null, "", target);
        here = null;
      } catch {
        here = target;
      }
    },
    web_title(text) {
      document.title = readStr(text);
    },
    web_read(text) {
      const at = text >>> 0;
      if (answer.length > new Uint32Array(memory.buffer)[(at + 8) >>> 2]) return;
      new Uint8Array(memory.buffer, at + 16, answer.length).set(answer);
    },
    web_send(name, text) {
      const key = readStr(name);
      const value = readStr(text);
      if (handlers !== undefined) {
        if (Object.hasOwn(handlers, key)) resolved.then(() => queueMicrotask(() => handlers[key](value)));
      } else window.webkit?.messageHandlers?.[key]?.postMessage?.(value);
    },
  };
  for (const name of ZONTAN_FILE_IMPORTS) env[name] = () => ZONTAN_NOSYS;

  const instance = await WebAssembly.instantiate(module, { env });
  exports = instance.exports;
  memory = exports.memory;
  root.addEventListener("input", noticeField);
  root.addEventListener("click", noticeField);
  document.addEventListener("visibilitychange", () => {
    if (framePending && document.hidden) requestFrame();
  });
  enter("start");
  const afterMount = new MessageChannel();
  afterMount.port1.onmessage = mounted;
  afterMount.port2.postMessage(null);
  return { send: (name, text) => window.dispatchEvent(new CustomEvent(ZONTAN_SCRIPT_EVENT + name, { detail: text })) };
}

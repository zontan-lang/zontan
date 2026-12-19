# Web frontend: Zontan programs in the browser

Status: decided 2026-11-25 (design only; the user asked that day for a real frontend: programs that run in the
browser, build and update the page and handle events). This unfreezes wasm for the web. The work lands in the stages
of §9. Measurements in §1 were taken on main 4103c76 on the user's Mac (Apple Silicon, macOS, Chrome 158), best of
two runs; cells marked "general knowledge" were not measured here and are re-measured in stage 6.

## Decisions at a glance

| Question | Decision |
|---|---|
| UI model (Q2) | The Elm architecture as a standard module, `std.web`: a model, `update(model, msg) -> Step`, `view(model) -> Html[Msg]`. No DOM handles in user code. One generic constructor `el(tag, attrs, children)` with the tag as a string, so the module is about 30 names. |
| Program model (Q1) | `main` ends in `start(app)`, which never returns. On the web target the module stays instantiated and the host calls its exports per event and per animation frame; the page's state lives in one runtime slot. Output is flushed at the end of every call; an abort stops the page and reports its trace. |
| Now or later (Q4) | A call that answers at once is a plain call under its effect (`now_nanos`, `random_int`, `load_item`, `go`, `print`). A call that answers later is a command returned from `update`, and its answer arrives as a message (`fetch`, `after`). No `async`, no threads, no blocking. |
| Effects (Q4, Q5) | Two new effects: `web` (the page: DOM, storage, URL, title) and `js` (messages to the page's own script, stage 9). `fetch` needs `net`, `after` needs `time`. A command's constructor carries the effect, so `main`'s `uses` list still bounds what a page can do. |
| Rendering | The virtual tree is diffed in Zontan. The patches are one `List[Int]` in linear memory that names strings by address; the host applies the list in one import call per frame. Events come back through one export. |
| Interop (Q3) | About 13 new `env` imports named `web_*` and 6 exports, all over `i32` and `f64`; none of the 88 opcodes changes, so the engine runs the same module. No DOM bindings, no `externref`, no arbitrary JS call. The escape hatch is text messages to and from the page's script under `js`. |
| Rejected on the web (Q5) | `fs`, `env`, `task` and `process`, the blocking calls of `std.net`, `sleep_millis` and standard input: a build error (E0303, E0304) that names the call chain and the replacement. |
| Output (Q6) | `zontan build page.zt --target web` writes one self-contained `page.html` (host script inline, module embedded): it opens from disk. `-o page.js` writes `page.js` and `page.wasm` for an existing site. |
| Dev loop (Q6, Q7) | Native and headless: `zontan run page.zt` plays a script of events from standard input against a reference DOM written in Zontan and prints the page as HTML; `zontan test` drives a page value (`open(app).click("#add")`). No browser, no wasm, no server. |
| Tests (Q7) | Three hosts must print the same text for every `tests/web` case: the native reference DOM, the engine running the web module with that DOM as its host, and headless Chrome running the real host. Chrome is a test-only tool, and only the JavaScript host needs it. |
| Bars (Q8) | §6: counter page <= 20 KB compressed, the nine table operations <= 1.0x React and <= 1.5x hand-written JavaScript, agent eval against TypeScript with the DOM and no packages. |
| Rejected | Raw DOM bindings (Go's `syscall/js`, Rust's web-sys); a JavaScript backend; HTML template strings; `async`/`await` or stack switching (JSPI); the page in a Web Worker; Elm's subscriptions; raw HTML insertion. |

## 1. Where things stand (measured)

`--target wasm` today, after the wasm engine's stages 1-5 ([wasm-engine](wasm-engine.md)): `build` writes only
`x.wasm`, the host is the engine (`zontan run x.wasm`), Node is gone from the repository. A module exports `memory`,
`start` and `run_test`; `start` calls `main`, flushes and calls `env.exit`. Nothing can call into the module a second
time, and no import reaches a page.

| Program (`build --target wasm`) | wasm | brotli | Functions | Code / data |
|---|---|---|---|---|
| empty `main` | 4,037 B | 672 B | 4 | 127 / 3,489 |
| `print("hello")` | 4,183 B | 764 B | 6 | 228 / 3,513 |
| model, `update`, list `map`, `join`, interpolation | 15,326 B | 5,031 B | 40 | 9,137 / 5,257 |
| the same plus a `Map[Str, Int]` | 34,554 B | 10,692 B | 58 | 24,572 / 8,713 |
| the same plus `std.json` and Float formatting | 139,441 B | 41,323 B | 141 | 107,176 / 29,234 |
| the §3.2 prototype: `Html`, `Attr`, `Cmd`, `App`, a text renderer, a page driver, a 1,000-row table app | 35,645 B | 10,601 B | 85 | 25,701 / 8,097 |

- Unreached code is already absent on wasm: the backend emits only the functions reached from `main`, runtime
  included. The same program is 104 KB (empty) to 224 KB (JSON) as a native macOS executable.
- A module starts with 20 pages (1.25 MB) and grows by at least 256 pages (16 MB) per `memory.grow`.
- `clock` and `entropy` are imported in one group with `exec`, `mkdir`, `getdents` and nine others, as soon as a
  program reaches any of them; the eleven base imports (`write`, `read`, `exit`, `trace`, `arg_*`, `open`, ...) are
  always imported.
- Building the 14 nodes of a table row for 1,000 rows (14,000 nodes with two closures per row), prototype code:
  170 us native, 186 us as wasm in V8, 216 us through the engine. A full `view` of a 1,000-row page per frame is
  affordable, so the design has no memoization rule.
- Instantiating the 35.6 KB module in V8: 0.27 ms. Build time of that program: 0.11 s.
- Chrome 158 headless (`--headless --dump-dom --virtual-time-budget`) runs a self-contained HTML file with the
  module embedded as base64 from a `file://` URL and prints the resulting DOM. That is both the one-file output form
  and the browser test method of §4.

The language already expresses the whole surface. A 200-line prototype of §3.2 as an ordinary user module (generic
recursive enums with function payloads, closures in struct fields, type arguments inferred from the expected type,
a variant used as a function value, an effect on a command's constructor reaching `main` through `update`) checked
and passed its test on the first run with today's compiler. One compiler gap showed: `==` on a type that holds a
function passes `zontan check` and fails in the backend (`native backend does not support == on Html[Msg]`), though
SPEC §3 excludes functions from `==`. Stage 1 makes it a checker diagnostic.

## 2. Options

UI model:

| Option | Verdict |
|---|---|
| Elm architecture in std, diff in Zontan, patch list applied by a small host (chosen) | `update` and `view` are plain functions over values: tested natively, read as text. Value semantics makes the model update in place. The boundary is a handful of numeric imports. Prior art for the patch list: Blazor's render batches, Dioxus' binary patch interpreter. |
| Raw DOM bindings (Go `syscall/js`, Rust wasm-bindgen with web-sys) | rejected: thousands of functions over handles, every one an FFI call that the capability claim cannot bound, a `Lines`-like aliasing exception for every node, and nothing testable without a browser |
| A JavaScript backend | rejected: a third backend with its own `Int` (64-bit checked arithmetic over doubles or BigInt), its own runtime and its own goldens. Reconsider only if a size or startup bar of §6 cannot be met; the measured module sizes say it can |
| HTML template strings (`html("<li>${x}</li>")`) | rejected: escaping would depend on where the interpolation lands, which is how injection bugs are written; events have no place in text |
| Signals or fine-grained reactivity (Solid, Leptos) | rejected: needs shared mutable cells that closures write, which value semantics does not have |

Program model:

| Option | Verdict |
|---|---|
| Exports called per event, state in a runtime slot (chosen) | works in every browser that runs today's modules, and in the engine with six more exports |
| A blocking event loop inside `start`, suspended by JS Promise Integration | rejected: stack switching is not in every browser and would have to be built into the engine; a suspended `update` breaks "one message at a time" |
| The page in a Web Worker with blocking calls | rejected: needs cross-origin isolation headers for shared memory, and a blocked worker handles no event |

Later answers:

| Option | Verdict |
|---|---|
| Commands as values returned from `update` (chosen) | `update` stays a function a test can call; the pending requests of a page are data a test can read and answer |
| `async`/`await` | rejected in [direction](../direction.md) §6.4; it colours functions |
| Elm's `subscriptions(model)` | rejected: a second function to keep in step with the model. Page-level listeners are fixed at `app` time (`listen`), and `update` ignores what it does not want |

## 3. The design

### 3.1 Program model

- A page is a value `App[S, M]`: the first step, `update` and `view`. `start(app)` shows it and never returns (it
  fits any type, like `exit`), so `main` is `fn main() -> Result[Unit, Str] uses web { start(counter()) }`.
- One message is handled at a time: `update(model, msg)` runs to its end and returns the next model and the commands
  to issue. A command's answer is a later message. Nothing in user code runs between two messages.
- After a message the page is redrawn on the next animation frame: `view(model)`, a diff against the tree on screen,
  one patch list. Several messages before a frame give one redraw. Commands of a step are issued after the frame
  that shows its model, so `focus("name")` finds the element.
- The model is used linearly by the runtime (`model = update(model, msg).model`), so `update` changes it in place
  (SPEC §11).
- An abort (SPEC §6) ends the page: the model may be half updated, since unique values are changed in place. The
  runtime reports the message, location and call sites, and no later event is delivered. Reloading starts again.

### 3.2 `std.web`

| Group | Items |
|---|---|
| Types | `Html[M]`, `Attr[M]`, `Cmd[M]`, `App[S, M]`, `Page[S, M]` (opaque); `struct Step[S, M] { model: S, commands: List[Cmd[M]] }`; `struct Event { value: Str, checked: Bool, key: Str, shift: Bool, ctrl: Bool, alt: Bool, meta: Bool, x: Float, y: Float, button: Int }` |
| Tree | `el(tag: Str, attrs: List[Attr[M]], children: List[Html[M]]) -> Html[M]`, `text(content: Str) -> Html[M]`, `map_msg(html: Html[A], wrap: fn(A) -> B) -> Html[B]`, `to_html(html: Html[M]) -> Str` |
| Attributes | `attr(name: Str, value: Str)`, `flag(name: Str, on: Bool)` (`disabled`, `checked`, `hidden`, ...), `key(id: Str)` |
| Events | `on_click(msg: M)`, `on_input(make: fn(Str) -> M)` (the field's text), `on_submit(msg: M)`, `on(event: Str, handle: fn(Event) -> Option[M])` |
| Page | `step(model: S) -> Step[S, M]` (no commands), `app(first: Step[S, M], update: fn(S, M) -> Step[S, M], view: fn(S) -> Html[M]) -> App[S, M]`, `listen(app, event: Str, handle: fn(Event) -> Option[M]) -> App[S, M]` (window events: `keydown`, `popstate`, `resize`), `start(app)` uses `web` |
| Commands | `fetch(url: Str, done: fn(Result[HttpResponse, NetError]) -> M) -> Cmd[M]` uses `net`, `fetch_with(method, url, headers: List[Str], body: Str, done)` uses `net`, `after(millis: Int, msg: M) -> Cmd[M]` uses `time`, `focus(id: Str) -> Cmd[M]` uses `web` |
| Plain calls, `uses web` | `load_item(key) -> Option[Str]`, `save_item(key, value)`, `remove_item(key)` (the origin's local storage), `path() -> Str` (path, query and fragment), `go(path)` (a history entry, no reload), `set_title(text)` |
| Test driver, pure | `open(app) -> Page[S, M]`, `click(page, selector)`, `input(page, selector, value)`, `submit(page, selector)`, `fire(page, selector, event: Str, data: Event)`, `html(page) -> Str`, `text_of(page, selector) -> Str`, `requests(page) -> List[Str]`, `respond(page, status: Int, body: Str)`, `respond_error(page, error: NetError)`, `advance(page, millis: Int)`; the field `page.model` |

A whole page:

```
module main

import std.web (Html, Step, App, el, text, attr, on_click, on_input, step, app, start, fetch, open, click, input, requests, respond, text_of)
import std.net (HttpResponse, NetError)

struct Model {
    count: Int,
    name: Str,
    items: List[Str],
}

enum Msg {
    Inc,
    Named(Str),
    Load,
    Loaded(Result[HttpResponse, NetError]),
}

fn update(model: Model, msg: Msg) -> Step[Model, Msg] {
    let mut next = model
    match msg {
        Inc => next.count += 1,
        Named(name) => next.name = name,
        Load => return Step { model: next, commands: [fetch("/api/items", Loaded)] },
        Loaded(Ok(response)) => next.items = response.body.split("\n"),
        Loaded(Err(_)) => next.items = [],
    }
    step(next)
}

fn view(model: Model) -> Html[Msg] {
    el("main", [], [
        el("button", [attr("id", "inc"), on_click(Inc)], [text("Clicked ${model.count} times")]),
        el("input", [attr("id", "name"), attr("value", model.name), on_input(Named)], []),
        el("button", [attr("id", "load"), on_click(Load)], [text("Load")]),
        el("ul", [], model.items.map(fn(item) { el("li", [], [text(item)]) })),
    ])
}

fn counter() -> App[Model, Msg] {
    app(step(Model { count: 0, name: "", items: [] }), update, view)
}

fn main() -> Result[Unit, Str] uses web, net {
    start(counter())
}

test "counts and loads" uses net {
    let page = open(counter()).click("#inc").input("#name", "Ada").click("#load")
    assert page.model.count == 1
    assert page.requests() == ["GET /api/items"]
    let page = page.respond(200, "a\nb")
    assert page.text_of("ul") == "ab"
}
```

Rules:

- **Opaque types.** `Html`, `Attr`, `Cmd`, `App` and `Page` are built and read only through these functions: a
  literal or a pattern of one in user code is E0247, the diagnostic handles already have. The representation stays
  free to change, and a `Cmd` cannot be built around its constructor's effect.
- **Tags are strings.** `el("button", ...)` reads like the HTML agents know, keeps the import list short and takes
  no name from the module's namespace (`main`, `select`, `map`, `input`, `label` and `a` would all collide or
  shadow). A custom element defined by the page's script is just another tag.
- **Keys.** When every child of an element carries `key`, children are matched by key (rows move, they are not
  rewritten); otherwise by position. Two equal keys under one parent abort with both positions.
- **Events.** A handler on an element sees the browser's event as the DOM delivers it (bubbling included); `on`
  returns `None` to ignore one. `on_submit` always replaces the form's submission. A click handler on a link
  replaces the navigation for a plain primary click; modified clicks keep the browser's behaviour. No other default
  action is prevented and propagation is never stopped.
- **Inputs.** `attr("value", ...)` and `flag("checked", ...)` set the live property. After an event on a field its
  value is sent again with the next frame, so a model that refuses an edit wins over what was typed.
- **Refused content.** There is no raw HTML. A `script` element, an attribute whose name starts with `on`, and a
  `javascript:` or `data:text/html` URL in `href`, `src`, `action`, `formaction` or `xlink:href` are dropped with
  one line on stderr (`zontan: refused <script>`), like a policy denial ([capabilities](../capabilities.md) §6):
  never an abort. The check is in `std.web`, in Zontan, so the headless runs test it.
- **`Html` has no `==`** (it holds functions); tests compare `to_html` text or use the page driver.
- `to_html` is pure and works on every target: a native Zontan server can render the same `view` (no hydration).
- **Selectors** of the driver and the script: `#id`, `.class`, `tag`, and one compound of them (`button.primary`);
  the first match in document order. No match aborts, listing the ids on the page.

### 3.3 Effects

| Effect | Covers on a page |
|---|---|
| `web` | `start`, storage, `path`, `go`, `set_title`, `focus` |
| `net` | `fetch`, `fetch_with`: whatever the browser's same-origin and CORS rules let the page reach |
| `time` | `after`, `now_nanos`, `monotonic_nanos` |
| `rand` | `random_int`, `random_float`, `seed_random`, later `random_bytes` |
| `io` | `print` and `eprint` go to the console |
| `js` | messages to and from the page's script (§3.9) |

`update` is usually private, so its effects are inferred; naming it in `app(...)` charges them to the caller, and
`main` and every test that opens the page must list them (E0300 with its fix, as today). A reader of `main` sees
whether a page talks to servers (`net`) or to foreign script (`js`). Run policies do not apply to a page:
`--sandbox` and `--allow-*` with `--target web` stay a usage error, because the browser's origin rules are the
enforcement there; `zontan effects page.zt` works as for any program.

### 3.4 Tree, diff and patch list

- The runtime keeps the mounted tree: the last `view` result with a node id per node and a handler id per
  `(node, event name)`. Ids are small integers, recycled by the Zontan side.
- Diff: same kind and tag is patched in place, anything else is replaced. Keyed children: trim the common prefix
  and suffix, map keys to old positions, move only the nodes outside a longest increasing subsequence. A subtree
  that is the same object as before (a constant subtree) is skipped by address.
- A handler's closure is replaced in the table on every frame without a patch; a patch is written only when the set
  of event names on a node changes.
- The patch list is a `List[Int]`: an operation code followed by its operands. The host reads the low half of each
  word through a `Uint32Array` over `memory`, so no `Bytes` is needed.

| Operation | Operands |
|---|---|
| `CREATE_ELEMENT`, `CREATE_TEXT` | id, tag or text |
| `SET_TEXT` | id, text |
| `SET_ATTR`, `REMOVE_ATTR`, `SET_FLAG` | id, name, value or on |
| `LISTEN`, `UNLISTEN` | id, handler id, event name |
| `INSERT` | parent, id, before (0 appends; inserting a mounted node moves it) |
| `REMOVE` | id (both sides release the ids of the subtree) |
| `CLEAR` | id: removes every child (stage 7; both sides release the ids of the subtrees) |

- A string operand is the `Str`'s address. The host reads the byte length at +8 and the bytes at +16 and decodes
  UTF-8. Addresses in the data segment (tag names, attribute names, literal texts) are decoded once and cached by
  address; the tree keeps every other string alive until the list is applied, which happens inside the same call
  (a browser frame hands the list over every 8,192 words, stage 7).
  Nothing is copied into the list. (Wasm has no inline strings today; if it gains them the host decodes the tag.)
- Elements under `svg` are created in the SVG namespace by the host.

### 3.5 Host interface

All in the `env` module, next to the engine's imports, which keep their signatures. A web module imports five of
the existing ones (`write`, `exit`, `trace`, `clock`, `entropy`, each only when reached: stage 3 splits today's
import groups for the web target and leaves `--target wasm` output byte-identical) and these:

| Import | Meaning |
|---|---|
| `web_apply(list)` | apply a patch list |
| `web_park()` | called by `start` after the first frame; never returns (§3.6) |
| `web_fetch(id, method, url, headers, body)` | start a request; the answer comes through `web_response` |
| `web_timer(id, millis)` | call `web_timer_done(id)` later |
| `web_focus(node)` | focus an element |
| `web_listen(listener, event)` | a window listener, registered once at start |
| `web_item_get(key) -> text`, `web_item_set(key, value)`, `web_item_remove(key)` | local storage; 0 for a missing key |
| `web_path() -> text`, `web_go(path)`, `web_title(text)` | location and history |
| `web_send(name, text)` | a message to the page's script (stage 9) |

| Export | Called when |
|---|---|
| `start` | once; runs `main` |
| `web_text(bytes) -> text` | the host needs a `Str` to fill (an input's value, a response body); it writes the bytes at +16 |
| `web_event(handler, value, key, bits, x, y) -> flags` | a DOM or window event; `bits` packs `checked`, the modifiers and the button; flags: 1 a message was produced (the host applies the default-action rule of §3.2), 2 a frame is wanted |
| `web_frame()` | the animation frame after a wanted frame: `view`, diff, `web_apply`, then the step's commands |
| `web_timer_done(id) -> flags`, `web_response(id, status, headers, body, failure) -> flags` | a command's answer |

A message from the page's script needs no export: it is a `CustomEvent` `js:<name>` on `window`, delivered through
`web_event` with the text as the value.

Every argument is an `i32` or an `f64`; text travels as an address. `clock` keeps its `i64` result (a `BigInt` in
JavaScript). No reference types, no new opcode: the engine's subset test stays the guard.

The `web_*` intrinsics of `lib/native.zt` are lowered to these imports by the web target and to calls of the
reference DOM (§3.8) by every other target, so `std.web` itself has no target branch.

### 3.6 Between calls

- **State.** `start` stores the page (app, model, mounted tree, handler table, pending commands) as one erased
  object in a runtime slot (`keep_object`/`take_object`, as `serve` does for its handler); each export takes it,
  steps it and puts it back.
- **Leaving `start`.** `web_park` is a host function that throws a private value which the host catches around
  `start`: `main`'s frames are abandoned once. Every export begins by resetting the call depth.
- **Output.** stdout is buffered in the module as today and flushed at the end of every export; the host splits it
  into lines for `console.log`, stderr for `console.error`.
- **Abort and `Err` from `main`.** The runtime writes the report and calls `env.exit`; the host throws, marks the
  module dead, delivers nothing more, and dispatches a `zontanabort` event on `window` with the text. The `.html`
  form's shell shows that text in place of the page; the `.js` form leaves it to the site.
- **Traces.** `env.trace` maps the wasm frames of `new Error().stack` through `zontan.call_sites`, as the Node host
  did. Chrome and Firefox print module offsets; where a browser prints none (Safari), the report has the message and
  location without call sites.
- **Memory.** The web target grows the heap by 1 MB steps that double up to 16 MB, in place of the fixed 16 MB.
  Reference counts free at last use, so a long-lived page holds its live data plus free lists.
- **D2.** Data-parallel loops run sequentially on the web: there are no threads.

### 3.7 What the web target rejects

Checked by `build --target web` after the ordinary check, on `main`'s declared effects and on the calls it reaches:

| Program | Diagnostic |
|---|---|
| `main` declares `fs`, `env`, `task` or `process` | `main.zt:40:38: error[E0303]: a web page has no \`fs\`: \`read_file\` is reached through \`load_settings\` (main.zt:12:16); keep data with \`save_item\` and \`load_item\` (zontan doc std.web) (§7)` |
| a call of `std.net` (`http_get`, `connect`, `listen`, `serve`, ...) | `error[E0304]: \`http_get\` waits for its answer, and a web page cannot wait: use \`fetch(url, done)\` (zontan doc std.web) (§7)` |
| `sleep_millis` | E0304 naming `after(millis, msg)` |
| `read_line`, `read_lines`, `read_all`, `read_chunks` | E0304: `a web page has no standard input` |
| `Bytes`, `Chunks` before stage 5 | today's message of the wasm backend |

Types of `std.net` (`HttpResponse`, `NetError`) stay usable. A module that neither a page nor a server rejects can
be imported by both: a native server and its page share their record types and JSON code.

The other way round, a program that calls `start` builds for native targets and for the engine as the headless
session of §3.8; `--target wasm` refuses it and names `--target web`.

### 3.8 Output, commands and the headless session

| Command | Result |
|---|---|
| `zontan build page.zt --target web` | `page.html`: doctype, charset, a viewport of the device's width (so a phone lays the page out at its own width), the module name as title, the host script inline, the module as base64, mounted on `body`. One file that opens from disk, the web's static executable |
| `zontan build page.zt --target web -o site/page.js` | `page.js` (an ES module exporting `mount(element, handlers)`) and `page.wasm` beside it, loaded with streaming compilation; for a site with its own HTML, cache and content security policy |
| any other `-o` extension, or a policy flag | usage error |
| `zontan run page.zt` | native: the headless session below |
| `zontan run page.wasm` | the same session through the engine, on the module of the `.js` form |
| `zontan test page.zt` | native, as for any program; the driver of §3.2 needs no session |

The headless session: `start` mounts the page on the reference DOM (`lib/std/web_dom.zt`, an internal module like
`std.tls`: a node tree, the patch decoder, an HTML printer, the selector matcher, the script reader), then reads
one event per line from standard input.

```
$ zontan run main.zt <<'EOF'
click #inc
input #name Ada
click #load
respond 200 a\nb
show ul
EOF
request GET /api/items
<ul><li>a</li><li>b</li></ul>
```

| Line | Effect |
|---|---|
| `click <sel>`, `input <sel> <text>`, `submit <sel>`, `key <sel> <key>`, `fire <sel> <event>` | an event on the first match |
| `window <event> [key]`, `visit <path>` | a window event; a history move followed by `popstate` |
| `respond <status> <body>`, `drop` | answer the oldest waiting request, or fail it as unreachable |
| `wait <millis>` | advance the session's clock and fire the timers that are due, in order |
| `item <key> <text>` | preset a storage item |
| `show [<sel>]` | print the page or one element as HTML |

A frame runs after every line. The session prints `request <method> <url>` when a request starts, the program's own
output, and at the end of input the whole page when the script never said `show`. A malformed line exits 2 with its
line number. Timers run on the session's clock; storage is a map in memory; no request leaves the process. After
every frame the session compares the reference DOM with `to_html` of the new tree and aborts on a difference, so
every headless run of every program checks the diff.

No watch mode, no development server, no browser launcher: the one-file page reloads with the browser's own key.

### 3.9 Messages to the page's script (`js`, stage 9)

Built 2026-12-10 with desktop stage 4 ([desktop-shell](desktop-shell.md) §16). `send_js(name: Str, text: Str)`, a
command issued after the frame, hands text to the function the site registered under that name with
`mount(element, handlers)`; `listen_js(app, name, handle: fn(Str) -> Option[M])` receives text the script sends
with `send(name, text)`. Text only, usually
JSON: no handles, no shared memory, no call that returns a JavaScript value. It is to a page what `std.process` is
to a native program ([direction](../direction.md) §6.5, FFI row): the boundary where foreign code runs, visible as
one effect on `main`. Canvas drawing, WebSocket, clipboard, file inputs and third-party widgets go through it, or
through a custom element, until one earns a place in `std.web`.

### 3.10 Not built

Hydration of server-rendered HTML; routing helpers beyond `path`, `go` and `popstate`; memoized subtrees (`lazy`);
animation-frame subscriptions and canvas; WebSocket; binary request bodies; explicit `preventDefault` or
`stopPropagation`; Web Workers and `std.task`; several pages in one module (mount several instances); a development
server; source maps (the report already names Zontan source lines); the web target for the compiler itself.

## 4. Tests

| Layer | What runs | Where |
|---|---|---|
| App logic | `zontan test`: `update` called directly, or through `open(app).click(...)` | native, every verify |
| `std.web` itself | `zontan test std.web`: for generated pairs of trees, applying `diff(a, b)` to the DOM of `a` prints `to_html(b)`; keyed moves, the refusal rules, selector and script parsing | native, every verify |
| Headless golden | `tests/web/<case>.zt` with `<case>.script`; expected stdout in `tests/web/expected` | native on the three targets (golden kind `web`) |
| Web module | the same cases built with `--target web -o case.js`, `zontan run case.wasm < case.script`; the engine's web host serves the `web_*` imports with the reference DOM | engine on the three targets (golden kind `web_engine`); output equal to the native one |
| JavaScript host | the same cases in headless Chrome: a test page (`tests/web/harness.js`) mounts `case.js`, replays the script with real DOM events, with `fetch` and timers replaced by the script's answers, and prints the tree by the reference printer's rules (properties included, which `outerHTML` omits) | `verify.sh --mac` only (golden kind `web_browser`); a missing Chrome fails the job by name |
| Leaks | at the end of a session built with `--rc-check`, the page is dropped and the live-object count must be zero | native and engine |
| Fuzz | `tools/fuzz.zt` gains a shape that builds two random trees and checks the diff property | when stage 1 lands |

Chrome is a test-only outside tool here, as Go's `crypto/tls` is for TLS interop: it checks about 500 lines of
JavaScript against the Zontan reference. The harness loads files with `--allow-file-access-from-files`; if a Chrome
release drops that, a static file server written with `std.net` replaces it.

## 5. What it costs to build

| Part | Size (estimate) | Risk and its guard |
|---|---|---|
| `lib/std/web.zt`: types, constructors, refusal rules, diff, patch list, page state, commands | 900 lines | a wrong patch: the diff property test, the per-frame comparison of §3.8 |
| `lib/std/web_dom.zt`: reference DOM, printer, selectors, script, page driver | 700 lines | drift from browsers: the `web_browser` job compares every case |
| Checker: effects `web` and `js`, opaque types, E0303/E0304, `==` on function-holding types | 200 lines | `tests/errors` cases for each code |
| `compiler/wasm_codegen.zt`, `wasm_rt.zt`: exports, `web_*` imports, park, flush and depth per entry, import groups, heap growth | 400 lines | `--target wasm` output byte-identical (golden `same_binaries`), the engine jobs |
| `compiler/wasm_load.zt`, `lib/wasm_host.zt`: accept the web interface, the engine's web host | 300 lines | the `web_engine` job |
| `lib/web_host.js` | 500 lines of JavaScript, the only ones in the repository | the `web_browser` job; it is the web's counterpart of the syscall table |
| `compiler/zontan.zt`: `--target web`, the `.html` and `.js` writers | 150 lines | `tests/wasm_build`-style usage goldens |
| Docs: `std.web`, a `web-page` program topic, SPEC §7, §9, §10 | 300 lines | the agent eval reads only these |

## 6. Bars

| Bar | Value | Baseline |
|---|---|---|
| Same output | every `tests/web` case prints the same text natively, through the engine and in Chrome | the native headless run |
| Counter page (`page.html` of §3.2 without the fetch) | <= 60 KB, <= 20 KB brotli | prototype module 35.6 KB / 10.6 KB with a 1,000-row app; Elm and React counters are 30-45 KB compressed (general knowledge) |
| JavaScript host | <= 600 lines, <= 5 KB brotli | none |
| Start: navigation to first frame, counter page, headless Chrome | <= the same page in hand-written JavaScript + 5 ms | instantiation of 36 KB measured at 0.27 ms |
| `view` + diff, 1,000 rows, one row changed, wasm in V8 | <= 0.5 ms | `view` alone 0.19 ms |
| The nine table operations of js-framework-benchmark (create 1,000, replace, update every tenth, select, swap, remove, create 10,000, append 1,000, clear), script plus layout, geomean | <= 1.0x React (keyed, hooks) and <= 1.5x hand-written keyed JavaScript; a row over 2x hand-written is explained | measured in stage 6 with one in-page harness for all three; Elm as a reference column |
| Memory after 1,000 and 10,000 rows (wasm memory + JS heap) | <= React's | stage 6 |
| Native test of a page (`zontan test`) | no slower than any other test file of its size | today's test runner |
| Compiler binary and self-build | each <= +2% (`std.web` is embedded text; its code is only in programs that import it) | main at the branch point |
| Native and `--target wasm` programs | byte-identical before and after each stage | golden `same_binaries` |
| Agent eval (§7) | first-attempt pass rate >= the baseline's; output tokens <= 1.25x; thinking recorded | TypeScript with the DOM |

Levers held back until a bar is missed: event delegation in place of per-element listeners; cloning the previous
row's shape for long runs of similar `CREATE` operations; skipping the `view` of rows by a model version; a second,
smaller ASCII table and Float formatter for pages.

## 7. Agent eval

Four tasks, 029-032: a form with validation and derived text; a to-do list with filters, keyed rows and storage; a
table that fetches JSON, sorts, filters and shows the error state; a multi-step flow with a timer and the URL.
Hidden checks are scripts of events with expected text, judged in headless Chrome on the page each agent built, so
both languages face the same browser.

Baseline: **TypeScript with the DOM, no framework and no packages** (`tsc`, one HTML shell).

- It is what an agent writes for a browser from the platform alone, which is the rule Zontan lives under; the Go
  eval compares standard libraries the same way.
- It has the most training data of any choice, so it is the hardest baseline on the first goal.
- Go's wasm (`syscall/js`) would flatter Zontan: megabyte binaries and an API nobody writes pages with. Elm has the
  same architecture and would measure familiarity only. React needs packages; it is the speed and size reference of
  §6, not the eval baseline.

Each agent gets its language's own tools: `zontan check`, `test`, `run` (headless) and `build`; `tsc` and Node for
unit tests of pure code.

## 8. Documents to change

| Document | Change | When |
|---|---|---|
| [direction](../direction.md) glance table, §7 item 9 | browser frontends join what Zontan is for; "GUI" becomes "native GUI"; wasm is unfrozen for the web target, contracts stay frozen | with this note |
| [goals](../goals.md) | capability checklist row "Browser frontend"; dependency rows "a browser: the run environment of the web target" and "headless Chrome: development only" | with this note; the status changes per stage |
| [wasm](../wasm.md) | points here for the web target | with this note |
| SPEC §7 (effects `web`, `js`), §9 (module row), §10 (`--target web`); `lib/doc/std.web.md`, `lib/doc/web-page.md`, `lib/doc/topics`, `lib/doc/tooling.md` | the surface, as stages 1, 2, 4 and 9 land it | those stages |
| [capabilities](../capabilities.md) | the `web` and `js` rows; policy flags with `--target web` are a usage error because the browser enforces origins | stage 3 |
| [wasm-engine](wasm-engine.md) §4.2, §4.5 | the web imports and exports join the subset; the web host | stage 3 |

SPEC change policy ([direction](../direction.md) §6.4): everything here is additive (a module, two effect names, a
target, three diagnostics). No program that compiles today changes meaning or stops compiling, except one that
compares function-holding values with `==`, which already fails to build.

## 9. Stages

One session per stage, each merged on its own. Every stage keeps `verify.sh`, `verify.sh --mac` and the x86-64
golden green and leaves every native and `--target wasm` program byte-identical.

| Stage | Content | Files | Bar | Model |
|---|---|---|---|---|
| 1. `std.web` core, native | Types (opaque: E0247), `el`, `text`, attributes, events, `map_msg`, `to_html`, `step`, `app`; the refusal rules; diff and patch list; the reference DOM, printer and selectors; the driver (`open`, `click`, `input`, `submit`, `fire`, `html`, `text_of`, `page.model`); effect `web` in the checker; `==` on a function-holding type becomes a checker diagnostic; `zontan test std.web` with the diff property; the fuzz shape | lib/std/web.zt, lib/std/web_dom.zt (new), compiler/check.zt, compiler/stdlib.zt, tools/embed.zt, tools/fuzz.zt, tests/errors, SPEC.md §7 and §9 | the §3.2 program without `fetch` passes its test; diff property over 10,000 generated pairs; `view` + diff of 1,000 rows natively <= 0.5 ms; compiler <= +2% | large high |
| 2. Commands, page calls, session | `fetch`, `fetch_with`, `after`, `focus` with `requests`, `respond`, `respond_error`, `advance`; storage, `path`, `go`, `set_title`, `listen`; `start` as the headless session with its script and the per-frame comparison; golden kind `web` with `tests/web`; `lib/doc/std.web.md` and the `web-page` topic | lib/std/web.zt, lib/std/web_dom.zt, lib/native.zt, lib/runtime.zt, tests/golden.sh, tests/web (new), lib/doc | the §3.2 program and its session print the text shown; `tests/web` green natively on the three targets, also under `--rc-check` | large high |
| 3. Web target in the wasm backend | `--target web -o x.js` writes the module (the script comes in stage 4); the exports and `web_*` imports of §3.5; park, flush and depth per entry; import groups split and 1 MB heap steps for the web target only; the gate E0303/E0304; the engine accepts the interface and its web host serves it with the reference DOM; golden kind `web_engine` | compiler/wasm_codegen.zt, compiler/wasm_rt.zt, compiler/wasm_load.zt, lib/wasm_host.zt, compiler/zontan.zt, compiler/check.zt, tests/golden.sh, tests/errors, docs/capabilities.md, docs/notes/wasm-engine.md | every `tests/web` case prints the same through the engine as natively, on the three targets; `--target wasm` output identical; the engine's opcode test unchanged | large high |
| 4. JavaScript host and files | `lib/web_host.js`; the `.html` and `.js` writers; aborts, traces and console output in the browser; `tests/web/harness.js` and golden kind `web_browser` in `verify.sh --mac`; SPEC §10 and `lib/doc/tooling.md` | lib/web_host.js (new), compiler/zontan.zt, compiler/stdlib.zt, tools/embed.zt, tests/web/harness.js (new), `tools/verify.sh` | every case equal in Chrome; host <= 600 lines and <= 5 KB brotli; counter page <= 20 KB brotli; the refusal rules probed with hostile attribute values | large high |
| 5. `Bytes` on wasm | The `OBytes` constant, the `bytes_*` builtins and `print_bytes` in the wasm backend ([bytes](../bytes.md)); `std.crypto` builds for wasm and the web; the fuzzer's wasm mode keeps `Bytes`; `compiler/` itself stays `Bytes`-free | compiler/wasm_codegen.zt, compiler/wasm_rt.zt, compiler/zontan.zt, tools/fuzz.zt, tests/wasm_build | the `bytes_*` and `crypto*` cases of `tests/native` join the `wasm_engine` job; fuzz 200 cases with `Bytes` on the engine leg | large high |
| 6. Numbers | `bench/perf/web`: the table app in Zontan, hand-written JavaScript, React and Elm; one in-page timing harness read through headless Chrome; sizes, start and memory; every bar of §6 filled in here and in [goals](../goals.md) | bench/perf/web (new), bench/perf/README.md, docs/goals.md, this note | none (measurement) | mid medium |
| 7. Levers | Only for a bar stage 6 shows missed: the levers of §6 in the order the profile gives | lib/std/web.zt, lib/web_host.js, compiler/wasm_rt.zt | the missed bar met, every other bar unchanged | large high; large xhigh when the cause is not known |
| 8. Agent eval | Tasks 029-032, the Chrome judge, the TypeScript baseline, the report in [goals](../goals.md) | bench/tasks, bench harness, docs/goals.md | none (measurement) | mid medium |
| 9. Page script messages | `send_js`, `listen_js`, effect `js`, `mount`'s handler table; only when a program needs it | lib/std/web.zt, lib/web_host.js, compiler/check.zt, SPEC.md §7 | a `tests/web` case with a script-side echo equal on the three hosts | large high |

Order and overlap. Stages 1 and 2 run in order and touch no backend: they can run beside any branch that changes
the compiler (D2, the goal-4 gaps), with the usual seed refresh at merge because the embedded std changes. Stage 3
needs 2; stage 4 needs 3. Stage 5 is independent of 1-4 but rewrites the same parts of `wasm_codegen.zt` and
`wasm_rt.zt` as stage 3, so the two never run at the same time; either order works, and the second rebases. No
stage adds an opcode: if one ever does, it adds the opcode to `wasm_load.zt` and `wasm_native.zt` in the same
stage, as the engine's subset test demands. The wasm engine's stage 6 (numbers) touches only documents and may land
at any time. Stages 6 and 8 need 4 and can run at the same time on different days of a quiet machine (both drive
Chrome and time things). Stage 7 follows 6. Stage 9 was built as part of desktop stage 4 ([desktop-shell](desktop-shell.md) §16).

## 10. Stage 1 as built

Branch `web` on main 4103c76. Stage 1 is complete: `std.web`, `std.web_dom`, the checker rules, the embedded std, the
fuzz shape, SPEC and `lib/doc/std.web.md`. Not merged.

### 10.1 Numbers

| Bar | Result |
|---|---|
| `view` + diff of 1,000 rows, one row changed, native | view 318-329 us + diff 151-153 us = about 470 us (bar 500 us); select 160 us, swap 235 us (first draft: 372 + 348 us) |
| Compiler binary size (macOS arm64) | 14,119,651 B against 13,954,259 B at main: +1.19% (bar +2%) |
| Self-build time (3 runs each, `build compiler/zontan.zt`) | 5.7-6.1 s against 5.7-6.0 s: about +1% (bar +2%) |
| Diff property | 10,000 generated pairs in `zontan test std.web` |
| `zontan test std.web`, `std.web_dom` | 10 and 1 passed |
| `tests/errors` | 135 passed (five new: `e0247_web_html_literal`, `e0208_web_html_field`, `e0208_web_page_field`, `e0224_web_equality`, `e0204_web_dom_internal`) |
| Fuzz with the web shape | `sh tools/fuzz.sh 4242 40` on the Mac: 40 compared, 0 mismatched; verify seeds 1-5 x 200 compared, 0 mismatched |

### 10.2 Verification

`verify.sh` (Docker arm64): native 680/0, `--no-opt` 680/0, wasm 332/0, fuzz 5 x 200 ok, bootstrap fixed point.
`verify.sh --mac`: native 679/0, `--no-opt` 679/0, wasm 332/0. x86-64 golden: 941 pass, 0 fail. The first Docker run
failed one case, `tests/modules/unknown_std_module`, because `STD_MODULE_LIST` now names `std.web`; the expected
output was updated. The bootstrap reports that the committed seeds differ from a fresh stage2, as after any
compiler change; they were not refreshed because `compiler/` uses nothing the old seeds cannot compile.

### 10.3 Deviations from sections 3.2-3.4

- More refusals than listed: `srcdoc`, a `data` attribute that holds a URL, `<animate>` and `<set>` that target a
  URL attribute, and invalid tag and attribute names. `is_risky_tag` and `is_risky_attribute` answer with a Bool
  before the full check, and name classes are bitmasks: both are there for the perf bar.
- No closure table. Handlers are found at dispatch time along `trail(shape, tree, target)` in the current tree and
  cross-checked with the DOM through `listens` in `std.web_dom` (a mismatch aborts). Handler ids remain only for the
  LISTEN and UNLISTEN patch operations.
- `Shape` stores `keyed`; `patch_keyed` marks reused nodes in a `List[Bool]`, not a `Map`.
- Opaque types are listed in `Builtins.web`; `is_opaque_adt` includes it, so a literal is E0247. A literal that is
  E0247 discards its fields, for `Conn` and `File` too. There is no pattern-specific E0247: outside the internal
  modules `visible_fields` shows only `model`, so `Html { node }` is "no field", and `unknown_field` says "it has no
  fields you can read (§9)".
- `==`, `!=` and interpolation walk the type with `sendable` and refuse a function-holding type: "..., which holds a
  function (§3)". The effect `web` makes EFFECT_COUNT 9. `std.web_dom` is an internal module.
- `Cmd` has no constructor in stage 1, so printing a `Step` or a `Cmd` can show `NoCommand`.
- Programs that import `std.web` are native-only until stage 3 (`object_address` and `object_at` do not exist on
  wasm): `tests/golden.sh` skips the `wasm:web` and `wasm:web_dom` std tests and treats doc programs that import
  `std.web` as native-only.

### 10.4 Open points

- `contains[T]` (the `AnyType` builtin) on a type that holds a function is still a backend failure, not a checker
  diagnostic. Known gap.
- Compiler trap found while meeting the bar: `for i in range(common, now.len()) { shapes = shapes.push(..) }` is
  lowered to an unconditional `reserve(shapes, 0)`, and a reserve of 0 on a shared list still copies it
  (`dup_items`, `list_reserve_items`). Here that copied the shared `olds` list on every call; the loop is now guarded
  by `if now.len() > common`. A compiler fix (skip the reserve when the count is 0) belongs to a later compiler stage.
- At merge: rebase on main (other branches in flight: d2s1r, memsafe, xplat); main has moved to 712ce63 with the seed
  chain rule, so decide there whether the embedded std change makes this a refresh point (`bootstrap/chain.sh`).

## 11. Stage 2 as built

Branch `web` on main df5aa1b. Stage 2 is complete: commands, page calls, window listeners, the headless session,
golden kind `web`, the leak fixture, `lib/doc/std.web.md`, the `web-page` topic and the SPEC row. Not merged.

### 11.1 Numbers

| Bar | Result |
|---|---|
| The §3.2 program and its session | prints `request GET /api/items` and `<ul><li>a</li><li>b</li></ul>`, as shown (`tests/web/counter`); its test passes |
| `tests/web` natively on the three targets | pass on Linux arm64 (Docker), macOS arm64 and Linux x86-64: `counter`, `todo`, `bad_line` and the `std.web` tests |
| Leaks (in place of `--rc-check`, see 11.2) | `tests/leak/web_page_leak.zt` (input, click, fetch, respond, timer, storage per round): peak 1,904 KB at 1,000 and at 4,000 rounds |
| `zontan test std.web` | 14 passed (four new: commands, window listeners, storage/path/title, script lines) |
| Doc programs | `lib/doc/web-page.md` (3 tests) and `lib/doc/std.web.md` pass `zontan test`; the session output in `web-page` is pasted from a run |
| Compiler binary size (macOS arm64) | 14,628,035 B against 14,561,859 B at main df5aa1b: +0.45% (bar +2%); eight `tests/native` programs build byte for byte as at main |

### 11.2 Deviations from sections 3.1-3.8

- **Two intrinsics.** Stage 2 was to touch no backend; it adds two names to `std.native` and about 20 lines to
  `compiler/codegen.zt` (the x86-64 target translates its output): `web_slots()`, a one-word table in `.bss` reserved only
  when a program calls it (every other program builds byte for byte as before, as with `tls_slots` in TLS T5), and
  `web_print(s)`, the `print` routine without the `io` effect. The slot holds the origin (storage, path, title,
  session flag) as a kept object, because `load_item`, `path`, `go` and `set_title` are plain calls made inside
  `update`, where no page is in reach. `web_print` lets the session's lines and the program's own `print` share one
  buffer, so they come out in order. Stage 3 lowers both on the web target (`web_item_*`, `web_path`, `web_go`,
  `web_title`; `web_print` is `print`).
- **`start` returns `Result[Unit, Str]`**, not any type: natively it returns `Ok(())` at the end of the script,
  which saved an exit intrinsic; on the web it never returns (`web_park`). A malformed script line makes it return
  `Err("script line N: ...")`, so the program exits with 1, not 2.
- **No `--rc-check`.** The compiler has no such flag; leaks are checked by
  peak RSS over rounds (`tools/leak_check.sh`, `tests/leak`). The bar "also under `--rc-check`" became the page
  fixture above.
- **Two more driver names**: `window(page, event, data)` and `visit(page, path)`, so tests reach window listeners
  and `popstate` without a session. A window listener also gets an element's event after the element's handlers,
  as in the DOM, where the event bubbles to `window`.
- **The session prints more**: `go <path>` and `title <text>` when the page calls them (only in a session, never in
  `zontan test`). Blank lines and lines starting with `#` are skipped; text arguments take the escapes `\n`, `\t`
  and `\\`. `drop` fails the oldest request with `Unreachable(url)`.
- **`item` sets storage for later reads only**: `main` builds the app (and its first model) before `start` reads the
  script. A test sets storage before `open` instead (`web-page` does).
- **`focus` does nothing natively** (no focus state in the reference DOM); stage 3 sends `web_focus`.
- `fetch_with` upper-cases the method. `after` with a negative delay waits 0 ms; `advance` by a negative amount
  aborts. Timers due at the same time fire in issue order; a timer issued while `advance` runs fires in the same
  call when it falls due within it.
- `Cmd` now holds functions, so `Step` has no `==` and no text form (the `NoCommand` printing of stage 1 is gone).
- Golden kind `web` runs on the native targets of `tests/golden.sh` (Linux and macOS); the x86-64 golden script
  (`zt-x64-golden/run.sh`) gained `tests/web` with each case's `.script` as stdin.

### 11.3 Verification

`verify.sh` (Docker arm64): native 697/0, `--no-opt` 697/0, wasm 334/0, fuzz 5 x 200 ok, bootstrap fixed point.
`verify.sh --mac`: native 696/0, `--no-opt` 696/0, wasm 334/0. x86-64 golden: 1,050 pass, 0 fail. The first Docker
run failed one case, `tests/modules/unknown_std_module`: `import std.http (fetch)` now got a fix to `std.web`,
because `std.web` exports `fetch`. That fix is wrong (a page command is not an HTTP client, and the hint already
points at `http_get`), so the checker gives no `std.web` fix for an HTTP- or TLS-like module name; the expected
output is unchanged, and `import std.https (http_get)` still gets its fix to `std.net`. The seeds were not
refreshed, as in stage 1.

### 11.4 Open points

- Stage 3 lowers `web_slots` state and `web_print` on the web target, and decides whether `item` lines may run
  before `main` (a pre-read of the script) if a program needs storage in its first model during a session.

## 12. Stage 3 plan

Branch `web` on main df5aa1b + stage 2. Decisions taken before the code (deviations from §3.5-§3.7 are marked).

- **One branch point, folded at lowering.** `web_hosted()` (std.native) is a constant: `lower_web_program` lowers
  only the `then` branch of `if web_hosted() { a } else { b }`, every other lowering only `b`. `std.web` keeps its
  native session and driver untouched in `b`; the hosted path is new code in `a` (`start`, the five origin calls).
  Native programs and `--target wasm` programs never see a `web_*` import intrinsic.
- **Page state.** `start` mounts with the differ (no reference DOM in the module), keeps the page (`Hosted[S, M]`) and
  one erased record of closures in `web_slots`, sends `web_listen` for each window listener, then `web_park()`.
  The export entries (`std.web`'s `web_text_entry`, `web_event_entry`, `web_frame_entry`, `web_timer_entry`,
  `web_response_entry`, non-generic) are lowered as extra roots on the web target and take the closures from the
  slot.
- **Exports** (each resets the depth, runs its entry, flushes stdout): `web_text(length) -> text`,
  `web_event(target, handler, value, key, bits, x, y) -> flags` (**changed**: `target` added so the module knows
  which field was typed or toggled; bits: 1 checked, 2 shift, 4 ctrl, 8 alt, 16 meta, 32 typed, 64 toggled,
  button << 8; handler 0 is a field notice with no listener, a negative handler is window listener `-handler - 1`),
  `web_frame()`, `web_timer_done(id) -> flags`, `web_response(id, status, headers, body, failure) -> flags`
  (failure 0, or 1 for `Unreachable(url)`). flags: 1 a message, 2 a frame is wanted.
- **Imports** (**changed**: text answers by length, then `web_read(text)` fills the bytes, so no import calls an
  export): `web_apply`, `web_park`, `web_fetch(id, method, url, headers, body)`, `web_timer(id, millis)`,
  `web_focus(node)`, `web_listen(listener, event)`, `web_item_get(key) -> length or -1`, `web_item_set`,
  `web_item_remove`, `web_path() -> length`, `web_go`, `web_title`, `web_read(text)`. The module flushes stdout
  before each `web_*` import, so host lines and program lines keep their order.
- **Import groups are not split** (**changed**): a web module keeps today's eleven core imports and the conditional
  host group, so the import indices and `--target wasm` stay as they are; the web imports follow them. The JavaScript
  host (stage 4) stubs the file imports. Revisit only if the size bar of stage 6 needs the bytes.
- **Heap**: the web target starts with the data plus 16 pages (1 MB) and grows by 16 pages doubling up to 256.
- **Engine.** A new intrinsic `wasm_call(export, args) -> Int` calls an export of the web list with up to seven
  arguments (each in `x_i` and, for `f64` parameters, `d_i`). `lib/wasm_host.zt` gains `env_web_*`, rooted only for a
  module that imports `web_apply`; `env_web_park` runs the script of §3.8 against `std.web_dom` (events bubble along
  the reference DOM's parents, then window listeners; one `web_frame` per line and per fired timer), prints what the
  native session prints, then exits 0. Reentrant: the exports run on top of `main`'s abandoned frames.
- **Driver and gate.** `build --target web [-o x.js]` writes `x.wasm` (the `.js`/`.html` writers are stage 4).
  E0303/E0304 in a web gate after the check; `--target wasm` refuses a program that reaches `start` and names
  `--target web`; policy flags with `--target web` are a usage error.
- **Wasm for `std.web` itself**: `object_address`, `object_at`, `keep_object`, `take_object`, `web_slots`,
  `web_print` in the wasm backend, so `wasm:web` and `wasm:web_dom` join the golden.

## 13. Stage 3 as built

Commits d3e6dd5 (hosted path in std.web, web imports and exports in the wasm backend, engine `wasm_call`), ba83bd1
(driver, gate) and the stage-3 close (engine web host, golden, heap, docs) on branch `web`.

What exists:

- `build --target web [-o x.js]` writes `x.wasm` (default `<stem>.wasm`); `--test`, policy flags and other `-o`
  extensions are usage errors (exit 2); a `main` that never reaches `start` is refused (exit 2); `--target wasm`
  refuses a program that reaches `start` and names `--target web`.
- `compiler/web_gate.zt`: E0303 on each of `main`'s declared `fs`, `env`, `task`, `process`; E0304 on each call of a
  std.net wait (`http_get`, `connect`, `listen`, `serve`, `read`, `write`, ...), `sleep_millis` and the stdin reads,
  at a site in a user module. Goldens `tests/capabilities/web_*`.
- Engine host (`lib/wasm_host.zt`, `env_web_*`, rooted only for a module importing `web_apply`): see
  [wasm-engine](wasm-engine.md) §4.5. The script helpers (`split_word`, `unescape`, `needs`, `whole_number`,
  `SCRIPT_COMMANDS`) moved to `std.web_dom` as pub, with `parent_of` and `handler_of`, so the native session and the
  engine host parse one way and print the same errors.
- Golden kind `wasm_engine web <case>`: each `tests/web` case built `--target web` and run through the engine
  against the native expected files; `std web` and `std web_dom` run on the wasm-target golden too, and doc programs
  importing `std.web` are no longer native-only there.
- Heap: a web module starts with its data plus 16 pages; `bump` grows by the larger of what is needed and
  min(current pages, 256), so growth doubles up to 16 MB steps (no new opcode: the current size is `HEAP_END`).
  `--target wasm` keeps its fixed 256-page step.

### 13.1 Deviations from section 12 and 3.7

- E0303 names the effect on `main` only, without the "reached through `f` (main.zt:12:16)" part of §3.7: once the
  effect is removed from `main`, the checker's E0300 points at each call that needs it.
- E0304 ignores call sites inside std modules (std.web's own native session reads stdin, but the hosted lowering
  never reaches it).
- A focus command is a no-op in the engine host, as in the native session.

### 13.2 Numbers and verification

| Bar | Result |
|---|---|
| Same output, native and engine | `tests/web` counter, todo and bad_line: stdout, stderr and exit identical to the native expected files |
| Native and `--target wasm` programs byte-identical | 434 of 434 builds (`tests/native`, `--target wasm` and `--target macos-arm64`) identical to df5aa1b's compiler |
| Compiler size (linux-arm64) | 14,467,712 B vs 14,267,824 at df5aa1b: +1.40% (bar +2%) |
| Heap growth | a page that keeps 600,000 strings (about 40 MB) runs through the engine with the native output |

Verify (2026-11-26, 0f2e338): Docker `verify.sh` ok (native 707/0, `--no-opt` 707/0, wasm golden 335/0, fuzz seeds 1-5 x 200, 0 mismatched); `verify.sh --mac` ok (706/0, 706/0, wasm 335/0); x86-64 golden 1052 pass, 0 fail (includes `tests/web` cases and `std.web`, `compiler.web_gate`, so the x86-64 translation of `fmov_to_d` is exercised).

## 14. Stage 4 as built

Commits 08586cc (host, writers, Chrome job), c3044e7 (page title, `-o` refusal, `web_page` job, abort case) and
6664c4c (hostile case, `write_fd` fix) on branch `web4`.

What exists:

- `lib/web_host.js` (325 lines, 3,356 B brotli): mounts the module, applies the patch list to the real DOM, routes
  events, `fetch` (pass-through to the page's `fetch`), storage, `path`, `go`, `set_title`, timers and focus.
- `build --target web` writes `<stem>.html` by default, or `-o x.html`: one file holding the host script, the abort
  shell and the module. `-o x.js` still writes `x.js` plus `x.wasm`. The title is the root module's name.
- `compiler/web_page.zt` builds the page text; embedded host script in `compiler/stdlib.zt`, regenerated with
  `bin/zontan run tools/embed.zt`.
- Golden kinds `web_page` (the `.html` smoke job) and `web_browser` (every `tests/web` case in headless Chrome
  through `tests/web/browser`, in `verify.sh --mac`); the hosted expected files are in `tests/web/expected/hosted`.
- `tests/web/hostile`: every refusal of std.web on frame 1 and through the diff, with escaped text in title, link
  text and `<style>`; same stdout and stderr natively, in the engine and in Chrome.

### 14.1 Deviations from section 9

- `-o x.html` and the `.html` default were added (§9 named only `x.js`); `-o *.html` or `-o *.js` on any other
  target is a usage error naming `--target web`.
- The abort and trace output in a browser follows the engine's lines; the abort shell shows the message and the
  frames the user's code produced.
- The page title comes from the root module's name (found when the counter page showed the file path).
- The engine's `emit_call` lost a floating-point chain at the trace site (a codegen cut for the web host); no
  compiler output changed.
- Found by the hostile case: the host stubbed `write_fd` with ENOSYS, so `sys_write` output (the refusal lines of
  `report_refusal`) never reached the console. fd 1 and 2 now go to the console through `flushOutput`; other fds
  stay ENOSYS.

### 14.2 Numbers and verification

| Bar | Result |
|---|---|
| Host <= 600 lines, <= 5 KB brotli | 325 lines, 3,356 B |
| `--target wasm` and native programs byte-identical to 82c4021 | 464 of 464 builds of `tests/native` (macos-arm64 and wasm) identical to 82c4021's compiler; the 30 wasm refusals (`Bytes`, streams) print the same message |
| Counter page <= 20 KB brotli | MISSED: counter.html 176,948 B / 48,449 B brotli; its wasm 123,769 / 32,893; one-button page 115,471 / 31,145. Stage 7 |
| Compiler size <= +2% (linux-arm64) | 14,488,888 B vs 14,467,712 at 82c4021: +0.15% (vs 14,267,824 at df5aa1b: +1.55%) |

Verify (2026-11-26, 6664c4c plus docs): Docker `verify.sh` ok (native 713/0, `--no-opt` 713/0, wasm golden 336/0, fuzz seeds 1-5 x 200, 0 mismatched); `verify.sh --mac` ok (718/0, 712/0, wasm 336/0, includes `web_browser` and `web_page`); x86-64 golden 1058 pass, 0 fail.

## 15. Stage 6 as built

Date 2026-11-26, Apple M4 Pro, Chrome 158.0.8127.37 headless, main at 61220cf. Method, tables and the exact build of
the four apps are in [bench/perf/README.md](../../bench/perf/README.md) (section "Web"); this section keeps the
verdict per bar and the profile of each miss. No compiler, std or host code changed.

What was built: `bench/perf/web` with `zontan/table.zt` (std.web, keyed rows, `zontan test` passes), `js/`, `react/`,
`elm/`, the in-page harness `bench.js`, the start harness `start.js`, `serve.zt` (the stage 4 static server plus the
two cross-origin isolation headers, so `performance.now()` has 5 us resolution and
`measureUserAgentSpecificMemory` works), `run.sh` and `report.js`. React 18.3.1, Elm 0.19.1 (installs and builds
without trouble, so the Elm column is present) and terser 5.36.0 are in `~/.cache/zontan-native/web-bench/`. The four
pages print the same table digest after the same script.

### 15.1 Bars

| Bar | Result | Verdict |
|---|---|---|
| Host <= 600 lines, <= 5 KB brotli | 325 lines, 3,356 B (stage 4) | met |
| Counter page <= 60 KB raw, <= 20 KB brotli | 165,362 B raw, 45,554 B brotli (React 143,005 / 40,374; Elm 16,853 / 5,898; hand-written 335 / 148); x.js + x.wasm 3,413 + 31,206 B brotli | MISSED, 2.8x and 2.3x |
| Start, counter page: <= hand-written + 5 ms | shown median 17.93 ms vs 4.95 ms (+13.0 ms); minimum 9.85 vs 2.48 ms (+7.4); React 10.05, Elm 5.76 | MISSED |
| `view` + diff, 1,000 rows, wasm in V8, <= 0.5 ms | 0.71 ms (two rows change) | MISSED |
| Nine operations, geomean <= 1.0x React | 1.12x | MISSED |
| Nine operations, geomean <= 1.5x hand-written | 2.73x (React 2.43x, Elm 1.94x) | MISSED |
| Memory <= React's (wasm memory + JS heap) | 1,000 rows: 6.1 vs 2.8 MiB; 10,000 rows: 57.6 vs 16.1 MiB | MISSED by this definition |
| Same, by `measureUserAgentSpecificMemory` | 1,000 rows: 1.9 vs 3.6 MiB; 10,000 rows: 13.7 vs 24.2 MiB | met, but see 15.3 |

Per operation, Zontan against hand-written JavaScript: create 1,000 1.40x, replace 1.76x, update every 10th 1.41x,
append 1.72x, create 10,000 1.43x, which are all under 2x; over 2x: swap 2.96x, remove 3.04x, clear 3.61x and select
(1.06 ms against 0.03 ms). Against React Zontan is ahead on swap (0.19x: React moves 1,000 memoised rows) and create
10,000 (0.73x) and behind on the other seven (1.20x to 3.18x, remove 1.98x).

### 15.2 Profiles of the misses

- **Rows over 2x (select, remove, swap, clear).** The hand-written page does constant work for these (one class name,
  one `splice`, two `insertBefore`, `textContent = ""`); Zontan builds the `Html` tree of all 1,000 rows, diffs it and
  applies the patches. `view` + diff alone is 0.71 ms of the 1.06 ms of a select, so the model-side cost of a
  one-row change is about two thirds of the operation; the rest is the click through the host, the patches and the
  layout. Remove and clear add the keyed diff's removals; clear removes 1,000 nodes one by one through `web_apply`
  (3.61 ms against 1.00 ms for dropping the table body). The levers held back in section 6 aim here: skipping the
  `view` of rows by a model version, cloning rows, event delegation.
- **Create, replace, update, append (1.4x to 1.8x).** All of the per-row work is JavaScript-side in the other three
  (one template clone), and in Zontan it is a `Row`, a five-node `Html` subtree, a patch list entry per node and one
  `createElement` or `createTextNode` call across the wasm boundary per node. The table app also builds three
  25/11/13-string list literals per label (`adjectives()`, `colours()`, `nouns()`: constants may not be lists, E0235),
  which is application cost that the other versions do not pay; its share of the 139 ms for 10,000 rows was not
  measured.
- **Counter size.** `x.wasm` is 114,957 B: code 92,848 B in 146 functions, data 18,194 B, name and call-site
  custom sections about 2.9 KB. By function name about 75 KB of the code is std.web (largest: `patch_keyed` 12.3 KB,
  `patch_props` 8.8 KB, `create` 6.5 KB, `patch_children` 4.3 KB, `patch_events` 3.8 KB, `props_of` 3.5 KB,
  `is_url_attribute` 3.4 KB, `element_refusal` 3.0 KB, `hosted_event` 2.9 KB, `patch` 2.5 KB, `check_keys` 2.1 KB);
  the runtime helpers (overflow, bounds and error messages, map insert, string pieces) are the other 18 KB.
  The driver, the reference DOM and the printer are not in the page (tree shaken), so what remains is the keyed diff,
  the patch list producer, and the refusal rules, all instantiated for the message type. The `.html` is 11 KB larger
  in brotli than the two files because base64 does not compress.
  React's counter is 40 KB brotli, so the 20 KB bar was set below every framework in the comparison except Elm.
- **Start.** Fresh page, separate files: import to first frame 3.5 ms (compile 1.0 ms, instantiate 0.07 ms, `start` and
  first view 1.2 ms). The self-contained page adds decoding the base64 (`Uint8Array.from(atob(...), fn)`: 3.3 ms
  median for 115 KB) and parsing 165 KB of text; together about 7 ms of the 7.4 ms minimum gap. The 13 ms median gap
  is larger because the first frame sometimes lands after a vsync (first paint medians are 28.2 against 13.3 ms,
  quantised by the 16.7 ms frame).
- **`view` + diff 0.71 ms.** Measured as `web_frame` minus time inside `web_apply` for 1,000 rows. The earlier 0.19 ms
  was `view` alone; the diff of 1,000 keyed rows (`patch_keyed`, `check_keys`) is the remaining 0.5 ms.
- **Memory.** After 10,000 rows the Zontan instance holds 52 MiB of wasm memory (5.0 MiB after 1,000) against a JS
  heap of 5.6 MiB; React's JS heap is 16.1 MiB. The 1 MB heap steps and the allocator's high-water mark after
  `Run` replaced 10,000 rows (old and new tree alive during the diff) set that size.

### 15.3 What the numbers do not settle

- `measureUserAgentSpecificMemory` attributes 13.7 MiB to the whole Zontan page after 10,000 rows although the wasm
  memory is 52 MiB long: pages the allocator never touched are not resident, but Chrome's attribution of wasm memory
  was not checked here. The bar names the sum of wasm memory and JS heap, which is missed; the resident figure may
  well be below React's. A resident-set measurement of the renderer process would settle it.
- `select` of the hand-written page (0.03 ms) is near the timer's noise and its ratio (30x) is not meaningful; the
  absolute 1.06 ms is.
- Paint is not in the operation times; a table of 10,000 rows spends most of its time there for all four.

### 15.4 Stage 7

All five performance bars are missed, so stage 7 has work. By the profiles, in order: the `view` + diff cost of
unchanged rows (select, remove, swap, clear and the 0.71 ms bar) with the section 6 levers; page size and start
(drop the unused diff paths per page, a binary form of the module in the `.html` instead of base64 and
`Uint8Array.from`); allocator high-water for 10,000 rows. The two bars with a measurement-definition question
(memory, start median) need a decision before they drive work: see 15.3. Stage 7 as built: section 16.

## 16. Stage 7 as built

Date 2026-11-27, Apple M4 Pro, Chrome 158.0.8127.37 headless, branch `web7` on main 62175df, bench run on 85ee9b3.
Method and tables: [bench/perf/README.md](../../bench/perf/README.md), "Stage 7". Written for whoever picks up the
remaining misses; purpose, scope and verdicts first, then the size and memory analysis.

What was built, by commit:

- 0307707 `lazy(view, arg)` in std.web: a view node that is rebuilt only when its argument changes (compared with `==`),
  so unchanged rows cost no `view` and no diff. Footgun: the argument must hold everything the view reads; reading
  other model state inside a lazy view shows stale output. Documented in `lib/doc/std.web.md`.
- d543d05 the differ works in place on the previous tree, a CLEAR patch op drops a whole child list in one host call,
  host strings are passed without copies.
- 2696c64 the `.html` carries the module as mapped text (a text-safe encoding the page maps back to bytes), not base64.
- a3a029f unmade-variant fold, web only: constructors that no program path builds are folded away, which lets the
  match arms that handle them go.
- a4f7468 idle web entries (`hosted_timer`, `hosted_response` and similar, when the program never starts them) are
  dropped, plus web-only local compaction of function bodies (`compiler/wasm_compact.zt`: renumbered locals,
  `local.tee` and drop folding). Runs only when `user.web_entries` is non-empty, so native and plain wasm output do not
  change. Counter, brotli: wasm 25,233 -> 20,912 B, page 31,063 -> 26,047 B.
- 85ee9b3 hosted frames hand the patch list over every 8,192 words (`flush_long_ops` in `lib/std/web.zt`, called from
  `emit2/3/4`), so the op buffer no longer grows by doubling. Test `tests/web/many` crosses the chunk size and is equal
  on native, the engine and Chrome.
- 36afc03 the CLEAR row and the hand-over size in the op table of section 3.

### 16.1 Bars

| Bar | Stage 7 | Stage 6 | Verdict |
|---|---|---|---|
| Host <= 600 lines, <= 5 KB brotli | 3,608 B brotli | 3,356 B | met |
| Counter page <= 60 KB raw, <= 20 KB brotli | 110,669 B raw, 27,592 B brotli (React 143,005 / 40,374; Elm 16,853 / 5,898) | 165,362 / 45,554 | MISSED, 1.8x and 1.4x (was 2.8x, 2.3x) |
| Start, counter page: <= hand-written + 5 ms | shown median 3.83 ms vs 2.55 (+1.3); min 3.41 vs 2.23 | +13.0 ms | met |
| `view` + diff, 1,000 rows, <= 0.5 ms | 0.097 ms | 0.71 ms | met |
| Nine operations, geomean <= 1.0x React | 0.81x | 1.12x | met |
| Nine operations, geomean <= 1.5x hand-written | 1.90x (React 2.33x, Elm 2.07x) | 2.73x | MISSED |
| Rows over 2x hand-written | only select: 0.42 ms against 0.03 ms (timer noise on the hand-written side) | swap, remove, clear, select | met in absolute terms |
| Memory <= React's (wasm memory + JS heap) | 1,000 rows 6.2 vs 2.8 MiB; 10,000 rows 41.7 vs 16.1 MiB | 6.1 vs 2.8; 57.6 vs 16.1 | MISSED |
| Same, by `measureUserAgentSpecificMemory` | 1,000 rows 1.9 vs 3.6; 10,000 rows 13.8 vs 24.2 | 1.9 vs 3.6; 13.7 vs 24.2 | met |

Per operation against hand-written JavaScript: create 1.23x, replace 1.35x, update 1.30x, select 14.0x (0.42 ms
absolute, was 1.06), swap 1.85x, remove 1.82x, create 10,000 1.22x, append 1.35x, clear 1.90x. Against React Zontan is
ahead on swap (0.13x), create 10,000 (0.55x), clear (0.82x) and replace (0.99x), behind on the other five (1.05x to
1.42x).

Compatibility (2026-11-27): the 236 programs of `tests/native` built with `--target macos-arm64` and `--target wasm`
by this branch and by main 62175df: 470 builds, every output byte-identical, and the 31 programs that `--target wasm`
refuses (Bytes, files, crypto) are refused by both with the same exit code. Compiler binary (macos-arm64) 15,205,587 B
against 15,086,067 B: +0.79% (bar +2%). Self-build 6.1-6.6 s on both, no measurable change.

### 16.2 Size and memory analysis

Size, counter page 31,063 B brotli after the entry drop (before compaction): host JS about 3.6 KB, wasm 25.2 KB,
about 2.2 KB cost of the mapped-text embedding. Wasm by section (brotli): code 21.9 KB, data 1.9 KB (15.5 KB raw, mostly
zeros and about 300 abort-site location strings), the rest under 0.6 KB. Code opcode mix: `local.get` 30%, `i64.const`
15%, `local.set` 13%, `i64.load` 9%, `i32.wrap_i64` 6% (every memory access wraps an i64 address), `i64.store` 5%;
4,860 local references need two-byte LEBs (5,875 locals over 133 functions); 1,316 adjacent set/get pairs, 604 of
them single-use.

Levers measured by simulation before building: renumbering locals -2.1 KB brotli, `tee`/drop another -2.1 KB (both
built in a4f7468); outlining the 30-byte reference-count decrement (366 sites, 26 drop functions) saves 7.5 KB raw but
0.9 KB brotli and adds a call per decrement: not worth it. Making `start_hosted` store timers and requests as the
command values and match on them would let the unmade pass fold `hosted_timer` / `hosted_response`: about 0.4 KB
brotli, not done.

Memory: the 10,000-row frame grew `differ.ops` by doubling, and the outgrown 1, 2, 4 and 8 MiB buffers stayed on the
allocator's free lists (about 15 MiB found by a free-list census). Chunked hand-over (85ee9b3) removed that: table with
10,000 rows, wasm memory 52 -> 36 MiB, allocator high-water 43.3 -> 29.4 MiB; 1,000 rows high-water 4.9 -> 3.4 MiB
(wasm memory still 5.0 MiB because it grows in steps). The live heap after 10,000 rows is 27.9 MiB, about 100 objects of
16-48 B per row (`Html` and shape structs, one-element and empty lists; empty lists are only about 17 per row, 2.7 MB).

### 16.3 What is left

- Memory by wasm + JS heap needs a different tree representation (fewer, larger objects per row); not a stage 7 change.
- Counter page 27.6 KB against 20 KB: i64 addressing (memory64 is not in Safari, so a 32-bit address form in the
  backend), the size of std.web itself (`patch_props` 8.9 KB, `build` 7.4 KB, `patch_children` 6.5 KB), host JS
  minification (about 0.3-0.5 KB).
- Geomean 1.90x against 1.5x hand-written JavaScript: the per-row `Html` allocations above, and the cost of one host call
  per created node.

Verify (2026-11-27, 827ba55): golden with `ZONTAN_WEB_BROWSER=1` 743 passed, 0 failed (macOS); Docker `verify.sh` ok (735/0); `verify.sh --mac` ok (735/0); x86-64 golden 1080 pass, 0 fail. Seeds refresh at merge (chain rule).

## Sources read and not opened

Read: SPEC of this repository. Named as prior art in the design table, with no record of what was read of each: Elm's architecture, Blazor's render batches, Dioxus' patch interpreter. The React comparison in the stage 7 numbers is a measurement, not a reading of its source. No record of any implementation code opened; none is ported.

# std.web

```
import std.web (Html, Attr, Cmd, Step, App, Page, Event, el, text, lazy, attr, flag, key, on_click, on_input, on_submit, on, map_msg, to_html, step, app, listen, start, fetch, fetch_with, after, focus, load_item, save_item, remove_item, path, go, set_title, open, click, input, submit, fire, window, visit, requests, respond, respond_error, advance, html, text_of, send_js, listen_js, message_js, sent_js)
```

A page in the Elm architecture: a model, `update(model, msg) -> Step` and `view(model) -> Html[Msg]`. `main` ends in
`start(app)`. Natively, `zontan test` runs pages through the driver and `zontan run` as a headless session that
plays an event script; `zontan build --target web` writes the page for a browser. A whole program is in
`zontan doc web-page`.

| Item | Meaning |
|---|---|
| `Html[M]`, `Attr[M]`, `Cmd[M]`, `App[S, M]`, `Page[S, M]` | Opaque: built and read only through the functions below (a literal or a field of one is E0247 or E0208); `page.model` is the one readable field |
| `struct Step[S, M] { model: S, commands: List[Cmd[M]] }` | What `update` returns; `step(model)` has no commands |
| `struct Event { value, checked, key, shift, ctrl, alt, meta, x, y, button }` | What `on` handlers see; `value` and `checked` come from the target field |
| `el(tag: Str, attrs: List[Attr[M]], children: List[Html[M]]) -> Html[M]` | An element; the tag is a string (`"button"`, `"li"`, a custom element) |
| `text(content: Str) -> Html[M]` | A text node |
| `lazy(view: fn(A) -> Html[M], arg: A) -> Html[M]` | `view(arg)`, skipped in a frame when the same named function and an `==` argument stood at that place in the last frame |
| `attr(name: Str, value: Str) -> Attr[M]` | An attribute; `value` sets the live property of a field |
| `flag(name: Str, on: Bool) -> Attr[M]` | A boolean attribute (`checked`, `disabled`, `hidden`); `false` leaves it out |
| `key(id: Str) -> Attr[M]` | Matches children by key instead of position when every child has one |
| `on_click(msg: M)`, `on_submit(msg: M)` | A handler that always gives `msg` |
| `on_input(make: fn(Str) -> M)` | A handler given the field's text: `on_input(Named)` |
| `on(event: Str, handle: fn(Event) -> Option[M])` | Any event; `None` ignores it |
| `map_msg(html: Html[A], wrap: fn(A) -> B) -> Html[B]` | Embeds a child view with its own message type |
| `to_html(html: Html[M]) -> Str` | The HTML text: attributes sorted by name, then flags; handlers and keys are not printed |
| `app(first: Step[S, M], update: fn(S, M) -> Step[S, M], view: fn(S) -> Html[M]) -> App[S, M]` | The page |
| `listen(app, event: Str, handle: fn(Event) -> Option[M]) -> App[S, M]` | A window listener: `keydown`, `popstate`, `resize`, or any event that bubbles up from an element |
| `start(app) -> Result[Unit, Str]` uses `web` | Shows the page; natively, the headless session below |
| `fetch(url: Str, done: fn(Result[HttpResponse, NetError]) -> M) -> Cmd[M]` uses `net` | A `GET`; `done` makes the message of the answer. Every status is `Ok` |
| `fetch_with(method: Str, url: Str, headers: List[Str], body: Str, done) -> Cmd[M]` uses `net` | Any method; headers are `"Name: value"` lines |
| `after(millis: Int, msg: M) -> Cmd[M]` uses `time` | `msg` once, `millis` later |
| `focus(id: Str) -> Cmd[M]` uses `web` | Focuses the element with that `id` after the frame (nothing when there is none) |
| `load_item(key: Str) -> Option[Str]`, `save_item(key, value)`, `remove_item(key)` uses `web` | The origin's local storage |
| `path() -> Str`, `go(path: Str)`, `set_title(text: Str)` uses `web` | Path, query and fragment; a new history entry without reload; the document title |
| `send_js(name: Str, text: Str) -> Cmd[M]` uses `js` | A command: text for the page's own script, or for the program that shows the page in a window (name `shell`) |
| `listen_js(app, name: Str, handle: fn(Str) -> Option[M]) -> App[S, M]` uses `js` | Receives the texts sent to that name |
| `message_js(page, name: Str, text: Str)`, `sent_js(page) -> List[Str]` | In tests: delivers a script's message; every send since `open` as `"<name> <text>"` |
| `open(app) -> Page[S, M]` | Mounts the first view on a reference DOM and issues the first step's commands |
| `click(page, selector)`, `input(page, selector, value)`, `submit(page, selector)`, `fire(page, selector, event, data)` | Sends one event to the first match and returns the page after `update` and one frame |
| `window(page, event: Str, data: Event)`, `visit(page, path: Str)` | A window event; a history move (`path()` changes) followed by `popstate` |
| `requests(page) -> List[Str]` | Waiting requests, oldest first: `"GET /api/items"` |
| `respond(page, status: Int, body: Str)`, `respond_error(page, error: NetError)` | Answers the oldest waiting request |
| `advance(page, millis: Int)` | Moves the page's clock and fires the timers that are due, in due order |
| `html(page) -> Str`, `text_of(page, selector) -> Str` | The page's HTML; the text content of the first match |

- Selectors: `#id`, `.class`, `tag`, or one compound of them (`button.primary`). No match aborts and lists the ids on
  the page.
- An event runs the handlers of the target and then of each ancestor (bubbling), collects their messages, applies
  `update` for each in that order, then draws one frame. No message, no frame.
- `click` on a checkbox toggles `checked` first; `input` sets the field's value first. A field touched by an event
  gets its `value` or `checked` again in the next frame, so the model wins over what was typed.
- Duplicate attributes, flags or handlers on one element: the last one wins. Two equal keys under one parent abort
  with both positions.
- Refused content is dropped with one line on stderr (`zontan: refused <script>`), never an abort: a `script`
  element, an invalid tag or attribute name, an attribute whose name starts with `on`, `srcdoc`, a `javascript:` or
  `data:text/html` URL in `href`, `src`, `action`, `formaction`, `xlink:href` or `data`, and `<animate>` or `<set>`
  that targets one of those attributes.
- `Html`, `Attr`, `Cmd`, `App`, `Page` and `Step` hold functions, so they have no `==` and no text form: compare
  `to_html` or use the driver.
- `lazy` compares the function by its code and the argument by `==`, so `view` must read only `arg`: a lambda that
  captures a value which changed is still skipped, and the driver's frame check below aborts with that hint. Use it
  for rows and other subtrees whose model part is small to compare.
- After every frame the driver checks that the page equals `to_html` of the view and aborts if not.
- Commands of a step are issued after the frame that shows its model. Naming `update` in `app(...)` charges its
  effects to the caller: `main` and every test that opens the page list `net` when `update` calls `fetch`.
- A window listener also sees an element's event after the element's own handlers, as the event bubbles up.
- `send_js` and `listen_js` carry text only. A `.js` page's site calls `mount(element, handlers)`: a send goes to
  `handlers[name]`, and `send(name, text)` of the object `mount` resolves to reaches `listen_js`. A `.js` mount without a
  table sends nowhere. Only the one-file `.html` page hands sends to the webview's message handler of that name
  when there is one (a `std.desktop` window). Texts arrive after the current step, never inside it.
- Storage, path and title are one per process: a test that writes them sees them in the next `open` of the same
  test; each test runs in its own process. The path starts as `/`.

## Headless session

`zontan run page.zt < script` mounts the page and reads one line per event from standard input. A frame runs after
every line that produces a message.

| Line | Effect |
|---|---|
| `click <sel>`, `input <sel> <text>`, `submit <sel>`, `key <sel> <key>` (a `keydown`), `fire <sel> <event>` | An event on the first match |
| `window <event> [key]`, `visit <path>` | A window event; a history move followed by `popstate` |
| `message_js <name> <text>` | A text from the page's script |
| `respond <status> <body>`, `drop` | Answers the oldest waiting request, or fails it with `Unreachable(url)` |
| `wait <millis>` | Moves the clock and fires the timers that are due, in order |
| `item <key> <text>` | Sets a storage item (for reads after this line) |
| `show [<sel>]` | Prints the page or one element as HTML |

- Text after the selector or key may hold spaces and the escapes `\n`, `\t` and `\\`. Empty lines and lines that
  start with `#` are skipped.
- The session prints `request <method> <url>` when a request starts, `send_js <name> <text>` for a send, `go <path>` and
  `title <text>` when the page calls them, the program's own output, and at the end the whole page when the script never said `show`.
- A malformed line makes `start` return `Err("script line N: ...")`, so the program exits with 1. A selector with
  no match aborts. Nothing leaves the process: requests wait for `respond`, timers for `wait`.

## Example

```
module counter

import std.web (Html, Step, App, el, text, attr, on_click, on_input, step, app, open, click, input, html, text_of)

struct Model {
    count: Int,
    name: Str,
}

enum Msg {
    Inc,
    Named(Str),
}

fn update(model: Model, msg: Msg) -> Step[Model, Msg] {
    let mut next = model
    match msg {
        Inc => next.count += 1,
        Named(name) => next.name = name,
    }
    step(next)
}

fn view(model: Model) -> Html[Msg] {
    el("main", [], [
        el("button", [attr("id", "inc"), on_click(Inc)], [text("Clicked ${model.count} times")]),
        el("input", [attr("id", "name"), attr("value", model.name), on_input(Named)], []),
    ])
}

fn counter() -> App[Model, Msg] {
    app(step(Model { count: 0, name: "" }), update, view)
}

test "counts clicks and keeps the typed name" {
    let page = open(counter()).click("#inc").click("#inc").input("#name", "Ada")
    assert page.model.count == 2
    assert page.text_of("#inc") == "Clicked 2 times"
    assert page.html() == "<main><button id=\"inc\">Clicked 2 times</button><input id=\"name\" value=\"Ada\"></main>"
}
```

# Program: web page

A notes page: type a note, add it with Enter, remove it with its button. Notes live in the browser's local storage
and are also sent to a server; the answer shows for two seconds.

- `main` ends in `start(notes_page())` and lists every effect `update` reaches: `web` (storage, title), `net`
  (`fetch_with`) and `time` (`after`). The tests that open the page list the same.
- `update` returns `step(next)` when nothing is to be done outside, or a `Step` with commands; a command's answer is
  a later message (`Saved`, `ClearStatus`).
- The first model reads storage once (`stored_notes`), so a reload shows what was kept.
- Rows carry `key(note)`, so removing one moves no other row.
- The tests drive the page as a user would: `input`, `submit`, `click`; they answer the request with `respond` or
  `respond_error` and move time with `advance`. No server and no browser are needed.

```
module main

import std.net (HttpResponse, NetError)
import std.web (Html, Step, App, Event, el, text, attr, flag, key, on, on_input, on_submit, on_click, step, app, start, fetch_with, after, load_item, save_item, set_title, open, input, submit, click, requests, respond, respond_error, advance, text_of)

struct Model {
    notes: List[Str],
    draft: Str,
    status: Str,
}

enum Msg {
    Typed(Str),
    Cancel,
    Add,
    Remove(Str),
    Saved(Result[HttpResponse, NetError]),
    ClearStatus,
}

fn stored_notes() -> List[Str] uses web {
    match load_item("notes") {
        Some(text) if text != "" => text.split("\n"),
        _ => [],
    }
}

fn keep(notes: List[Str]) -> Unit uses web {
    save_item("notes", notes.join("\n"))
    set_title("Notes (${notes.len()})")
}

fn saved_status(result: Result[HttpResponse, NetError]) -> Str {
    match result {
        Ok(response) if response.status == 201 => "saved",
        Ok(response) => "server said ${response.status}",
        Err(_) => "offline: kept on this device",
    }
}

fn update(model: Model, msg: Msg) -> Step[Model, Msg] {
    let mut next = model
    match msg {
        Typed(text) => next.draft = text,
        Cancel => next.draft = "",
        Add => {
            let note = next.draft.trim()
            if note == "" || next.notes.contains(note) {
                return step(next)
            }
            next.notes = next.notes.push(note)
            next.draft = ""
            keep(next.notes)
            return Step { model: next, commands: [fetch_with("POST", "/api/notes", ["Content-Type: text/plain"], note, Saved)] }
        },
        Remove(note) => {
            next.notes = next.notes.filter(fn(n) { n != note })
            keep(next.notes)
        },
        Saved(result) => {
            next.status = saved_status(result)
            return Step { model: next, commands: [after(2000, ClearStatus)] }
        },
        ClearStatus => next.status = "",
    }
    step(next)
}

fn escape_cancels(e: Event) -> Option[Msg] {
    if e.key == "Escape" { Some(Cancel) } else { None }
}

fn note_row(note: Str) -> Html[Msg] {
    el("li", [key(note)], [text(note), el("button", [attr("class", "remove"), on_click(Remove(note))], [text("×")])])
}

fn view(model: Model) -> Html[Msg] {
    el("main", [], [
        el("form", [attr("id", "add"), on_submit(Add)], [
            el("input", [attr("id", "draft"), attr("value", model.draft), on_input(Typed), on("keydown", escape_cancels)], []),
            el("button", [flag("disabled", model.draft.trim() == "")], [text("Add")]),
        ]),
        el("p", [attr("id", "status"), flag("hidden", model.status == "")], [text(model.status)]),
        el("ul", [attr("id", "notes")], model.notes.map(note_row)),
    ])
}

fn notes_page() -> App[Model, Msg] uses web {
    app(step(Model { notes: stored_notes(), draft: "", status: "" }), update, view)
}

fn main() -> Result[Unit, Str] uses web, net, time {
    start(notes_page())
}

test "adds a note, saves it and clears the status later" uses web, net, time {
    let page = open(notes_page()).input("#draft", " milk ").submit("#add")
    assert page.model.notes == ["milk"]
    assert load_item("notes") == Some("milk")
    assert page.requests() == ["POST /api/notes"]
    let page = page.respond(201, "")
    assert page.text_of("#status") == "saved"
    assert page.advance(1999).text_of("#status") == "saved"
    assert page.advance(2000).text_of("#status") == ""
}

test "an offline save keeps the note and says so" uses web, net, time {
    let page = open(notes_page()).input("#draft", "eggs").submit("#add").respond_error(Unreachable("/api/notes"))
    assert page.text_of("#status") == "offline: kept on this device"
    assert page.text_of("#notes") == "eggs×"
}

test "notes come back from storage and can be removed" uses web, net, time {
    save_item("notes", "tea\nrice")
    let page = open(notes_page()).click("button.remove")
    assert page.model.notes == ["rice"]
    assert load_item("notes") == Some("rice")
}
```

The same page without a browser: `zontan run main.zt < notes.script` plays one event per line. The wasm build plays
the same script and prints the same text: `zontan build main.zt --target web -o page.js` writes `page.wasm`, then
`zontan run page.wasm < notes.script`.

`zontan build main.zt --target web` writes `main.html` (`-o page.html` names it): one file with the host script and
the module inside, which a browser opens directly. The page title is the root module's name (the file stem without a
`module` line) until the program calls `set_title`. Aborts and `print` output reach the browser console.

```
input #draft buy milk
key #draft Escape
input #draft call Ada
submit #add
respond 201
wait 2000
input #draft water the plants
submit #add
drop
show
```

prints the requests and title changes as they happen, then the page:

```
title Notes (1)
request POST /api/notes
title Notes (2)
request POST /api/notes
<main><form id="add"><input id="draft" value=""><button disabled>Add</button></form><p id="status">offline: kept on this device</p><ul id="notes"><li>call Ada<button class="remove">×</button></li><li>water the plants<button class="remove">×</button></li></ul></main>
```

Script lines and what the session prints: `zontan doc std.web`.

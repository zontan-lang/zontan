# std.desktop

```
import std.desktop (Shell, ShellEvent, KeyKind, KeyEvent, KeyStroke, MenuEntry, MenuItem, open_shell, next_event, next_event_within, set_status, front_app, open_window, send_page, close_window, watch_keys, replace_key, press)
```

A macOS program that stays in the menu bar, can show one window with a web page, and can see and change what is
typed in every application: what an input method needs. One loop reads one stream of events. A program built or
run for `macos-arm64` without `--session` runs for real: keys, the menu bar item (`set_status`, `MenuPicked`), the
front application (`front_app`, `FrontApp`) and the window (macOS 26 or later; tested on 26.7.3). Its tests run on
the session only. `zontan run --session`,
`zontan test --session` and `zontan build --session` run it against the reference session below on every host; on
any other target, and for tests on macOS, a build or run without `--session` is E0305.

| Item | Meaning |
|---|---|
| `Shell` | Opaque, one per program; passed by value |
| `enum ShellEvent { Key(KeyEvent), Click, FrontApp(Str), MenuPicked(Int), PageMessage(Str), WindowClosed, KeysLost }` | What `next_event` gives |
| `enum KeyKind { Down, Up, Modifiers }` | `Modifiers`: a modifier key went down or up alone |
| `struct KeyEvent { kind, code: Int, text: Str, shift, control, option, command, caps_lock, repeat: Bool }` | `text` is what the key types in the user's layout; `code` is the layout-free key (-1 when the session line gave only text) |
| `struct KeyStroke { code: Int, shift, control, option, command: Bool }` | One key for `press` |
| `enum MenuEntry { Item(MenuItem), Separator }`, `struct MenuItem { title: Str, checked: Bool }` | The menu of the menu bar item |
| `open_shell() -> Result[Shell, Str]` uses `desktop` | The shell; a second call is `Err` |
| `next_event(shell) -> ShellEvent` uses `desktop` | The next event; lets a pending key through first |
| `next_event_within(shell, millis: Int) -> Option[ShellEvent]` uses `desktop` | The same, or `None` when `millis` pass first |
| `set_status(shell, title: Str, menu: List[MenuEntry])` uses `desktop` | Creates or replaces the menu bar item; a pick is `MenuPicked(i)`, separators counted |
| `front_app(shell) -> Str` uses `desktop` | The bundle identifier of the application in front (`com.apple.Safari`), or its executable's path |
| `open_window(shell, title: Str, page: Str, width: Int, height: Int) -> Result[Unit, Str]` uses `desktop` | Shows the page, the one-file output of `zontan build page.zt --target web`; while one is open it comes to the front, `Ok`, and keeps its title and page; `Err` for a size of 0 or less, and on a real build the errors of "The window and its page" |
| `send_page(shell, text: Str)`, `close_window(shell)` uses `desktop` | Text to the page (`PageMessage` comes back); closes the window (`WindowClosed` follows). Both do nothing without a window |
| `watch_keys(shell) -> Result[Unit, Str]` uses `keys` | Starts `Key` and `Click` events; `Err` names the Accessibility setting when the permission is missing. Call it again later |
| `replace_key(shell, erase: Int, text: Str) -> Bool` uses `keys` | Answers the pending key: swallows it, types `erase` delete keys, then `text`. `false` and nothing typed when no key is pending or the answer is late |
| `press(shell, stroke: KeyStroke)` uses `keys` | Types one key; needs no pending key |

- `Key` and `Click` come only after `watch_keys`, so a program without `keys` on `main` cannot see a keystroke.
- A `Key` is pending from the moment `next_event` returns it until the next `next_event`: without a
  `replace_key` it goes through unchanged. The system waits 50 ms for the answer, plus the time of any menu or front-application request it serves meanwhile
  (the first `set_status` takes 14 to 24 ms); a later `replace_key` returns `false`, so the program forgets its word.
- `KeysLost`: the user took the permission away. The pending key went through, no `Key` follows, and `watch_keys`
  is `Err` until the permission is back: retry on a timer with `next_event_within`.
- Only `main` uses a shell. A spawned task that calls a `std.desktop` function aborts with `std.desktop is used only
  from main`, on a real build and on the session alike.
- `set_status` replaces the whole item. NUL characters are dropped from titles. An empty `menu` opens nothing when the item is clicked.
- `MenuPicked(i)` counts entries as they stand in the list, separators included. A pick made in a menu that was open
  while `set_status` replaced it carries its index in that open menu, so keep entries at fixed places and change
  their titles and marks, not their order. (This follows from how the system tags menu items; no test tells the old
  menu's pick from the new one's.)
- A name from `front_app` or `FrontApp` is the application's bundle identifier, else the path of its executable, or "" when no application is in front or its
  name cannot be read, so `FrontApp("")` can arrive.
  `FrontApp` arrives unasked in a real run; in a session only a `front` line makes it. It names the application in
  front when the program reads it, so a program that lags may read the same name twice. The notification came 10 to 45 ms before the window order changed in the measurements, and
  when a key changes target is not measured: a program that needs the application of a key calls `front_app()` when
  the key arrives.
- A key typed while `set_status` or `front_app` is served is held for the time of that request (microseconds, 14 to 24 ms
  for the first `set_status`). If a request ever ran the event loop, such a key would go through unchanged and `replace_key`
  would be `false`.
- At most 15 events wait for the program: when it reads slowly, further events, a `MenuPicked` included, are dropped.
- `Click` has no position: it means the caret may have moved.
- The window has no network and no navigation. A page that needs data asks the program with a message (below).
- Run policy: `--allow-desktop` and `--allow-keys`, without a list; the manifest shows them as `policy` lines
  (`zontan doc tooling`).

## The window and its page

The page talks to the program under the name `shell` (`zontan doc std.web`, effect `js`): the program's
`send_page(shell, text)` reaches `listen_js(app, "shell", ...)`, and the page's `send_js("shell", text)` arrives as
`PageMessage(text)`.

- A text sent before the page's script listens is lost. Let the page send a first message ("ready") as a command
  of its first step, and send the settings when it arrives. Each `open_window` after a close starts the page again.
- The page's messages can be lost without a sign: one is dropped when 8 events already wait for the program, or when
  it is above 1 MiB. A page that sends a burst in one step must expect loss: send one message and wait for the
  answer, or join the lines into one text.
- A page message ends at its first NUL. A text to the page that the system cannot read as UTF-8 arrives as `""`.
- Messages queued before a close come before `WindowClosed`, and a program may still read some after its own
  `close_window`. When 15 or more events wait at the close and the program calls `open_window` before reading them,
  that `WindowClosed` is lost and an old page's message can read as the new page's. With fewer waiting, a program
  that opens again before it reads the old `WindowClosed` reads it after the new open, while the new window is on
  screen: read up to `WindowClosed` after `close_window`, then open.
- The page has no storage (`load_item` is `None`, `save_item` keeps nothing), no network, no navigation, no dialogs,
  no new windows, no WebRTC, no images at all (also no `data:` images or fonts), and an empty context menu. The program keeps the settings.
- The page text is a constant of the program, or a file it reads with `std.fs` (effect `fs`). A session never loads
  it: the page's first message is a `message ready` line of the script.
- Cmd-A, C, V, X, Z and Cmd-W work. A copy made inside a click reaches the pasteboard.
- A cold open takes about 170 to 200 ms and a warm one 50 to 75 ms (a 139 KB page). A key typed while `open_window` is
  served is held for that time (about 120 ms cold, 35 ms warm) and can still be answered with `replace_key`.
- A program that can open a window loads WebKit and compiles its load rules at every start; `main` starts when
  that is done, after 2 s at most. If the compile fails, `open_window` is `Err` for the whole run;
  if it is only slow, `Err` until it arrives.
- Real builds add errors the session never gives: `a window needs macOS 26 or later`, `this macOS lacks a
  switch the window needs`, `the window's load rules did not compile` and `the window could not be made`.

## Session

`zontan run --session program.zt < script` reads one line per event from standard input and prints what the shell
does. The output is the same on every host, so a session script is a golden test.

| Line | Effect |
|---|---|
| `key <text> [shift] [control] [option] [command] [caps_lock] [repeat]` | A `Down` key that types `text` (code -1) |
| `code <n> [...]`, `up <n> [...]`, `modifiers [...]` | A `Down` or `Up` key by code; a modifier change |
| `click`, `front <id>`, `pick <index>`, `message <text>`, `close` | `Click`, `FrontApp`, `MenuPicked`, `PageMessage`, `WindowClosed` (the user closed it) |
| `late` | The answer to the next key comes after the 50 ms |
| `tick` | `next_event_within` returns `None`; `next_event` skips it |
| `deny` | Read by `watch_keys` when it is the next line: `Err` |
| `lost`, `grant` | `KeysLost` while watching; the permission is back (no event) |

| Output | When |
|---|---|
| `pass` | A pending key went through |
| `replace <erase> <text>` | `replace_key` answered in time |
| `press <code> [shift] [control] [option] [command]` | `press` |
| `status <title> \| <entry> \| ...` | `set_status`: a checked item ends in `*`, a separator is `-` |
| `window <title> <width>x<height>`, `page <text>`, `window closed` | The window opened, a `send_page`, the window closed |

- Text arguments use the escapes `\s` (space), `\n`, `\t` and `\\`; output text escapes `\`, newline and tab the
  same way. Empty lines are skipped.
- `key`, `code`, `up`, `modifiers` and `click` before `watch_keys` are read and dropped, as the real shell never
  reports them. `front_app` is `session` before any `front` line.
- At the end of input the session lets a pending key through and the program exits with 0.
- A `press` and a `replace_key` for the same pending key reach the application in call order.
- A malformed line, `deny` anywhere but after `watch_keys`, and `message` or `close` without a window print
  `session line <n>: <problem>` on stderr and exit with 2.
- `zontan test` cannot end at the end of input (an exit ends the test runner): keep the program's decisions in a
  pure `handle` and test that; test the loop with session scripts.

## Example

```
module expander

import std.desktop (ShellEvent, KeyEvent, KeyKind, MenuEntry, MenuItem, open_shell, next_event, watch_keys, set_status, replace_key)

struct State {
    on: Bool,
    word: Str,
}

struct Answer {
    erase: Int,
    text: Str,
}

struct Step {
    state: State,
    answer: Option[Answer],
    status_changed: Bool,
}

const DELETE_CODE: Int = 51

fn expansion(word: Str) -> Str {
    match word {
        "brb" => "be right back",
        "ty" => "thank you",
        _ => "",
    }
}

fn kept(state: State) -> Step {
    Step { state: state, answer: None, status_changed: false }
}

fn word_reset(state: State) -> Step {
    kept(State { on: state.on, word: "" })
}

fn typed(state: State, key: KeyEvent) -> Step {
    match key.kind {
        Down => {},
        _ => return kept(state),
    }
    if !state.on || key.command || key.control || key.code == DELETE_CODE {
        return word_reset(state)
    }
    if key.text != " " {
        return kept(State { on: true, word: state.word + key.text })
    }
    let long = expansion(state.word)
    let answer = if long == "" { None } else { Some(Answer { erase: state.word.len(), text: "${long} " }) }
    Step { state: State { on: true, word: "" }, answer: answer, status_changed: false }
}

fn handle(state: State, event: ShellEvent) -> Step {
    match event {
        Key(key) => typed(state, key),
        MenuPicked(_) => Step { state: State { on: !state.on, word: "" }, answer: None, status_changed: true },
        Click => word_reset(state),
        FrontApp(_) => word_reset(state),
        _ => kept(state),
    }
}

fn menu(state: State) -> List[MenuEntry] {
    [Item(MenuItem { title: "Expand", checked: state.on })]
}

fn main() -> Result[Unit, Str] uses desktop, keys {
    let shell = open_shell()?
    watch_keys(shell)?
    let mut state = State { on: true, word: "" }
    set_status(shell, "X", menu(state))
    while true {
        let step = handle(state, next_event(shell))
        state = step.state
        match step.answer {
            Some(answer) => {
                let _ = replace_key(shell, answer.erase, answer.text)
            },
            None => {},
        }
        if step.status_changed {
            set_status(shell, if state.on { "X" } else { "-" }, menu(state))
        }
    }
    Ok(())
}

fn key_down(text: Str) -> ShellEvent {
    Key(KeyEvent { kind: Down, code: -1, text: text, shift: false, control: false, option: false, command: false, caps_lock: false, repeat: false })
}

fn after_keys(texts: List[Str]) -> Step {
    texts.fold(kept(State { on: true, word: "" }), fn(step, text) { handle(step.state, key_down(text)) })
}

test "a known word and a space become the long form" {
    let step = after_keys(["b", "r", "b", " "])
    assert step.answer.map(fn(answer) { answer.text }) == Some("be right back ")
    assert step.answer.map(fn(answer) { answer.erase }) == Some(3)
}

test "a click forgets the word, and the menu turns expansion off" {
    let clicked = handle(after_keys(["t"]).state, Click)
    assert handle(handle(clicked.state, key_down("y")).state, key_down(" ")).answer.is_none()
    let off = handle(after_keys([]).state, MenuPicked(0))
    assert off.status_changed && !off.state.on
}
```

```
$ zontan run --session expander.zt <<'EOF'
key b
key r
key b
key \s
pick 0
key t
key y
key \s
EOF
status X | Expand*
pass
pass
pass
replace 3 be right back 
status - | Expand
pass
pass
pass
```

## Real builds on macOS

A real build asks for the Accessibility permission the first time `watch_keys` runs. Without it `watch_keys` is `Err`
naming the setting and who to turn on (the terminal or application that started the program, or the launch agent's
first argument); call it again after turning the switch on. If the switch is turned off while the program runs,
`KeysLost` arrives and the tap is gone; `watch_keys` builds a new one. A program that grants `desktop` or `keys` and
runs under `--sandbox` gets the wider Seatbelt profile of [sandbox](../../docs/sandbox.md) §3.6; a window prints a line or
two of AppKit's on stderr, and a sandboxed one many more of WebKit's own.

Limits of `press` and of key text on a real build:

- A process that exits right after its first `press` may lose the key: the first post of a process takes about 30 ms
  to reach the taps. Wait a moment after the last key, or press a modifier first.
- A key posted without text by another program (not a Zontan program) reaches `next_event` with an empty `text`;
  `code` and the modifiers are right.
- `text` holds up to 20 UTF-16 units per key event, the most one system key event carries.
- A reply to a key has 50 ms; after that the key goes through unchanged and `replace_key` is `false`.
- The text of a replacement is posted as a key event with virtual key code 90 (F20), a key almost nobody holds. A code a held key shares is dropped by the system (code 0, the `a` key, lost the tone of a fast `tas`); an unknown code such as 255 is dropped by more applications. A global hotkey bound to F20 sees every replacement, and a user who holds F20 (a Karabiner hyper key) can still lose text.

## Signing, so the permission survives a rebuild

`zontan build` signs ad hoc, and macOS forgets the Accessibility permission of an ad hoc signed program at every
rebuild. A certificate of one's own keeps it:

1. Once: in Keychain Access, Certificate Assistant > Create a Certificate, any name (here `Zontan Local`), type
   Code Signing.
2. After each build: `codesign --force --sign "Zontan Local" <program>`.

The permission then belongs to the certificate and the program's identifier. Other people's machines need a
Developer ID and Apple's notarization.

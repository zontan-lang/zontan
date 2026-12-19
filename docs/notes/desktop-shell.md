# Desktop shell: keys, a menu bar item and a page window on macOS

Status: APPROVED by the user 2026-12-06, the ten points of §10 (points 1 and 2 first, the wider macOS boundary and
the system webview; then points 3 to 10 as written here), on branch `desktop-shell` (from main 3ba3aa47). Stage 1
runs in parallel with memory-safety stage 3 part 2, stage 2 waits for its merge (the user, 2026-12-06, §9). Stage 0
(the spike) was measured on macOS 26 on 2026-12-06: §11 gives each answer, and the sections it touches carry the
consequences, marked "(stage 0)"; every row is closed for stage 1. Signing with a certificate: S1 + S2 of §4,
chosen by the user 2026-12-06. Stage 1 plan: §12, APPROVED by the user 2026-12-06. Stage 3 plan: §15, APPROVED and
built 2026-12-09. Stage 4 plan: §16, APPROVED by the user 2026-12-09.
Decision of 2026-12-11: desktop stops at stage 4. A new stage opens only when a concrete program needs it, and ZTKey keeps
its settings in the menu bar item, using the window only when the menu is not enough ([direction](../direction.md) §9).

Why: the user asked on 2026-12-06 for a Vietnamese input method that looks and behaves like the ones in use today
(keys rewritten in every application without an underline, a letter in the menu bar that shows and switches the
mode, a settings window, a switching shortcut, a mode remembered per application, start at login) with 100% of its
source in Zontan. Such a program needs four things from macOS that no Zontan program can reach: system-wide key
events it may change, a menu bar item, a window, and the name of the application in front. There is no FFI, and a
library has no `std.native` ([subdir-import](subdir-import.md) §6), so only the core can give them. That is the rule
for a new std module ([direction](../direction.md) §8: std takes what code outside the repository cannot write).

What it does not do: no widget toolkit, no `extern`, no drawing. The window shows a page built with `--target web`,
which is the reopening [direction](../direction.md) §6.1 names ("a system webview is considered only on a concrete
request, macOS first"). Linux and Windows get the reference session of §3.8 and nothing else. The input method
itself (rules, tables, settings) is a program outside the repository (§4).

Every design point was decided for agents; the reason follows the pick. §10 lists what is expensive to reverse.

## Decisions at a glance

| Question | Decision |
|---|---|
| Where the capability lives | one std module, `std.desktop`; every framework call is in runtime shims the compiler emits |
| Model | everything the system reports is a value a task waits for (`next_event`), as signals and child output are; no Zontan code ever runs in a callback |
| Keys | a key is pending while the program holds it: `replace(shell, erase, text)` swallows it and types instead, the next `next_event` lets it through |
| A slow program | a pending key goes through unchanged after the verdict time; the late `replace` returns `false` and types nothing. The keyboard cannot lock |
| Permission taken away while running | the tap goes at once and the program gets `KeysLost`; a tap is never enabled again without the permission (stage 0, §11.4) |
| Menu bar | `set_status(shell, title, menu)`: a text title and a list of entries; a pick comes back as `MenuPicked(index)` |
| Window | one window that shows a one-file page of `--target web`; program and page exchange text, nothing else |
| The window's reach | no network and no navigation: the page talks to its program only |
| Effects | two new ones: `desktop` (menu bar item, window, front application) and `keys` (see and change keystrokes) |
| Run policy | `--allow-desktop`, `--allow-keys`; `--sandbox` with either applies the profile of §11.12 (window server, WebKit services, `tccd.system`; the executable carries `com.apple.security.network.client`); for a window the no-network claim rests on the page shim, not on the OS layer (§3.5) |
| Other targets | the reference session (`zontan run --session`, every host) reads events as lines and prints the program's actions; a real build for a target other than macOS is error E0305 |
| macOS boundary | libSystem, and for this module only: libobjc, CoreFoundation, CoreGraphics, ApplicationServices, AppKit, WebKit |
| Threads | the process's first thread runs the system's event loop; `main` runs on a second thread from the first instruction of a program that reaches `open_shell` |
| Programs that do not import it | byte-identical on every target |

## Sources read and not opened

Read: Apple's documentation, its developer forums and the documents of other key-tap tools, on 2026-12-06 (§11, the
"Read (not run)" column, row by row). Row 12 of that column says "WebKit's own profile names the window-server services
a profile would need", so WebKit's own sandbox profile was read by §11, in a form the note does not say. Also read: RFC
9562 for the version 8 UUID (§14.13); the rules of the Vietnamese orthography and the public descriptions of the typing
methods, for the input method outside the repository (§4). §14.11 gives the two `proc_info` flavors
(`PROC_PIDLISTTHREADIDS` 28, `PROC_PIDTHREADCOUNTS` 34) and says both are private "in xnu (`proc_info_private.h`)": the
note cites that xnu header for their private status, and says their layout was then checked on a two-thread test
process. The system interfaces the note names (libSystem, libobjc, CoreFoundation, CoreGraphics, ApplicationServices,
AppKit, WebKit) are used as interfaces, and the running system, Apple's `codesign` (its output bytes, §13.1), `dyld`,
System Events and the C programs of this repository (`keys.c`, `handoff.c`, §14.6, §14.13) are measured as black boxes.
Named with no record of what was read of each: InputMethodKit (§2, option B, not chosen), Karabiner (§14.14, a user's
setup). No record of any other implementation code opened. Existing input methods: §4 says they "are under licences
[sources](../sources.md) does not let us read as code: nothing is copied or translated from them"; it names none of them
and records no reading or non-reading of them. [desktop-linux](desktop-linux.md) §2.3 records source read of ibus-unikey
and ibus-bamboo for the same input method on Linux. No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
Decided by the user 2026-12-10 ([sources](../sources.md) §4.2): recorded as code read outside the reader session. The
rules §11 row 12 added to the base grew from denial logs and were then dropped one at a time (m001-m064); the base rules
were not. `bench/perf/desktop/taskinfo.c` holds the two flavor numbers and the per-level record layout of §14.11, a
kernel interface read from the private header; the two-thread run checks the counts it sums. The scratch folder of the
session that wrote §14.11 also held xnu's `proc_info.c`, `kern_proc.c`, `recount.c` and `sys_recount.c` (found and
deleted 2026-12-10).

## 1. What such a program needs

| Need | macOS interface | Library | Permission |
|---|---|---|---|
| See each key before the application does, drop it, type other text | an active event tap; posted keyboard events that carry text | CoreGraphics, CoreFoundation | Accessibility (asked once, §11.1) |
| Reset the word being typed when the pointer is used | mouse-down events on the same tap | CoreGraphics | the same |
| A letter in the menu bar with a menu | `NSStatusItem`, `NSMenu` | AppKit through libobjc | none |
| The application in front, and its changes | `NSWorkspace` and its notification | AppKit | none |
| A settings window | `NSWindow` holding a `WKWebView` | AppKit, WebKit | none |
| Start at login | a launch agent file in `~/Library/LaunchAgents`, with `ProcessType` `Interactive` (§11.13) | none: `std.fs` writes it | none |
| The switching shortcut | the tap already sees it | | |

Today's runtime imports 32 libSystem functions by name through shims (`compiler/rt.zt` `darwin_symbol`) and the
Mach-O writer emits one `LC_LOAD_DYLIB` with every import bound to ordinal 1 (`compiler/macho.zt`). The macOS
target is arm64 only. Tasks already run on threads the runtime creates (`_pthread_create`), and a signal is already
delivered by a native handler that sets a word and wakes waiters with `__ulock_wake`
([os-primitives](os-primitives.md) §1.3). The design reuses both.

## 2. Options

| Option | Verdict |
|---|---|
| A. The rules in Zontan, a thin shell in Swift or Rust, joined by a pipe or `build --lib` | refused by the user: the source must be 100% Zontan |
| B. A system input method (InputMethodKit) | not chosen: it types through the text system with an underline in some applications and is switched as an input source, which is not how the input methods in use behave. Kept as a later backend of the same events (§3.9) |
| C. `extern` in user code | stays rejected ([direction](../direction.md) §6.1): a C callee can make any system call and write the heap, so the checker and runtime layers of the capability claim stop binding |
| D. Primitives in std, calls in runtime shims, values at the surface | chosen: user code is still closed-world and its `uses` list still bounds it |
| Window as AppKit controls behind a widget API | rejected: a second interface model beside `std.web`, and three toolkits later |
| Window as a page served on localhost, opened in the user's browser | rejected for this program: a settings page in a browser tab is not what the request describes, and it gives the program `net` |
| Window as a webview around a `--target web` page | chosen (approved): the interface is `std.web`, the window is four dozen message sends |
| `std.web` run natively against a webview (no wasm, `update` in the program's own process) | later (§3.9): one process and no text protocol, but a second host for `std.web` while it is `preview` |

## 3. The design

### 3.1 Program model

```
import std.desktop

fn main() -> Result[Unit, Str] uses desktop, keys, fs {
    let shell = open_shell()?
    watch_keys(shell)?
    let mut state = load_settings()
    set_status(shell, title(state), menu(state))
    while true {
        let event = next_event(shell)
        let step = handle(state, event)
        state = step.state
        perform(shell, step.actions)
    }
}
```

- One loop, one stream. Keys, menu picks, page messages and front-application changes arrive in the order the
  system reported them, so the program needs no shared state and no second task. `handle` is a pure function of
  the program: its tests are ordinary tests.
- A `Shell` is unique and opaque (E0247), one per program; a second `open_shell` is an `Err`.
- The program ends as any program does: `main` returns, `exit`, or an abort with its trace. The tap, the menu bar
  item and the window go with the process, and keys reach applications again at once.

### 3.2 `std.desktop`

```
pub struct Shell {}
pub enum ShellEvent {
    Key(KeyEvent),
    Click,
    FrontApp(Str),
    MenuPicked(Int),
    PageMessage(Str),
    WindowClosed,
    KeysLost,
}
pub enum KeyKind { Down, Up, Modifiers }
pub struct KeyEvent {
    kind: KeyKind, code: Int, text: Str,
    shift: Bool, control: Bool, option: Bool, command: Bool, caps_lock: Bool, repeat: Bool,
}
pub struct KeyStroke { code: Int, shift: Bool, control: Bool, option: Bool, command: Bool }
pub enum MenuEntry { Item(MenuItem), Separator }
pub struct MenuItem { title: Str, checked: Bool }

pub fn open_shell() -> Result[Shell, Str] uses desktop {}
pub fn next_event(shell: Shell) -> ShellEvent uses desktop {}
pub fn next_event_within(shell: Shell, millis: Int) -> Option[ShellEvent] uses desktop {}
pub fn set_status(shell: Shell, title: Str, menu: List[MenuEntry]) -> Unit uses desktop {}
pub fn front_app(shell: Shell) -> Str uses desktop {}
pub fn open_window(shell: Shell, title: Str, page: Str, width: Int, height: Int) -> Result[Unit, Str] uses desktop {}
pub fn send_page(shell: Shell, text: Str) -> Unit uses desktop {}
pub fn close_window(shell: Shell) -> Unit uses desktop {}

pub fn watch_keys(shell: Shell) -> Result[Unit, Str] uses keys {}
pub fn replace(shell: Shell, erase: Int, text: Str) -> Bool uses keys {}
pub fn press(shell: Shell, stroke: KeyStroke) -> Unit uses keys {}
```

Sixteen names. `next_event` and `next_event_within` repeat the pair of `std.process`.

- `KeyEvent.text` is what the key types in the user's keyboard layout, so an input method works on characters and
  holds under Dvorak or AZERTY; `code` is the layout-independent key (arrows, delete, escape have empty `text`).
  `Modifiers` reports a modifier going down or up alone, which is how a two-modifier shortcut is seen.
- `Click` carries no position and no button. Its one use is "the caret may have moved, forget the word".
- `FrontApp` and `front_app` give the bundle identifier (`com.apple.Safari`), or the executable's path for a
  program without one.
- `Key` and `Click` are reported only after `watch_keys`, so a program without `keys` in `main`'s `uses` list
  cannot receive a keystroke: the checker proves it.
- `KeysLost` (stage 0) says the user took the permission away while the tap ran: no `Key` or `Click` follows, a
  pending key went through, and `watch_keys` returns `Err` until the permission is back (§3.3). The program can show
  it in its menu bar title and try `watch_keys` again on a timer (`next_event_within`).

### 3.3 Keys: the verdict

- A `Key` event is pending from the moment `next_event` returns it. `replace(shell, erase, text)` answers it: the
  key is swallowed, then `erase` delete-backward keys and `text` are typed into the application in front.
  `replace(shell, 0, "")` only swallows. Calling `next_event` again without a `replace` lets the key through
  unchanged. `Up` and `Modifiers` events can be swallowed the same way; `Click` is never pending.
- The verdict time. The system waits for the tap's answer, so the runtime waits for the program at most a fixed
  time: 50 ms. After it the key goes through. A `replace` that arrives later returns `false` and types nothing; the
  program resets its word. Without this rule a stopped or looping program would hold every key of the machine.
  Stage 0 measured the system's own limit between 1.0 and 1.25 s (§11.5), twenty times the verdict time, so 50 ms
  stays: it is short enough that no key is felt late and far enough below the limit that a scheduling delay on top
  of it does not get the tap disabled.
- Typed keys are tagged by the runtime and never come back as events (§11.7).
- `press(shell, stroke)` types one key with modifiers and needs no pending key. It is the primitive for the fixes
  particular applications need (a field that completes while typing), which the input method finds by behaviour.
  While a key is pending, a `press` called before `replace_key` reaches the application before the replacement: call
  order (approved 2026-12-07; the autocomplete fix forward-deletes the selected suggestion, then types the correction).
- `watch_keys` asks the system whether the process is trusted (`AXIsProcessTrusted`) before it creates the tap, and
  never takes a created tap as proof: a listen-only tap is created without any permission and then sees nothing
  (§11.1). Without the permission it returns `Err` naming the settings pane and who is charged (the terminal
  application when the program was started from one, the executable itself under launchd, §11.2), and makes the
  system show its request on the first call of the process only. The program may call it again later.
- Losing the permission while the tap runs (stage 0, §11.4): the runtime watches the permission and, the moment it
  is gone, removes the tap, lets a pending key through and reports `KeysLost`. It never enables a tap again while
  the permission is missing. In the spike, revoking with the tap still in place hung keyboard and mouse until the
  process exited; whether removing the tap at once avoids the hang is not yet measured. If it does not, the runtime
  ends the process instead (an abort naming the lost permission), since the end of the process gave input back.
- Fields in secure input (passwords) never reach the tap; the system decides that, and nothing here weakens it.
  Stage 0 saw no event at all from a password field, not even keys without content (§11.8).

### 3.4 Menu bar item

`set_status` creates the item on its first call and replaces title and menu on every later one. The title is
text ("V", "E"). A pick is `MenuPicked(i)` with `i` the index into the list last given, separators counted. There
is no click event apart from the menu, no sub-menu and no image (§3.9).

### 3.5 Window and page

- `open_window` shows one window with the page given as text: the one-file output of
  `zontan build page.zt --target web` ([web](web.md) §3.8), which the program reads with `std.fs` from where its
  installer put it. A second `open_window` while one is open brings it to the front and returns `Ok`.
- Program to page: `send_page(shell, text)`. Page to program: `PageMessage(text)`. On the page's side these are
  `listen_js(app, "shell", ...)` and `send_js("shell", text)` of [web](web.md) §3.9 (its stage 9, built with
  stage 4 here). The host script delivers a send of a `.js` page to its `mount` table (empty when none is given), and
  of the one-file `.html` page to the window's message handler. Text only, usually JSON, as §3.9 already rules.
- The window has no network and no navigation. The runtime loads the page from memory, sets a content security
  policy that allows the inline script and WebAssembly and nothing else, and refuses every navigation after the
  first load. Otherwise a program without `net` could send what it typed through the page (`fetch`, or a link with
  the text in its address). This is part of the capability claim (§7) and has a test (§5). Stage 0 showed both
  holding in a `WKWebView`: the policy failed the page's `fetch`, the navigation delegate refused its navigation,
  and messages arrived both ways (§11.11).
- The window's data store is ephemeral (`WKWebsiteDataStore` non-persistent). The minimal sandbox profile of §11.12
  was found with it; a persistent store would also need WebKit directory extensions under `~/Library`, which grows
  the profile. The program keeps its settings itself (below).
- **The OS layer does not close the webview's network.** WebKit's own networking process is allowed by the profile
  (the page does not load without it) and runs under WebKit's sandbox, not ours: with the page's policy removed it
  fetched a loopback address while the host process was `(deny default)` (§11.12). For a window program "no network
  without `--allow-net`" therefore rests on this section's shim: the fixed policy `default-src 'none'`, navigation
  refused by the delegate, and no network function in `std.desktop`. The OS layer still denies the program's own
  sockets. Code that took over the host could drive the webview anywhere. The policy and the delegate alone do not
  hold: WebRTC, `preconnect`, the `dns-prefetch` query and a link click pass them. Stage 4 adds a content rule list,
  an empty allowed-host set, the WebRTC switch and an emptied context menu; the measured table is in
  [sandbox](../sandbox.md) §3.6 and §16.6.
- Text given to the page travels as data, never spliced into script source.
- Closing the window (by the user or `close_window`) gives `WindowClosed`; the page's model is gone, and the next
  `open_window` starts the page again. Settings live in the program, which sends them to the page on its first
  message.

### 3.6 Effects, run policy, sandbox

- SPEC §7 gains `desktop` and `keys`. Two, not one: a program with a menu bar item and a window must not be able
  to read the keyboard, and `main`'s `uses` list and the manifest must show the difference. No existing program
  changes meaning ([direction](../direction.md) §6.4): the names are new in the effect position only.
- `--allow-desktop` and `--allow-keys` take no list. The static gate (E0302) and the manifest treat them as every
  other effect ([capabilities](../capabilities.md) §4.2, §5).
- `--sandbox` with either grant applies the macOS profile of §11.12: `(deny default)` plus the window-server,
  WebKit and `tccd.system` services listed there. The profile holds the status item, the window, page messages and
  the active tap. The executable must be signed (ad hoc is enough) with the entitlement
  `com.apple.security.network.client`: WebKit refuses to start its helpers otherwise, and the alternative, a
  lookup rule for `nsurlsessiond`, opens a network path past the profile (§11.12). The entitlement does not loosen
  the profile. The limit of the window's network is in §3.5.
- The permission macOS asks for is the system's own layer and stays outside the claim, as file permissions do.

### 3.7 Runtime

- **Imports.** An import gains its library. The Mach-O writer emits one `LC_LOAD_DYLIB` per library reached and
  binds each import with its ordinal; the fixed command count becomes computed. A program that reaches no
  `desktop_*` intrinsic has exactly today's commands (bar 1 of §6). Stage 0 built this in the writer: classic bind
  opcodes with several ordinals work (§11.9), and four programs came out byte-identical (bar 1). AppKit's install name is
  `/System/Library/Frameworks/AppKit.framework/Versions/C/AppKit`; the other five frameworks are `Versions/A`.
- **Threads.** A flag on the assembler (`desktop`, beside `signals` and `terminal`) changes the start: the entry
  creates the thread of `main` with the existing task start and then runs the event loop on the first thread,
  which AppKit requires. `main` ending ends the process.
- **Priority** (stage 0). From `watch_keys` on, the runtime gives the first thread and the thread waiting for the
  verdict the user-interactive quality of service (`pthread_set_qos_class_self_np`) and holds a process activity
  marked user-initiated and latency-critical (`NSProcessInfo`), for the life of the process. Under launchd's
  default limits a key waited p99 162 ms and the system disabled the tap once; with `ProcessType` `Interactive` in
  the launch agent file alone, p99 152.5 µs; with both, p99 39 to 41 µs (§11.13, bar 2). The stub's own wait is
  bounded by the verdict time, so that disable came from time spent before the stub ran (inferred, not measured
  apart): this rule also keeps the tap enabled. Which of the two calls carries the gain was not separated; both are
  cheap and both stay.
- **Up, system to program.** Each callback is a native stub: the tap's function, and the methods of one class the
  runtime registers at start (`objc_allocateClassPair`, `class_addMethod`) for menu picks, page messages, the
  front-application notification and the window closing (stage 0: dispatch by selector reaches such a class, and
  the page's messages arrive without the class declaring WebKit's message-handler protocol, §11.9). A stub copies
  the event into a queue the runtime owns,
  outside every task heap, and wakes the waiter (`__ulock_wake`). `next_event` copies the record into its own
  task's heap on its own thread. No pointer to an Objective-C object and no pointer into another heap becomes a
  Zontan value.
- **The tap stub** also waits: after the wake it sleeps on the verdict word (`__ulock_wait`) for the verdict time,
  then returns the event or drops it and posts the replacement from inside the callback, so replacement and later
  real keys keep their order. One posted event carries at most 20 UTF-16 units: longer text is split, never inside
  a surrogate pair (46 units arrived whole in TextEdit, §11.6; 20 leaves room for applications not measured). When
  the system reports the tap disabled by timeout, the stub enables it again only while `AXIsProcessTrusted` is
  true (§11.4, §11.5).
- **The permission watch** (stage 0). While the tap exists, a 100 ms timer on the first thread reads
  `AXIsProcessTrusted`. At false it first disables the tap, invalidates its port and removes its run-loop source,
  then releases a pending verdict as "pass" and queues `KeysLost` (§3.3). Not yet proved to avoid the input hang of
  §11.4; the fallback named there is an abort.
- **Down, program to system.** `set_status`, `open_window`, `send_page`, `close_window` and `front_app` write a
  request record, signal a run-loop source and wait for the first thread to perform it; AppKit and WebKit are
  called on that thread only. Each stub and each request runs inside an autorelease pool.
- **Objects.** The runtime holds a fixed set (application, status item, menu, window, web view, the handler
  object) for the life of the process. Selectors and classes are looked up once at start.
- **Stops and collection.** The first thread is not a task: it is never stopped, has no heap and touches only the
  queue and the request record. The stop signal and the safepoint plan ([d1-threads](d1-threads.md)) are
  unchanged.
- Everything is arm64 code emitted by `compiler/rt.zt`; the x86-64 translator is not involved (no x86-64 macOS
  target).

### 3.8 The reference session and other targets

As `std.web` runs against the reference DOM natively, `std.desktop` runs against a reference session
(`lib/std/desktop_session.zt`, internal) under `zontan run --session` and `zontan test --session`, on every host:

```
$ zontan run --session main.zt <<'EOF'
key a
key a
front com.apple.Terminal
pick 0
late
key s
EOF
status V | Telex* | VNI | - | Settings
pass
replace 1 â
status E | Telex* | VNI | - | Settings
pass
```

| Line | Effect |
|---|---|
| `key <text> [shift] [control] [option] [command]`, `code <n> [...]`, `up <n>`, `modifiers [...]` | a `Key` event |
| `click`, `front <id>`, `pick <index>`, `message <text>`, `close` | the other events |
| `late` | the next answer arrives after the verdict time |
| `deny` | `watch_keys` returns its `Err` |
| `lost` | a `KeysLost` event; `watch_keys` returns its `Err` until a later `grant` line |
| `grant` | the permission is back: the next `watch_keys` returns `Ok` |

The session prints `pass`, `replace <n> <text>`, `press <stroke>`, `status <title> | <entries>`,
`window <title> <width>x<height>`, `page <text>` and `window closed`. A malformed line exits 2 with its line
number. This is what makes an input method comparable as text on three hosts, which is what verify rests on, and
it lets an agent on Linux write and test one.

Without `--session`: macOS runs the real shell; a build or run for any other target is E0305 ("`std.desktop` runs
on macOS; use `--session` here"). `zontan check` passes everywhere.

### 3.9 Not built, each with its trigger

| Thing | Trigger |
|---|---|
| An image in the menu bar (PNG bytes) | a program that text cannot serve |
| Several windows, window position and size events | a program with two windows |
| Notifications, clipboard, the pointer's position, global shortcuts without `keys` | a request each; each is a new capability to argue |
| Keys through InputMethodKit behind the same events | an application where the tap's way cannot be fixed |
| `std.web` hosted natively in the window | `std.web` stable and a page whose text protocol is the cost |
| The key handoff as a stack switch on one thread instead of two threads | bar 2 of §6 missed |
| Linux (evdev and uinput for keys, the status-notifier protocol for the item) | the trigger of [desktop-linux](desktop-linux.md) §3.4; the input method reaches Linux first as an IBus engine outside the repository (§3.1 there) |
| `zontan build` writing an application bundle; a code signer in Zontan | publication of a program that needs them (§4) |

## 4. The input method, outside the repository

Not part of this design; listed so the stages can be judged against a real program.

- **Rules library** (track E1, needs nothing here): keys in, edits out. Telex and VNI, tone placement, undo by a
  repeated key, restoring a word that is not Vietnamese, shortcuts, the legacy encodings. Written from the rules of
  the orthography and the public descriptions of the typing methods. The existing input methods are under licences
  [sources](../sources.md) does not let us read as code: nothing is copied or translated from them.
- **Program** (E2, on the session after stage 1; E3, real, after stages 2 to 4): the loop of §3.1, the settings
  page, per-application modes, the list of applications that need another way of typing.
- **Installer**: a Zontan program that writes the application bundle (executable, `Info.plist`, the page) and the
  launch agent file.
- **Bundle.** Not required (stage 0, §11.2): a bare executable is accepted, and the request dialog, the
  Accessibility list and Login Items name it by its file name. A bundle gives a display name and an icon only.
- **Launch agent file.** `RunAtLoad`, and `ProcessType` `Interactive`: without it launchd's default limits made keys
  late by up to 162 ms (§11.13).
- **Signature.** The Mach-O writer signs ad hoc, so macOS forgets the Accessibility grant at every rebuild
  (§11.3, measured). Signing with a self-made certificate keeps it: the designated requirement is then the
  identifier and the certificate's leaf hash, and a rebuild signed with the same certificate kept the grant. For
  other people a Developer ID and notarization are needed, and notarization is Apple's service in any case.

  **How a Zontan toolchain signs with a certificate: S1 + S2, chosen by the user 2026-12-06.** Stage 0 used Apple's
  `codesign`.

  | Option | Cost | What it gives |
  |---|---|---|
  | S1. Document it: `lib/doc/std.desktop.md` gives the two steps, make a certificate once and run `codesign` after each build | a page of text | the grant survives rebuilds on one's own machine; no source |
  | S2. The installer (§4, outside the repository) runs `codesign` through `std.process` | the installer needs `process` | the same, done by the program's own installer |
  | S3. `zontan build --sign <certificate> <key>` writes the CMS signature in the Mach-O writer | CMS signed data, a requirements blob and an RSA or ECDSA signer inside the compiler; the key must be a file, since reading the keychain needs the Security framework, another library at the boundary | no Apple tool for one's own machine; publication still needs Apple's notary service |

  S1 is written with `lib/doc/std.desktop.md` (stage 1) and S2 belongs to the installer of E3. S3 stays in §3.9
  behind "publication": even then notarization keeps an Apple step, so a signer of ours removes no tool for other
  people.

## 5. Tests

| What | How |
|---|---|
| Surface, effects, gate, session | golden kind `desktop` under `tests/desktop`, equal on the three hosts; the capability cases (`keys` missing, each flag, E0305) in `tests/capabilities` |
| The tap, real | a loopback case on `verify.sh --mac`: a typist helper posts keys, the program's tap sees them and replaces some, and a second, listen-only tap compares what came out. The keys come from a second process because the runtime's own posts never come back to its tap (§3.3, §11.7). Skipped with a message when the permission is missing |
| Permission lost | the session's `lost` line in the golden cases; the real revoke is a hand step of stage 2, run once with the user's yes, since stage 0 saw it hang input (§11.4) |
| The keyboard cannot lock | the same case with a program that never answers: every key arrives within the verdict time |
| Menu bar item, window | a case that opens both, sends a page message each way and closes; it checks the events, not the pixels. The look is a hand list of six lines in the stage's proofs |
| The window's reach | a page that tries `fetch` and a navigation: both fail, and a local listener sees no connection |
| Unchanged programs | every existing golden binary equal byte for byte before and after each stage |
| Agents | one eval task on the session (a text expander: typed abbreviations replaced), Zontan against Go with the same line protocol |

## 6. Bars

| # | Bar | Note |
|---|---|---|
| 1 | Programs that do not reach `std.desktop`: byte-identical, all targets | checked per stage. Stage 0, macOS only: hello, `bench/perf/http_server`, `bench/perf/json` and `compiler/zontan.zt` built by main's compiler and by the spike's (several libraries in the writer) were identical; Linux and wasm not checked, the change touched `macho.zt` and the import record only |
| 2 | Time added to a key by the tap, program answering at once: p99 <= 100 microseconds | absolute, not 1.0x: a C tap answers inside its callback, and two thread wake-ups are the price of "no Zontan code in a callback". The C number is reported beside it. If missed: the stack-switch form of §3.9. Stage 0 (spike, hand-written arm64, macOS 26): started from the VS Code terminal, 249 keys p50 7.8 / p99 11.2 / max 22.2 µs, against 0.4 / 0.7 µs for the verdict inside the callback (456 keys); as a launch agent with the priority rule of §3.7, p99 41.4 and 39.0 µs in two runs (355 and 328 keys). Met; without the priority rule it is missed by far (§11.13). Runtime (§14.7, 2026-12-07): key down p99 72.7 and 66.8 µs as a launch agent. Met |
| 3 | No wake-up while nothing is typed; CPU time for 10,000 keys <= 1.0x a C program with the same tap and menu bar item (for keys reworded 2026-12-07 to `handoff.c` mode `app` by instructions, §14.4, §14.8) | |
| 4 | Peak memory of the three example programs (keys only; menu bar item; window) <= 1.0x the same in C | AppKit and WebKit dominate both sides |
| 5 | Self-build time <= 1.01x, compiler suites unchanged | |
| 6 | SPEC grows by the two effect names, and `js` with web stage 9; the module is taught by `lib/doc/std.desktop.md` | SPEC is 13.0k tokens |
| 7 | Binary size of the three examples | reported |

## 7. Capability and memory-safety claims

- **Capability.** A program whose manifest lists `desktop, keys` and not `net` or `process` cannot send what is
  typed anywhere: no code path makes a network call (closed world, no FFI), the window has no network and no
  navigation (§3.5), and `fs` grants bound what it writes. The exception is what the user does by hand: a copy made
  inside a click and, without the sandbox, the `Services` menu ([capabilities](../capabilities.md)). The kernel layer is absent (§3.6); the text of
  [capabilities](../capabilities.md) must say so in the row of these two effects.
- **Memory safety.** The shims are native code the compiler emits, in the same class as the libSystem shims and
  the signal handler: inside the trusted base, listed by the native audit, which is re-run at stage 5. Queue
  records are copied at the boundary (§3.7). The stages follow the slot and guard rules of
  [memory-safety](memory-safety.md) as they stand when each stage starts.

## 8. Documents to change

| Document | Change | When |
|---|---|---|
| [direction](../direction.md) §6.1, [goals](../goals.md) goal 2 | the two approvals of 2026-12-06 | with this note |
| SPEC §7, `lib/doc/std.desktop.md`, `lib/doc/topics` | effects, the module, the session | stage 1 |
| [capabilities](../capabilities.md) §4.1 and §5, [sandbox](../sandbox.md) | flags, the usage error, the claim of §7 | stage 1, final text stage 5 |
| [web](web.md) §3.9 and §9, `lib/doc/std.web.md` | stage 9 as built, the window handler | stage 4 |
| [shapes](../shapes.md) | a row S46 "a menu bar utility that sees and changes keys (input method, text expander)", `none` until stage 3 | stage 5 |
| [memory-safety](memory-safety.md), [native-audit](native-audit.md) | the new shims | stage 5 |

## 9. Stages

One compiler branch at a time. Each stage: tests first, `zt-ubuntu-verify` and `verify.sh --mac`, the x86-64
golden, the bars of §6 that apply.

| Stage | Content | Needs | Model |
|---|---|---|---|
| 0 | Spike on a branch that never merges: several dylibs in the writer; one binary that shows a letter in the menu bar, replaces one key and opens a window with an existing page; the answers to §11 written into this note. DONE 2026-12-06 (branch `desktop-spike`, last commit 5a413130), open parts listed in §11 | nothing | large xhigh |
| 1 | Surface and session: `lib/std/desktop.zt`, the intrinsics lowered to `desktop_session.zt`, effects `desktop` and `keys`, the flags, manifest, `--session`, E0305, golden kind `desktop`, the doc topic | stage 0's answers | large high |
| 2 | Real keys: imports with libraries, the start on two threads, the priority rule, queue, tap stub, verdict, `replace`, `press`, `Click`, the permission path and watch, `KeysLost`, loopback and no-lock cases, a loopback case that `press` before the pending key's replacement reaches the application in call order, bars 1 to 3 | 1 | large high |
| 3 | Menu bar item and front application: the registered class, requests to the first thread, `set_status`, `front_app`, `FrontApp`, `MenuPicked` | 2 | large high |
| 4 | Window: web stage 9 (`send_js`, `listen_js`, effect `js`), `open_window`, `send_page`, `close_window`, the policy and navigation refusal, the reach test, a std.web test driver function that delivers a message from the program to the page (`message(page, text)`; final name chosen here, consistent with `listen_js`) | 3 | large high |
| 5 | Numbers against the C programs, the missed-bar rows, native-audit re-run, the documents of §8, the eval task | 4 | mid medium |
| E1 | The rules library, outside the repository | nothing | large high |
| E2, E3 | The input method on the session, then real, with its installer | 1; 2 to 4 | large high |

Stage 0 and E1 can start now: neither merges into the compiler. None of stages 1 to 4 is a gate of 0.3
([direction](../direction.md) §9). **The user's choice (2026-12-06):** stage 1 runs in parallel with memory-safety
stage 3 part 2, since it touches the checker, the driver, std and the docs but not the runtime's builders; stage 2
waits for the merge of stage 3 part 2, which changes the same builders as the tap stub and the queue here. Stages 3
and 4 follow stage 2. The plan of stage 1 is §12.

**The user's choice (2026-12-08):** the input method (§4) runs for real now, keys only (E3a), with no compiler change,
beside the memory-safety work; each run with a real tap is still asked. This splits E3 of the table above: E3a is real
keys only and needs stage 2, E3b is the installable program with its installer. Stage 3 runs right after memory-safety stage 3
part 3 merges, before its part 4: it is what makes the per-application modes and the autocomplete fix work, both keyed
on `front_app`. The settings file covers the window until stage 4.

**The user's choice (2026-12-09):** stage 4 is planned now (§16) and built right after its plan is approved, before
memory-safety stage 3 part 4, which has no plan and no branch yet and covers the new WebKit shims when it runs.

**The user's decision (2026-12-11):** stages 1 to 4 are the end of the desktop work. Stage 5 (numbers, documents, eval
task) still closes stage 4. No stage 6 exists until a concrete program needs something stages 1 to 4 do not give.

Stage 0 would have ended the design if a binary written by our Mach-O writer could not host AppKit at all. It can
(§11.9), so the design stands.

## 10. Expensive to reverse: approved 2026-12-06

1. **The macOS boundary grows** (approved 2026-12-06): libobjc, CoreFoundation, CoreGraphics, ApplicationServices,
   AppKit and WebKit, imported by runtime shims for `std.desktop` only. User code still has no `extern`.
2. **The window is a system webview around a `--target web` page** (approved 2026-12-06). "Native GUI: no" stands:
   no widget, layout or drawing API.
3. **Events are values in one stream**; no Zontan code runs in a callback; a key is answered by `replace` or goes
   through at the next `next_event`.
4. **The verdict time**: a late answer is `false` and types nothing.
5. **One module, two effects** (`desktop`, `keys`), two flags without lists.
6. **The window has no network and no navigation.**
7. **The reference session and `--session`**; real only on macOS, E0305 elsewhere.
8. **`--sandbox` applies the profile of §11.12 to these grants.** The exit condition of the first wording, a holding profile, is met (2026-12-06).
9. **The first thread belongs to the system's event loop** in a program that reaches `open_shell`.
10. **Bar 2 is absolute**, not a ratio to C.
11. **`press` with a pending key follows call order** (approved 2026-12-07): the pressed key reaches the application before the replacement.
12. **The page bridge stays in stage 4** (approved 2026-12-07), with a std.web test driver function from program to page added to its scope.

## 11. Facts of stage 0: read, then measured

None of these was settled by a document in the repository. A reading of Apple's documentation, its developer forums
and the documents of other key-tap tools on 2026-12-06 gave the "read" column. Stage 0 measured the last column the
same day on the development Mac (macOS 26), from the VS Code terminal unless the row says otherwise. Evidence:
branch `desktop-spike` (never merges), commits 84c94f76, 995b0b04 and 5a413130; one log per run in `spike/runs/`,
and `spike/runs/observations-2026-12-06.txt` with what the user saw. The spike is hand-written arm64 assembled by
`spike/gen.zt` with the repository's `arm64.zt` and `macho.zt`. macOS 15 was not run.

| # | Fact | Read (not run) | Measured, macOS 26, 2026-12-06 |
|---|---|---|---|
| 1 | The permission of an active tap | Accessibility, which covers listening and posting; a listen-only tap needs Input Monitoring instead. Without it the tap's creation returns null. Apple's engineers say so on the forums; no reference page does | **Partly refuted.** Without Accessibility an active tap is null (Terminal.app, launch agent). A listen-only tap without any grant is created, sees nothing and shows no dialog (Terminal.app, the user typing in TextEdit): a created tap proves nothing, hence the check of §3.3. With Accessibility alone (launch agent) `AXIsProcessTrusted`, `CGPreflightListenEventAccess` and `CGPreflightPostEventAccess` are all true: Input Monitoring is not needed |
| 2 | Who is charged | a program started from a terminal is charged to the terminal; a launch agent is charged to itself. One report says the Accessibility list of macOS 26 refuses a bare executable, which would make the bundle of §4 required, not optional | **Confirmed; the report is refuted.** From the VS Code terminal: charged to VS Code (its grant, all checks true). From Terminal.app: to Terminal (all false). A launch agent: to itself. A bare executable with an ad hoc signature is accepted: the dialog, the Accessibility list and Login Items name it by its file name, and once enabled its active tap works. **Open:** the bundle form, which no longer decides anything (§4) |
| 3 | The grant across rebuilds | an ad hoc signature has no stable identity, so each build is new code to the system; a self-made certificate keeps the grant (documented by two tools, not by Apple) | **Confirmed.** An ad hoc rebuild (new code hash, same path and name) lost the grant: all checks false, tap null. Signed with a self-made certificate (designated requirement: identifier and leaf hash), a rebuild signed with the same certificate kept it. The signing used Apple's `codesign`; how a Zontan toolchain signs is the user's choice (§4) |
| 4 | Taking the permission away while the tap runs | a report acknowledged by Apple says system input can hang | **Confirmed: input hangs.** The user turned the switch off while typing (launch agent): keyboard and mouse hung until the process exited at its 40 s watchdog. The 100 ms poll saw `AXIsProcessTrusted` false; the callback then got two timeout disables, and the spike enabled the tap again each time. Not separated: the tap merely existing, or its re-enabling without the permission. The design covers both (§3.3, §3.7). **Second run (`spike/runs/agent-revoke-drop-2026-12-06.txt`):** the poll removed the tap (disabled and invalidated) the moment `AXIsProcessTrusted` read false and nothing re-enabled it; no hang, no timeout disable. So the hang came from the tap staying or being re-enabled without the permission; removing it at once avoids it, in three removals of one run. §3.3's abort stays as the fallback only |
| 5 | The system's limit on a tap's answer | no figure is published. The system disables a slow tap and says so through the callback, though two reports never saw that event | **Measured.** A key held 250 ms × n: holds up to 1.0 s were never disabled (4), holds of 1.25 s or more always were (16). The callback received the timeout event 15 times, so the two reports are refuted here; enabling again worked, and a 100 ms `CGEventTapIsEnabled` poll agreed. The limit lies in (1.0 s, 1.25 s], about twenty times the verdict time of §3.3. **Open:** whether the timed-out key went through or was lost (not counted) |
| 6 | Text per posted event | about 20 UTF-16 units, from two community sources | **More than read, in one application.** One posted event carrying 46 UTF-16 units typed all of them in TextEdit. The runtime splits at 20 (§3.7). **Open:** other applications (browsers, terminals, Electron) |
| 7 | Typed keys and our own tap | events posted from inside the callback are seen only by later taps; a source's user data marks events posted from elsewhere | **Confirmed for posts from inside the callback.** Replacements posted with `CGEventTapPostEvent` and the user-data mark never reached our own tap (0 in every run). **Open:** keys posted from outside a callback (`press`), where the mark does the filtering; first run in the loopback case of stage 2 |
| 8 | Secure input | the tap gets no keys, or keys without content; not stated by Apple | **No keys at all.** About ten letters typed into a Safari password field: the listen-only tap saw 0 events, and `ioreg` named Safari as the owner of secure input (`kCGSSessionSecureInputPID`) |
| 9 | A binary without Objective-C metadata hosts AppKit | nothing found that requires a metadata section; classes made at run time are dispatched by selector. Whether the page-message handler needs its protocol added, and whether classic bind opcodes work with several library ordinals, is not confirmed. Sending a message needs the method's exact signature; there is no separate entry for struct returns on arm64 | **Holds.** The writer's binary, several libraries bound by classic opcodes, hosted AppKit and WebKit. Ten menu picks reached the class made at run time. Page messages arrived although `objc_getProtocol("WKScriptMessageHandler")` returned null and the class declares no protocol: none is needed. AppKit's install name is `Versions/C` (§3.7). The design stands |
| 10 | A process outside a bundle shows a menu bar item and a window | it works in practice for other runtimes; Apple promises nothing, and old reports say a window may not come to the front | **Holds from a terminal.** The bare executable started from the VS Code terminal showed its status item, and its window came to the front over VS Code. **Open:** the window from a launch agent (only the tap ran there) |
| 11 | The page in the window | a one-file page carries its module inline and starts from bytes, so the file and media-type limits reported for pages that fetch their module should not apply | **Holds.** A `tests/web` counter page showed and worked; the policy failed its `fetch` ("Load failed"); the navigation delegate refused a navigation to a local address; program-to-page (`evaluateJavaScript`) and page-to-program messages both arrived |
| 12 | A sandbox profile that holds AppKit and a tap | none published. WebKit's own profile names the window-server services a profile would need; key-tap tools run unsandboxed | **Holds, minimal profile found.** Evidence: `spike/runs/sandbox-window-2026-12-06.txt` (tags m054-m064, what fails without each rule) and `spike/runs/sandbox-tap-2026-12-06.txt` (t, n, p runs), commit 8559732f. A `(deny default)` profile applied in-process with `sandbox_init` held the status item, the window, page messages both ways and the active tap ("âââb" typed through the tap, 3/3 and once more with the final form). Rules: a base (process-fork, signal same-sandbox, sysctl-read, file-read-metadata, tty ioctl, write `/dev/null`), read of `/usr` and `/System`, mach-lookup of `com.apple.windowserver.active`, `com.apple.CARenderServer`, `com.apple.windowmanager.server`, `com.apple.controlcenter.statusitems`, `com.apple.tccd.system`, and xpc-service-name `com.apple.WebKit.GPU`, `.Networking`, `.WebContent`. The tap needs no rule of its own. **`tccd.system`:** without it the tap still works but `AXIsProcessTrusted` and both `CGPreflight` checks read 0 (t02), so the check of §3.3 and the permission watch would misread. **`nsurlsessiond`:** WebKit starts its helpers only if the host may look up it or carries `com.apple.security.network.client` (n02, n03). The lookup rule opens a path past the profile: a deny-default process whose own connect failed with EPERM got `nsurlsessiond` to send a request to a loopback listener (p01; p02 without the rule: nothing). The entitlement does not (p03). Decided: entitlement. **Webview network:** the page needs `com.apple.WebKit.Networking`, which runs under WebKit's sandbox; with the page's policy removed it fetched a loopback address under a deny-default host (n01, n02). Decided: the claim for windows rests on the shim of §3.5. **Data store:** ephemeral; a persistent one needs more rules (§3.5). **Preferences:** user preferences stay unreadable, nothing visible broke, the window may not see the user's appearance and language settings (not checked visually). About 1,670 harmless denials per run remain (diagnosticd, lsd, the executable's directory, libinfo, passwd) |
| 13 | Start at login | a launch agent file works for an executable outside a bundle; the system lists it under the signer's name, or the executable's name when unsigned | **Holds, with a cost found.** A launch agent with `RunAtLoad`, loaded with `launchctl bootstrap` (the substitute for logging out and in that the user approved), ran the executable; Login Items lists it under the executable's name (ad hoc signature). Under launchd's default limits keys were late: 168 keys, p50 1.2 ms, p99 162 ms, 11 past the verdict time, one disable, stutter felt. `ProcessType` `Interactive`: 390 keys, p99 152.5 µs. With the priority rule of §3.7 as well: p99 41.4 and 39.0 µs. **Open:** a real log-out and log-in |

Open after stage 0:

- **Row 12** is closed. New items for stage 1: the Mach-O writer emits an entitlements blob in the code signature
  (XML in slot -5, DER in slot -7 of the superblob, hashed in the code directory's special slots) for `std.desktop`
  programs, and with signing S2 the certificate signs over it; the `WKContentRuleList` layer of §3.5 is built and
  measured; [sandbox](../sandbox.md) states the window limit when it changes (stage 1/5, §8).
- **Row 4** is closed: removing the tap at once avoids the hang (second run).
- **The rest** (row 2 bundle, row 5 lost key, row 6 other applications, row 7 `press`, row 10 window from a launch
  agent, row 13 real log-in) are answered by the cases of stages 2 and 3; none blocks stage 1.
- **macOS 15** was not run. The tap rows need an Accessibility grant on the runner, which is not tried yet; the
  window rows and bar 1 do not.

Two things the reading changes in §3.7 already: autorelease pools are made through the public class (the pool
functions of libobjc are not public interface), and the key functions bind to CoreGraphics while the permission
check binds to ApplicationServices.

## 12. Stage 1 plan: surface and session

Status: APPROVED by the user 2026-12-06, with the two moves of §12.1, on branch `desktop-s1` (worktree
`../zontan-desktop-s1`, from `desktop-shell`). The surface is §3.2 as approved (§10 points 3, 5, 7); this section only
settles how it is built and what the session does at its edges.

### 12.1 What stage 1 is

Every host can check, test and run a `std.desktop` program against the reference session; no host runs it for real.
Stage 1 adds no native code, no import and no runtime change: `lib/std/desktop.zt` calls
`lib/std/desktop_session.zt`, which is plain Zontan over the `std.native` reads and writes of standard input and
output that `std.web`'s session already uses. A real build or run, macOS included, is E0305 until stage 2. So
golden output is the same on the three hosts, and stage 1 cannot change a binary that does not import the module.

Moved out of stage 1 (approved 2026-12-06; §11 placed them here before the stage was planned):

| Item | Moves to | Why |
|---|---|---|
| Entitlements blob in the Mach-O writer (slots -5, -7) | stage 2 | nothing reaches it in stage 1: there is no real `std.desktop` binary to carry it, and its proof is `codesign -d --entitlements` plus a real run on the first such binary |
| `WKContentRuleList` built and measured | stage 4 | it is a layer of the window; measuring it needs the webview the spike had and stage 4 builds |
| [sandbox](../sandbox.md) window limit | stage 1, text only | measured already (§11.12); stated with the flags |

### 12.2 Decisions at the session's edges (decided for agents)

| Question | Decision | Why |
|---|---|---|
| How the session is chosen | `--session` on `zontan run`, `zontan test` and `zontan build` (native targets). It lifts E0305; in stage 1 the code is the same with or without it | `build` too, so golden runs build once like every other kind; stage 2 turns it into a lowered constant as `web_hosted` is |
| E0305 | a program whose lowered IR reaches a function of `<std>/desktop.zt`, built or run without `--session`, on any target; wasm and `--target web` always (no `--session` there). Span: the `import std.desktop` item of each user module that imports it. Text: "`std.desktop` runs on macOS; use `--session` here" off macOS, "`std.desktop` is not built for macOS yet (stage 1); use `--session`" on macOS until stage 2 | the import is the one place every such program has; reach in IR, as `reaches_web_start`, so a program that imports it and never calls it still builds |
| `zontan check` | passes everywhere, no gate | §3.8 |
| `Shell` | opaque like `Regex` and `Page` (`opaque_names_of`, `source_of` "`open_shell`") | E0247 already covers "cannot be built" |
| Session state | one record in a `slot_*` slot (`std.web` keeps its page the same way): opened, keys watched, permission, pending key, late flag, front application, window open, the unread input | `Shell` is passed by value |
| Reading lines | lazily, one line per need, through `sys_read` on fd 0 with the buffer in the state; output through `sys_write` on fd 1 | an agent can drive the session interactively; reading all input at `open_shell` would block |
| Line syntax | the words of §3.8; text arguments use the escapes of the `std.web` script (`unescape` of `web_dom`), so `key \s` is a space | one escape rule for both sessions |
| End of input | `next_event` and `next_event_within` first let a pending key through (`pass`), then end the process with exit 0 | a real shell's loop never ends; a session must, and a clean exit keeps golden output simple |
| `tick` (new line) | `next_event_within` returns `None`; `next_event` skips it | without it `next_event_within` has no way to show the time running out |
| Keys before `watch_keys` | `key`, `code`, `up`, `modifiers`, `click` lines are read and dropped, nothing printed | what the real tap does: they are not reported (§3.2) |
| `deny` | read by `watch_keys` when it is the next line: consumed, `Err`. Any other next line is left for `next_event` | `watch_keys` runs before the first `next_event`, so it must look ahead |
| `lost`, `grant` | `lost` gives `KeysLost`, drops the watch and lets a pending key through; `watch_keys` is `Err` until `next_event` has read a `grant` (no event of its own) | §3.3 |
| `late` | the next answer to a pending key is late: `replace` returns `false`, prints nothing, and the key prints `pass` when it is released | §3.3 |
| `replace` without a pending key | `false`, prints nothing | the same rule as a late answer |
| `press` output | `press <code> [shift] [control] [option] [command]`, the input words | one syntax both ways |
| `status` output | `status <title> | <entries>`, entries joined by ` | `, a checked item ends in `*`, a separator is `-` | §3.8 example |
| `window` output | `window <title> <width>x<height>`; the page text is not printed. A second `open_window` while open prints nothing and returns `Ok` | §3.5 |
| `message`, `close` without a window | malformed: exit 2 naming the line | an agent's script error, not a system event |
| `front_app` before any `front` line | `session` | a fixed, visible value |
| Malformed line | stderr `session line <n>: <problem>`, exit 2 | §3.8 |

### 12.3 Steps

Each step ends with its own tests passing; the stage ends with the verify of §12.5.

1. **Effects.** `desktop` and `keys` in `compiler/types.zt` (`effect_names`, `EFFECT_COUNT` 9 to 11); E0303's
   hints for a page (`web_gate.zt`: "a web page has no `desktop`"). Compiler tests: the names are known, E0301's
   list grows, a page with either is E0303.
2. **Run policy.** `--allow-desktop`, `--allow-keys` without a list (`grant_kinds`, `policy_flag`, `missing_grant`,
   the manifest lines `allow-desktop *`, `policy_flags` back). Lists are a usage error. `--sandbox` with either grant
   changes nothing in stage 1 (the session needs no system service); the profile of §11.12 comes with stage 2.
3. **Module.** `lib/std/desktop.zt`: the sixteen names of §3.2, each a call into `desktop_session.zt`;
   `lib/std/desktop_session.zt` (internal, not importable by users, as `web_dom`): the state, the reader, the line
   parser and the printer of §12.2; `Shell` opaque. Std tests in both files for the parser and printer.
   Regenerate `compiler/stdlib.zt` with the existing embed step.
4. **Driver.** `--session` in the run, test and build options; the E0305 gate beside `page_allowed` in
   `compiler/zontan.zt` (a small `desktop_gate.zt` if it grows past one function); `zontan doc std.desktop`.
5. **Golden kind `desktop`.** `tests/desktop/<name>.zt` + `.script` + `expected/`; `run_job` runs
   `zontan run <name>.zt --session < <name>.script`; listed for native hosts only. Cases: `expander` (the text
   expander of §5, replace and pass), `menu` (status, pick, front), `window` (open, message both ways, close,
   reopen), `permission` (deny, lost, grant, retry on `tick`), `late`, `unwatched` (keys dropped before
   `watch_keys`), `bad_line` (exit 2), `second_shell` (`Err`), `end` (pending key at end of input).
6. **Capability cases** in `tests/capabilities`: `watch_keys` without `keys` (E0300), `--allow-desktop` alone gates
   `keys` (E0302), both flags pass, the manifest lines, `--allow-keys=x` refused, build without `--session` (E0305,
   same text on the three hosts in stage 1), `--target web` and wasm (E0305), `zontan check` passes.
7. **Documents.** `lib/doc/std.desktop.md` (the module, the session lines, the example loop with tests of a pure
   `handle`, S1 signing steps of §4); `lib/doc/topics` row; SPEC §7 effect list grows by "`desktop` and `keys`
   (`std.desktop`)" and nothing else (bar 6); [capabilities](../capabilities.md) §4.1 and §5 (flags, manifest,
   the claim of §7 with "no kernel layer" for windows); [sandbox](../sandbox.md) (the two grants and the window
   limit of §3.5). The doc runner (`doc_programs_pass`) passes `--session` for a file that imports `std.desktop`.

### 12.3.1 Decided while building steps 1 to 7 (2026-12-06)

| Question | Decision | Why |
|---|---|---|
| `replace` of §3.2 | named `replace_key(shell, erase, text)` | `replace` is a prelude name (E0203) |
| Session state | a twelfth task slot `desktop_session`, last in `compiler/slots.zt`; 12 slots x 8 bytes keep the 96-byte, 16-aligned reservation of 11, so no binary changes. A thirteenth slot would change every binary | `Shell` is passed by value |
| End of the process | `session_exit[T](code)` in `std.native`, the builtin `exit` under a second name; arm64 and x86-64 only, wasm never sees it (E0305) | `std.env.exit` needs `env`, which `desktop` must not imply |
| Key lines | `key <text>` gives code -1; modifier words gain `caps_lock` and `repeat`, so every field of `KeyEvent` is testable; `\s` is a space in text arguments | the session must reach every field |
| Edges | `lost` while not watching only drops the permission; `close_window` prints `window closed` and the next event is `WindowClosed`; `send_page` without a window prints nothing; a window size of 0 or less is `Err` | §12.2 extended to the cases building met |
| Output text | `\`, newline and tab escaped as in the input | one line per output |
| `--session` place | before the file, as every flag of `run`: `zontan run --session main.zt`; after the file it is the program's argument | the driver's one rule |
| E0305 for wasm and web | its own text, "`std.desktop` runs on macOS, not in a wasm program or a web page"; `--session` with those targets is a usage error | `--session` cannot help there |
| Tests | `zontan test` cannot end at the end of input (an exit ends the runner): the doc puts decisions in a pure `handle`, tested without `--session`, and the loop in session scripts | §12.2 end of input |
| Capability cases | E0305 cases name `--target linux-x86-64` or `macos-arm64`, so the text is the same on the three hosts | golden has no macOS-only expected files |

### 12.4 Bars of stage 1

| # | Bar | How | Result (2026-12-06) |
|---|---|---|---|
| 1 | Programs that do not reach `std.desktop` byte-identical, all targets | every golden binary of main and of `desktop-s1` compared (arm64 Linux, macOS, x86-64, wasm) | met: 1,773 of 1,972 identical; the other 199 are 196 builds that fail on both sides (172 wasm without `std.process`; 24 native: test-only files without `main`, shapes whose library is not next to them, and the two capability cases new on the branch; logs differ only by the repository path) and `capabilities/web_gate` on the three native targets, whose source gained `desktop, keys` in its `uses` line; main's `web_gate.zt` builds byte-identical with both compilers on the three native targets |
| 5 | Self-build <= 1.01x, compiler suites unchanged | self-build timing, three runs each side | met: 1.003x instructions retired (`/usr/bin/time -l`, macOS, `bin/zontan build compiler/zontan.zt`, five interleaved runs: main 109.26 G, branch 109.56 G median); user time 1.010x median, 1.001x min; the cost is the larger embedded std (main's compiler on the branch source +0.2%, the branch compiler on main's source -0.05%); a first three-run reading of 1.033x was load on the machine |
| 6 | SPEC grows by the two effect names only | diff of SPEC.md | met: the effect sentence only |
| - | Golden `desktop` equal on the three hosts | the same expected files pass on Ubuntu, Docker arm64, `--mac` | met |

Bars 2 to 4 and 7 have nothing to measure before stage 2.

### 12.5 Verify and merge

`zt-ubuntu-verify` first, Docker arm64 and `verify.sh --mac` started in parallel with it (one of each at a time,
private `ZT_ORACLE`; memory-safety stage 3 part 2 verifies in its own worktree), the x86-64 golden. Merge into main
when the user agrees; stage 2 then waits for the merge of memory-safety stage 3 part 2.

Result (2026-12-06, a8a7e2df): Ubuntu `verify: ok`, Docker arm64 `verify: ok`. `--mac` failed on two cases that
fail on main too: `tests/stdout` "claimed signal during a slow write" (fails alone on an idle machine on both) and
`tests/terminal` `not_terminal` (fails only under load, passes three of three alone on both). x86-64 golden 1,469
pass, 5 fail, the same five fail on main (`tests/net` child pipes exit 143, `tests/capabilities` shared policy usage
error).

## 13. Stage 2a: the binary side of stage 2 (2026-12-07)

Stage 2 is split in two (the user, 2026-12-07). Stage 2a builds the parts that touch no file memory-safety stage 3
part 2 changes: imports with libraries (§3.7), the entitlements blob (§3.6), the sandbox profile of §11.12. Nothing
reaches them yet: every real `std.desktop` build is still E0305, so the bar is that every existing binary stays
byte-identical. Stage 2b (threads, queue, tap stub, permission, E0305 lifted) waits for the merge of stage 3 part 2
and wires the three items in `compiler/codegen.zt` and `lib/runtime.zt`.

### 13.1 Decided while building (2026-12-07)

| Question | Decision | Why |
|---|---|---|
| Library of an import | `Import.library`; `import_slot` keeps libSystem, `import_slot_from(asm, library, name)` names another. libSystem is always ordinal 1; other libraries follow in the order first reached; more than 15 is `unreachable` (the bind opcode's immediate ordinal) | a program reaching only libSystem keeps today's 12 commands and bind bytes; six frameworks fit |
| Where the entitlements live | `Asm.entitlements: List[Str]`, keys whose value is `true`, empty by default; `write_macho` reads it | `write_macho` is called from `compiler/codegen.zt` (stage 3 part 2's file); stage 2b sets the field there, as it sets the `desktop` flag |
| Shape of the signature with entitlements | what `codesign -s - --entitlements` writes (read on Darwin 25.6): an empty requirements blob in slot 2, the XML plist in slot 5, the DER form in slot 7, their hashes in special slots -2, -5, -7 of a CodeDirectory with 7 special slots, flags ad hoc (0x2) instead of ad hoc + linker-signed; keys sorted; DER as `[APPLICATION 16] { INTEGER 1, [16] { SEQUENCE { UTF8String key, BOOLEAN true } ... } }`. Left out: the empty 8-byte CMS wrapper codesign adds | the system's own tool is the oracle; `codesign -v` accepts the signature without the CMS wrapper |
| Empty entitlements | the signature is today's byte for byte: one blob, no special slots, ad hoc + linker-signed | bar 1 |
| Proof of the blob | compiler tests: the XML and DER blobs equal codesign's byte for byte, each blob's hash sits in its special slot, DER long lengths. Once by hand: `hello` built with the field set by a temporary line in codegen (not committed): `codesign -v` passes, `codesign -d --entitlements -` shows `com.apple.security.network.client` = true, the binary runs and prints `hello` | a test that runs `codesign` would need macOS; the Linux hosts run the same compiler suites |
| Sandbox profile | `seatbelt_desktop_profile(rules)` in `std.sandbox`: today's profile for the same rules, then read of `/usr` and `/System` and mach-lookup of the five global names and three WebKit xpc services of §11.12; no `nsurlsessiond` | `SeatbeltRules` is built in `lib/runtime.zt` (stage 3 part 2's file), so no new field: stage 2b's runtime calls this function when the policy grants `desktop` or `keys` and the run is not `--session` |
| One profile for both grants | a program with `keys` only gets the window rules too | the tap was measured only under the full profile (§11.12); a narrower one for `keys` waits for its own measurement |
| Profile text | the new lines parse: `sandbox-exec -p` runs a program under them, a misspelt filter is refused with a parse error | the string tests check text only |

### 13.2 Bars and verify of stage 2a

| # | Bar | Result (2026-12-07) |
|---|---|---|
| 1 | Every existing binary byte-identical, all targets (`zt-byte-identity`, golden included, main a6d8c64d vs branch) | met: 1,776 of 1,972 identical; the other 196 are builds that fail on both sides (the same 196 as §12.4) |
| 2 | Self-build instructions retired <= 1.01x main (compiler/ `zontan build zontan.zt`, 5 runs interleaved, Mac arm64) | met: branch 109.722 G vs main 109.464 G, 1.0024x (per-run ratios 1.0019 to 1.0025) |

| Host | Verify | Result (2026-12-07, branch at 330fc438) |
|---|---|---|
| Ubuntu x86-64 (`--host`) | full | ok: native and no-opt golden 740/0, checks 654 s |
| Docker arm64 | full | ok: golden 455/0, wasm golden 455/0, fuzz seeds 1-5 0 mismatched |
| macOS (`--mac`) | full | ok: golden and wasm golden 455/0, checks 391 s |
| x86-64 golden (Docker amd64) | golden | 1,469 pass, 5 fail; the same 5 fail on main (tests/net child pipes exit 143 on three modes, tests/capabilities shared policy usage error on two) |

## 14. Stage 2b plan: real keys (2026-12-07)

Status: APPROVED by the user 2026-12-07, on branch `desktop-s2b` (worktree `../zontan-desktop-s2b`, from main 65051015, after the merge of
memory-safety stage 3 part 2). Stage 2b wires the three items of §13 into the compiler and runtime and makes a real
`std.desktop` build run on macOS arm64 with keys: the start on two threads, the event loop, the queue, the tap stub
and verdict, `replace_key`, `press`, `Click`, the permission path and watch, `KeysLost`, the priority rule, the
sandbox profile. Menu bar item and front application stay in stage 3, the window in stage 4: until then their
functions are `Err` or do nothing on a real build (14.2). Every choice below was decided for agents.

### 14.1 Shape

- **Session or real is a lowered constant**, as `web_hosted` is: `desktop_native()` in `std.native` is true when the
  target is `macos-arm64` and the build has no `--session`. `lib/std/desktop.zt` branches on it per function; the
  session branch is today's code, the real branch calls the intrinsics of 14.2. A build lowers only one branch, so
  session binaries and every golden `desktop` case stay byte-identical, and a Linux or wasm build never sees an
  intrinsic.
- **The first thread** (stage 2b builds this once for all later stages): when the program reaches a `desktop_*`
  intrinsic, the assembler flag `desktop` is set. The start keeps the process's own stack in a word, maps main's
  context as today, starts a thread on that context with the existing Darwin thread start (`start_darwin_thread`'s
  shim) whose entry runs today's start sequence (start calls, `main`, flush, exit with `__exit`), then returns the
  first thread to its own stack and runs the loop routine: an autorelease pool, `NSApplication` with the accessory
  activation policy (no Dock icon), the request source, `[NSApp run]`. The first thread has no context and no heap:
  its stubs touch only the desktop words in bss.
- **Requests, program to first thread**: one request record in bss (kind, arguments, answer, done word). The program
  thread fills it, signals a version-0 `CFRunLoopSource` and wakes the main run loop, then waits on the done word
  (`__ulock_wait`). The source's perform stub runs the request on the first thread inside an autorelease pool and
  wakes the waiter. `Shell` is unique (E0247), so one requester exists; no lock.
- **Events, first thread to program**: a ring of 16 records of 128 bytes in bss with a head and a tail sequence word.
  A stub writes a record, bumps the tail with release order and calls `__ulock_wake`. Record: kind, sequence, key
  code, flags word, UTF-16 unit count, up to 20 UTF-16 units (the most one system key event carries). A full ring drops the new record if it is a `Click`
  and counts it; a key never finds the ring full, since the stub holds at most one key at a time and the program
  reads in order (a full ring with a key arriving lets that key through unreported: the keyboard cannot lock).
- **The verdict**: one verdict area in bss: the sequence of the key the stub waits for, the sequence answered, and
  an action list (presses, erase count, UTF-16 text) of at most 8,192 bytes. `next_event` first answers a pending
  key with "pass" if the program did not. The stub waits on the answered word for 50 ms from the key's arrival,
  then runs the action list in order with `CGEventTapPostEvent` and drops the key, or returns it. A `replace_key`
  whose sequence is no longer the one waited for returns `false`: its text is dropped and the presses queued before
  it are posted at once, so the call order holds.
- **Own posts are marked with the process**: the user-data field (42) holds a fixed tag plus `getpid()`, so a tap
  ignores only its own posts and keys posted by another Zontan program (the typist helper of 14.4) are seen.

### 14.2 Intrinsics and the module

| Intrinsic (`std.native`) | Runs on | Does |
|---|---|---|
| `desktop_native() -> Bool` | lowered | 14.1 |
| `desktop_open() -> Int` | program thread | 0, or 1 when a shell is open already |
| `desktop_watch() -> Int` | first thread (request) | gives the calling thread user-interactive QoS first; then on the first thread: `AXIsProcessTrusted` false: on the first call of the process `AXIsProcessTrustedWithOptions` with the prompt; returns 1. Else creates the active session tap at the head (key down, key up, flags changed, left/right/other mouse down), adds its source to the main loop's common modes, enables it, applies the priority rule of §3.7 (first-thread QoS, `beginActivityWithOptions:reason:` user-initiated + latency-critical, retained), starts the 100 ms permission timer; returns 0, or 2 when the tap is null although trusted. A second call while watching returns 0 |
| `desktop_next(record: Str, millis: Int) -> Int` | program thread | answers a pending key with pass, waits for a record (`millis` < 0: no limit), copies it into the caller's 128-byte `zeroed_str`, marks a key record pending; returns its kind or 0 at the time limit |
| `desktop_replace(erase: Int, units: Str) -> Bool` | program thread | appends erase and text to the action list and answers the pending key; `false` when nothing is pending or the stub stopped waiting |
| `desktop_press(code: Int, flags: Int) -> Int` | program thread | a key is pending and still waited for: appends the press to the action list (G2, call order); else posts down and up at the session with `CGEventPost`, marked; returns 0, or 1 when the list has no room (170 presses for one key) |
| `desktop_who() -> Int` | program thread | 1 when the parent process is launchd (`getppid() == 1`), else 0: who is charged in the `Err` text |

`lib/std/desktop.zt` real branch: `open_shell` maps 1 to the session's `Err` ("a program has one shell, and it is
open already"); `watch_keys` maps 1 to the `Err` of §3.3 ("keys need the Accessibility permission: turn it on in
System Settings > Privacy & Security > Accessibility for <who>, then call `watch_keys` again"; <who> is "this program
(<argv[0]>)" under launchd, whose argv[0] is the launch agent's first program argument, "the terminal or application
that started this program" otherwise) and 2 to "the system refused the key tap although the Accessibility
permission is on"; `next_event` / `next_event_within` decode the record (UTF-16 to `Str` and back are private functions there, a
lone surrogate becomes U+FFFD); `replace_key` encodes and refuses text over 2,040 UTF-16 units with an abort naming
the limit (a contract error, as `exit` outside 0..255); `press` packs the flags. Stage 3 and 4 functions on a real
build in stage 2b: `set_status` does nothing, `front_app` returns "", `open_window` returns
`Err("std.desktop: windows come with stage 4")`, `send_page` and `close_window` do nothing. Each line goes when its
stage lands.

Step 1 fixed the record and the flags (the texts above follow the session's wording, so a program tested on the
session reads the same `Err` on a real build). The record is 128 little-endian bytes: kind at 0 (1 key down, 2 key
up, 3 modifiers, 4 click, 5 keys lost; `desktop_next` returns it, 0 at the time limit), sequence at 8, key code at 16,
flags at 24, UTF-16 unit count at 32, up to 20 units at 40 (step 6 grew it from 64 bytes and 12 units). The flags word holds the system's own event-flag masks
(caps lock `0x10000`, shift `0x20000`, control `0x40000`, option `0x80000`, command `0x100000`, the stub masks the
rest away) plus autorepeat in bit 0; `desktop_press` takes the same masks. `units` of `desktop_replace` is the UTF-16
text as little-endian byte pairs. A negative `erase` counts as 0; a negative `millis` of `next_event_within` as 0,
one over 1,000,000,000 (about 11.6 days) as no limit, so the stub's deadline arithmetic cannot overflow.

The stub's text split (§3.7): 20 UTF-16 units per posted event, the cut moved back by one when it would fall
between a high and a low surrogate; erase is `erase` delete-backward down/up pairs first.

The permission watch (§3.7): the timer reads `AXIsProcessTrusted`; at false it disables the tap, invalidates its
port, removes its source and the timer, answers any wait as pass, queues `KeysLost` and clears "watching";
`desktop_watch` may build a new tap later. A timeout-disable seen by the stub enables the tap again only while
`AXIsProcessTrusted` is true. The abort fallback of §3.3 is not built: stage 0's second run showed removal avoids the
hang; the hand revoke of 14.4 checks it once more.

### 14.3 Steps

Each step ends with its own tests passing and one commit.

1. **Constant and intrinsics.** `desktop_native` in `lib/native.zt` and the lowerer (the `web_hosted` pattern, a
   `Lowerer.desktop_native` set from target and `--session` by the driver), the six other intrinsics declared,
   `lib/std/desktop.zt` real branches and the UTF-16 functions with std tests; `compiler/stdlib.zt` regenerated.
   E0305 still refuses macOS. Compiler test: a macOS lowering reaches the intrinsics, a session lowering does not.
2. **Flag, start and loop.** `Asm.desktop` set from the called intrinsics (`codegen.zt` beside `signals`),
   `asm.entitlements = ["com.apple.security.network.client"]` with it; `compiler/desktop.zt` (new): the two-thread
   start called from `rt_emit_start`, the loop routine, the request source and its perform stub, framework calls
   through `import_slot_from` with the six install names of §3.7 and an Objective-C send helper (the spike's `send`
   shape: arguments in callee-saved registers, selectors and classes looked up at start into bss). E0305 lifted for
   `macos-arm64` (the gate keeps every other target; the stage-1 text "not built for macOS yet" goes). Proof: a
   program that opens a shell and returns from `main` exits 0 from the second thread; `codesign -v` passes; bar 1.
3. **Queue, tap, verdict, press.** The ring, the tap stub with the 50 ms wait and the action list, `desktop_next`,
   `desktop_replace`, `desktop_press`, the own-post mark, the timeout re-enable rule, the priority rule.
4. **Permission path.** `desktop_watch`'s trust check and prompt, `desktop_who`, the 100 ms timer and the removal
   on loss, `KeysLost`.
5. **Sandbox.** `lib/runtime.zt`: `policy_start` uses `seatbelt_desktop_profile` when the policy grants `desktop`
   or `keys` and `desktop_native()` holds; capability cases updated (E0305 on macOS gone, the Linux and wasm cases
   stay).
6. **Real cases (macOS only, `verify.sh --mac`)**, `tests/desktop_real/run.sh` with three Zontan programs, every
   process started from the terminal (charged to it) and skipped with a message when `watch_keys` is `Err`:
   an *observer* started first (its tap ends up behind, since a new tap is inserted at the head) that swallows
   every key with `replace_key(shell, 0, "")` and prints what it saw, so nothing reaches the application in front;
   the *program under test*; a *typist* that posts keys with `press`. Cases: `loopback` (typed `a` comes out as the
   replacement, other keys unchanged, replacements are not seen by the program under test), `order` (G2: a `press`
   before the pending key's replacement reaches the observer first), `no_lock` (a program under test that never
   answers: every key reaches the observer within the verdict time plus 20 ms), `split` (a 46-unit replacement
   with a surrogate pair at unit 20 arrives whole). Tap order (head insert) is confirmed by the first run; if it
   is the other way, the observer is started last. Running them needs the user's yes once (they create real taps).
7. **Documents.** `lib/doc/std.desktop.md` (real builds on macOS, the permission text, the stage-3/4 stubs),
   [capabilities](../capabilities.md) and [sandbox](../sandbox.md) rows, this note's results.

#### 14.3.1 Decided while building step 3

- **The tap is built in step 3**, behind a plain `AXIsProcessTrusted` check (false returns 1). The prompt on the
  first call, the 100 ms timer, the removal on loss and `KeysLost` stay in step 4.
- **The action list is 8,192 bytes, not 4,096**: the longest replacement alone (header plus 2,040 units) needs 4,104.
  A press is appended only while the list end is at most 4,064, so 170 presses and the longest text always fit.
- **`desktop_press` returns `Int`**: 1 when the list has no room. `press` then aborts ("press: over 170 presses wait
  for one key; answer it with `replace_key` or `next_event` first"), a contract error like the 2,040-unit limit.
- **A lost answer still posts the presses**: when the stub stopped waiting before the answer, the presses queued for
  that key are posted directly at the session, after the key went through; the replacement text is dropped. The
  call order of G2 holds.
- **Pending covers down, up and modifier records**: each of them waits for a verdict; a click never does.
- **The verdict is one word**: the key's sequence shifted left by 2, bit 0 answered, bit 1 swallowed. The program
  answers and the stub gives up with a compare-and-swap on the same word, so exactly one of them wins.
- **Waits are cut into pieces of at most one second** and the remaining time is read from the counter once per
  piece, so a deadline passed between two reads never becomes an endless `__ulock_wait`.
- **`desktop_next` writes its `Str` argument**: codegen's `writes_buffer` and cse's `is_clobber` lists name it, like
  the other intrinsics that fill a buffer.

#### 14.3.2 Decided while building step 4

- **The last ring slot is kept for `KeysLost`**: the tap stub treats the ring as full at 15 records, the permission
  watch may use the 16th. One tap is lost at most once, so its `KeysLost` always fits unless the program left an
  earlier `KeysLost` unread across a new `watch_keys`; then the record is counted as dropped, like a click.
- **No verdict is answered at the loss**: the tap stub and the timer both run on the first thread's run loop, one at
  a time, and the stub never returns with its key unanswered (it answers or wins the give-up compare-and-swap), so
  when the timer runs there is no wait to release. A pending key on the program side is answered by the next
  `next_event` as today; its presses go out directly (the lost-answer path of 14.3.1).
- **The prompt is shown once per process**: a bss word records that `AXIsProcessTrustedWithOptions` ran with
  `kAXTrustedCheckOptionPrompt`; later untrusted calls only return 1. The options dictionary is built with
  `CFDictionaryCreate` and released after the call.
- **The timer is released with the tap**: at the loss the stub disables the tap, invalidates the port, removes the
  tap source from the common modes, invalidates the timer from inside its own callback (the run loop holds the timer
  while it fires) and releases source, port and timer; the port, source, timer and watching words go back to 0, so
  a later `desktop_watch` builds a fresh tap and timer. The first fire is 0.1 s after the tap is enabled.
- **Not run yet**: the prompt and the revoke path need a real tap; the first real run is step 6 or the hand revoke
  of 14.4, each with the user's yes. Built and checked: the keys program builds, `codesign -v` passes, the new
  imports (`AXIsProcessTrustedWithOptions`, `kAXTrustedCheckOptionPrompt`, `kCFBooleanTrue`, the dictionary callbacks,
  the timer and port calls) bind at load (an open-only program exits 0).

#### 14.3.3 Decided while building step 5

- **A runtime root of its own, not a branch in `policy_start`**: the runtime is lowered once for every program, so
  `desktop_native()` folds to false inside `lib/runtime.zt`. `desktop_policy_start`, at the end of the file, applies
  `seatbelt_desktop_profile` and repeats `policy_start`'s run warnings; `policy_start` keeps today's code. A first
  version split `policy_start` into a shared tail in place: every binary changed (924 of 1,485 identical), because
  abort sites carry `runtime.zt` line numbers and the lines below moved. The driver asks for the new root, and the
  start calls it, when the program reaches a `desktop_*` intrinsic, which only a macOS build without `--session`
  does.
- **The grant is not read again at run time**: a program that reaches a `desktop_*` intrinsic uses `desktop` or
  `keys`, and under a policy the gate (E0302) refuses the build unless that grant is given. So "reaches an
  intrinsic" equals "grants `desktop` or `keys` and `desktop_native()` holds".
- **The case `kernel_mac_desktop`** (macOS only): a shell opens under `--sandbox --allow-desktop --allow-run=cat`
  and `cat` of an ungranted file is refused, so the wider profile still denies by default. An open-only program
  also starts under today's profile (no window, no tap), so this case does not tell the two profiles apart; the
  tap under the profile is checked by the real cases of step 6.
- **Capability cases**: the E0305 cases for macOS went in step 2 (`desktop_macos_build` builds); the Linux, wasm,
  web and macOS test-build cases stay.
- **Checked**: 128 macOS golden jobs pass (every capability case but `kernel_linux_*`, the desktop cases, `std
  desktop`, `std sandbox`, `compiler desktop.zt`, `compiler desktop_gate.zt`, `embed`); a sandboxed open-only build
  carries the desktop profile, exits 0 and passes `codesign -v`. Bar 1: 1,458 of 1,485 identical; the rest are
  `desktop_keys` (by design, as steps 2-4), the new `kernel_mac_desktop` (no old file) and builds that fail on both
  sides.

#### 14.3.4 Found while running step 6

The real cases ran from VS Code with the user's yes (2026-12-07). Tap order is head insert as planned: the program
under test, started after the observer, sees each key first.

- **Posted keys had no text because of the thread.** `CGEventCreateKeyboardEvent` fills the event's Unicode string
  from the keyboard layout only on the main thread, or on any thread once the main thread has made one keyboard
  event. The first creation costs 33 ms on the main thread; on another thread it costs 23 ms, gives no text and
  does not warm the main thread (small C programs). The program thread is not the main thread, so `press` posted
  textless keys. Fix: `load_keyboard_layout` in `compiler/desktop.zt`: the first thread creates and releases one
  keyboard event after `setActivationPolicy:` and before the program thread starts (33 ms once per process,
  before `sandbox_init`). It also takes the same 33 ms off the first replacement the tap stub posts.
- **Applications do not need that text**: `[NSEvent eventWithCGEvent:]` derives `characters` from key code and
  flags whether the event carries text or not. Only another tap reads the text (an input method's `KeyEvent.text`).
  A key posted textless by a foreign program reaches `next_event` with empty text: accepted limit, written in
  [std.desktop](../../lib/doc/std.desktop.md); the stub derives nothing.
- **The first post of a process is slow and can be lost at exit**: the first `press` returns after 13-19 ms
  (later ones ~0.05 ms) and reaches taps ~14 ms after it returned (later ones ~1 ms). A process that exits right
  after its only post lost the key 3 of 4 times; staying 300 ms delivered it. The cause is inside the window
  server and not visible (perhaps the posting permission check; unproven). The typist presses Shift first (a
  flags-changed event the observer swallows) and waits one gap after its last key; `no_lock time` then passes
  (51.1-52.9 ms, bound 70). Written in std.desktop as a limit of `press`.
- **The ring record grew to 128 bytes, 20 units**: with 12 units a tap program read at most 12 of the 20 units one
  system key event carries, so `KeyEvent.text` was cut silently (`split` saw posts of 12, 12 and 7 units). The ring
  is now 16 x 128 = 2 KiB, units at 40 up to 20 (14.2).
- **One lost key in `split`, not reproduced**: in one full run before the record change, the split key reached
  neither tap (both outputs empty; exit statuses were not recorded, and a process the 30 s alarm kills loses its
  buffered output, so a loss and a hang look alike). Since then 14 full runs and one `split` alone passed every
  case. `run.sh` now records each process's exit status in the case directory, which the failure dump prints.
- **Wired into `verify.sh --mac`**: after the golden phase, with the stage2 compiler; a missing permission prints
  `SKIP`. The run takes about 20 s, during which typed keys are swallowed.

### 14.4 Bars, hand steps and verify

| # | Bar | How |
|---|---|---|
| 1 | Every existing binary byte-identical, all targets | `zt-byte-identity`, main 65051015 vs branch, golden included |
| 2 | The tap's own time p99 <= 100 µs, launch agent with `ProcessType` `Interactive` (the §6 form; reworded 2026-12-07 by the user, §14.6) | a counter read at the stub's entry and at its return, per key down, 2,000 keys; the program under test runs as a launch agent (`launchctl bootstrap`, the user's yes). The terminal-started number is reported beside it, and so is the added time end to end at the observer (the typist's post time against the observer's receipt time, with the program minus without it), which no tap meets |
| 3 | No wake-up while idle except the 100 ms permission watch; CPU for 10,000 keys <= 1.0x by instructions of `handoff.c` in `app` mode, the same two-thread design in C on `[NSApp run]` (base chosen 2026-12-07 by the user, §14.8; was `handoff` mode, §14.6, and before that 1.0x `keys.c` by time) | `bench/perf/desktop/run.sh <zontan> cpu-split` five times (`taskinfo` instructions per key; each run measures `handoff.c` `app`, `keys_zt` and `keys.c` among its rows, one after another, with `reads`, `handoff` and `spin`); `keys.c`, the tap that answers on its own thread, is reported beside it; idle wake-ups from `top -stats idlew`. The watch's 10 wake-ups a second are by design (§11.4); a notification-based watch is the follow-up if the user wants the bar strict |
| 5 | Self-build instructions <= 1.01x | `/usr/bin/time -l`, 5 interleaved runs, idle Mac |
| 7 | Binary size of a keys-only program | reported |

Hand steps, each only with the user's yes: the real cases of step 6 (the first run), bar 2 as a launch agent (done, 14.7), and
one revoke while the tap runs (the switch turned off while typing; expect `KeysLost`, no hang).

Verify: `zt-ubuntu-verify` first, Docker arm64 and `verify.sh --mac` in parallel with it, the x86-64 golden. Then
the report, and the merge only with the user's yes.

### 14.5 Results so far (2026-12-07, on 51787484)

- Bar 1 met: 1,458 of 1,485 identical; the rest are `desktop_keys` and `kernel_mac_desktop` on macOS (by design) and
  builds that fail on both sides.
- Bar 3, idle part: over 30 s after the start, `top -stats idlew` went 1 to 2 for the Zontan program
  (`bench/perf/desktop/keys.zt`) and 1 to 9 for the C reference (`keys.c`); context switches grow at the pace of the
  100 ms timer in both. CPU for 10,000 keys
  (`bench/perf/desktop/run.sh <zontan> cpu`, one run): 1.68 s against 1.26 s of the C reference, 1.33x by time
  against `keys_c`; the bar now reads against `handoff.c` by instructions (14.6).
  Likely cause, not measured: every key is handed to the program thread and back; the C tap answers on its own.
- Bar 5: self-build instructions 1.015x main (110.03 G to 111.72 G, median of 5 interleaved), over the 1.01x bar. On
  one source the new compiler costs 1.0012x the old one; the rest is its own source, 1.2% more lines.
  Accepted by the user 2026-12-07: the cost is the added code, not a slower compiler.
- Bar 7: the keys-only program is 174,825 bytes (the C reference 34,296).
- Bar 2, terminal-started (one run, 2,000 keys 10 ms apart): without the program p50 343 µs, p99 5,178 µs; with it
  p50 524 µs, p99 6,825 µs, so p50 +181 µs and p99 +1.6 ms. The baseline's own p99 is far over the 100 µs bar, so one
  run does not settle the p99. The launch-agent run and the hand revoke are not run.
- Verify: x86-64 Linux host (golden 760/0 native and `--no-opt`, 471/0 wasm, fuzz seeds 1 to 5; third-party check
  skipped, not a git checkout), Docker arm64 (1,058/0 both, 471/0 wasm, fuzz seeds 1 to 5), `--mac` (1,067/0,
  1,058/0 `--no-opt`, 471/0 wasm, the six real checks pass).

- Found by the launch-agent run: the permission `Err` under launchd named `this program ()`, since `arg_text(0)` is
  the first user argument. It is `arg_text(-1)`, `argv[0]`; checked by loading the agent again. All three verify runs
  were run again on ccc451b8, after this change, with the same counts, all green.
- Bar 2, launch agent (`ProcessType` `Interactive`, one run, 2,000 keys): without the program p50 303 µs, p99
  6,513 µs; with it p50 503 µs, p99 8,112 µs, so p50 +200 µs and p99 +1.6 ms. This is the end-to-end form,
  which no tap meets (14.6); the bar is now the tap's own time, met in 14.7.
- Hand revoke (`run.sh <zontan> revoke`, 2026-12-07): the Accessibility switch turned off while the tap ran;
  `KeysLost` arrived, the program exited 0 and the keyboard did not lock (the user at the keyboard).

### 14.6 Key bars profile (2026-12-07, on bef3b8dd)

Measured only: no compiler or runtime change. Tools in `bench/perf/desktop/`, driven by `run.sh`:

- `taskinfo.c`: one process's CPU (user, system, per thread), context switches, system calls, instructions and
  cycles with the P-core share (`proc_pidinfo`, `proc_pid_rusage`). `run.sh cpu` now prints its difference over
  the 10,000 keys instead of `ps` time.
- `handoff.c`: the stage 2b design written in C: the same tap and timer, the stub's field reads, one record handed to
  a second thread with `__ulock_wake`/`__ulock_wait`, the 50 ms verdict wait, user-interactive QoS on both threads
  and the latency-critical activity. Modes `reads` (field reads, answer inside the callback), `handoff`, `spin <µs>`
  (the tap spins on the verdict before it sleeps). On exit it prints the tap's own time per key down, split.
- `keys_stamp.zt`: `keys.zt` that records when the program has each key down.
- `run.sh` modes `cpu-split` and `latency-split` (the C variants, then `keys_zt` and `keys_stamp`), `sample`
  (`keys_zt` under `sample`, 20 s).

All runs from the VS Code terminal, 2026-12-07 16:04 to 16:23, no verify job on the Mac; log kept at
`~/.cache/zontan-native/keys-profile/all-2026-12-07.log`.

**CPU, 10,000 keys (20,000 events).** `keys_zt` and `keys_c` five times interleaved, the variants once:

| Program | CPU s, median (range) | Instructions per key | Switches per key | Calls per key, mach + unix | P-core cycles |
|---|---|---|---|---|---|
| `keys_c` | 1.241 (1.197 to 1.310) | 395k | 1.8 | 20.3 + 4.0 | 18 to 43% |
| `keys_zt` | 1.657 (1.614 to 1.703) | 481k | 5.4 | 18.4 + 12.0 | 19 to 35% |
| `handoff reads` | 1.127 | 398k | 1.9 | 20.3 + 4.0 | 32% |
| `handoff handoff` | 1.407 | 455k | 5.8 | 20.3 + 12.0 | 33% |
| `handoff spin 200` | 1.684 | 641k | 4.3 | 20.3 + 10.0 | 29% |

- The ratio is 1.22x by instructions and 1.34x by median time (1.23x to 1.38x per run). Time is the weaker meter:
  it follows the cores the scheduler picks (one binary ran 18% to 43% of its cycles on P cores), and `reads` took
  1.127 s, under the whole `keys_c` range, with the same instructions; instructions moved by 1.4% at most. The C
  variants also differ from `keys_c` in priority: `reads` and `handoff` set user-interactive QoS, `handoff` begins
  the latency-critical activity, as the runtime does; `keys_c` does neither.
- The 86k extra instructions per key: field reads 3k (`reads` against `keys_c`); the hand-off 57k (`handoff`
  against `reads`: per event two more context switches and four more system calls, a wake and a wait on each
  side); the rest 26k (`keys_zt` against `handoff`, 1.06x by instructions, 1.18x by time: decoding the record into
  a `KeyEvent`, the stub's own steps, `[NSApp run]` instead of `CFRunLoopRun`; not split).
- Per thread: the first thread (tap) 1.45 to 1.53 s against 1.20 to 1.31 s for the C tap, the program thread 0.16
  to 0.17 s. In 20 s of `sample`, Zontan routines are rare (`rt.desktop_tap` about 97 samples with its callees,
  `rt.desktop_answer` 10, against about 17,000 on the main thread, most of them blocked in `mach_msg` or
  `__ulock_wait`); `keys_c` was not sampled.
- Spinning is no fix: 200 µs before the sleep cost 41% more instructions and 20% more time than the plain hand-off,
  and did not shorten the key's way (table below).

**Latency, 2,000 keys 10 ms apart, two passes.** Each pass runs the rows one after another; the last column is the
tap's own time inside `handoff.c` (callback entry to return), pass 1 then pass 2:

| Program under test | Pass 1 p50 / p99 µs | Pass 2 p50 / p99 µs | Tap's own time p50 / p90 / p99 µs |
|---|---|---|---|
| none | 205 / 5,492 | 126 / 4,737 | |
| `keys_c` | 319 / 8,125 | 295 / 6,606 | |
| `handoff reads` | 305 / 8,268 | 297 / 6,822 | |
| `handoff handoff` | 343 / 7,035 | 286 / 6,319 | 16 / 23 / 87; 5 / 9 / 19 |
| `handoff spin 200` | 373 / 8,780 | 285 / 6,438 | 12 / 30 / 228; 7 / 8 / 24 |
| `keys_zt` | 431 / 6,913 | 283 / 6,499 | not measured |
| `keys_stamp` | no data | 384 / 8,190 (1,999 keys) | |

- Any active tap adds time: the C tap that only returns its event adds 114 and 169 µs at p50 and 1.9 to 2.6 ms at
  p99. The cause is not measured; it is not the hand-off, since that tap's callback is shorter than the hand-off
  below. It is consistent with a per-tap cost in the system (the event goes to the tap process and back before the
  next tap gets it); a listen-only tap or a sample of WindowServer would test that.
- Zontan against C is not settled by these runs: `keys_zt` is 112 µs over `keys_c` in pass 1 and 12 µs under it in
  pass 2, and `keys_stamp`, a Zontan program doing the same work plus a list append, is 101 µs over `keys_zt` in
  pass 2, unexplained. The baseline itself moved from 205 to 126 µs between passes. An interleaved repeat is needed
  before any program-to-program gap under about 100 µs is read from this method.
- The hand-off itself, entry to return in `handoff.c`: p50 5 to 16 µs, p99 19 to 87 µs; the program thread's wake
  is 3 to 10 µs p50 of it. The model's program answers at once and decodes nothing, and the time from the system's
  wake to the callback is outside it.
- `keys_stamp`, pass 2: the program has the key down 213 µs p50 after the post, the observer 152 µs p50 after that.
  In pass 1 its output was lost: it was killed before its buffered lines were written. It now returns from `main`
  after one more event, so its last key is answered; not run again.
- At p99 the programs cannot be told apart: every tap row is 1.4 to 3.5 ms over the baseline of its pass, with the
  C rows in the same range as the Zontan ones.

**Bar 2 is measured two ways.** §6 defines it as the time the tap adds itself, as stage 0 measured it (p99 11.2 µs
from VS Code, 39 to 41 µs as a launch agent), and §3.9 holds the stack switch until that bar is missed. 14.4 measures
it end to end at the observer, with against without the program; 14.5's "missed" comes from that method. No tap
meets the 14.4 form, the C tap that returns its event included (+114 to +169 µs p50). Which form counts is the
user's decision: reword 14.4 to the tap's own time (then 14.5's "missed" is replaced by the probe of option 1), or
keep the end-to-end form and accept that no tap meets it. The trigger of §3.9 is not shown either way.

**Fix options.**

1. Bar 2, no code change: measure the tap's own time on the runtime, a counter read at the stub's entry and at its
   return, kept in bss and printed at exit, in a throwaway build, from the terminal and as a launch agent. Expected
   near the bar, not safely under it: the model's p99 was 19 and 87 µs in two terminal passes, it was not run as a
   launch agent (stage 0's agent p99 was about 4x its terminal p99), and the runtime's answer path adds the decode.
   The launch-agent run decides.
2. Bar 3, small: an up follows its down. The stub passes a key up without waiting when the program passed that
   key's down, and swallows it when the down was swallowed or replaced; the up record is still queued, not
   pending. The program is still woken for each up; only the tap's wait and the program's reply wake go. Saving
   about 14k to 28k instructions per key, so 1.15x to 1.18x `keys_c` by instructions. Costs: per-key-code state in
   the stub (rollover, autorepeat, a down whose verdict timed out); modifier events not covered; §3.3 documents
   swallowing an up, so the change of behaviour must fail loudly (SPEC change policy), not make `replace_key`
   return `false` quietly. Touches the tap stub, std.desktop's page and the real cases.
3. Bar 3, large: the program's key handling runs on the tap thread (the stack switch of §3.9). Removes the 57k
   hand-off: expected about 1.07x `keys_c` by instructions; the 26k rest stays. The cost: while the program runs
   inside the callback the 50 ms verdict cannot be enforced, so the bound becomes the system's 1.0 to 1.25 s and
   "the keyboard cannot lock" of §3.3 weakens; a large runtime change.

No option reaches 1.0x of a C tap that does no work: a program that decides keys on another thread pays the
hand-off (`handoff.c` is 1.15x `keys_c` by instructions).

Recommendation: option 1 for bar 2, with the user's choice of form above. For bar 3 the user decides between
rewording the bar to `handoff.c`, the same design in C, by instructions (`keys_zt` is 1.06x, missed by the 26k
rest, which is the next measurement: `[NSApp run]` against the std.desktop decode, probably measurable without real
keys, not tried) and accepting the miss against `keys_c`. Option 2 only if the number against `keys_c` must come
down; not option 3.

**Decided by the user, 2026-12-07.** Bar 2 is the tap's own time (the §6 form); 14.4 is reworded, the end-to-end
added time is reported beside it, and 14.5's "missed" waits for the option 1 probe. Bar 3 is against `handoff.c` in
`handoff` mode by instructions; 14.4 is reworded, and today's 1.06x is missed by the 26k rest, the next measurement.
Options 2 and 3 are not taken.

### 14.7 Bar 2 probe (2026-12-07, on 2efc6628)

A throwaway build, never committed: `emit_tap` reads the counter again at its common return and writes the event
type and the difference from the entry read, 16 bytes, to standard output with `write`. The write comes after the
second read, so it is outside the number; the routine's prologue and epilogue and the system's time before the
callback are outside it too. `keys.zt` built with it, run by `run.sh`'s `latency` and `agent` modes (stdout to a
file; the agent's plist gained `StandardOutPath`), 2,000 keys 10 ms apart. The new binary had to be granted
Accessibility by hand before the agent run (an ad hoc rebuild loses the grant, §11 row 3).

| Run | Key down p50 / p90 / p99 / max µs | Key up p50 / p90 / p99 / max µs |
|---|---|---|
| Terminal, pass 1 | 11.4 / 14.4 / 20.9 / 70.9 | 7.7 / 14.2 / 21.5 / 67.5 |
| Launch agent, pass 1 | 23.8 / 33.0 / 72.7 / 377.7 | 21.0 / 25.5 / 60.0 / 295.8 |
| Terminal, pass 2 | 13.6 / 24.5 / 42.4 / 497.4 | 10.0 / 16.8 / 43.6 / 294.8 |
| Launch agent, pass 2 | 29.9 / 38.8 / 66.8 / 361.5 | 24.4 / 35.2 / 174.4 / 1,091.1 |

- Bar 2 met: key down p99 72.7 and 66.8 µs as a launch agent, under 100 µs; 9 and 8 of 2,000 downs were over
  100 µs (max 378 µs). This differs from stage 0's 39 to 41 µs by 25 to 34 µs at p99 (another build, other runs,
  fewer keys then; not separated). p99 here is the 1,981st of 2,000 sorted values.
- Key up crossed 100 µs at p99 once (174.4 µs, agent pass 2). The bar names key downs, as stage 0 measured them;
  ups are reported, not barred. The cause of that run's tail is not determined (its up p50, 24.4 µs, is under the down p50, 29.9 µs; only the tail is long).
- End to end at the observer (reported, not the bar; the probe build's `write` of a few µs per event runs inside
  the callback, so it is in these figures): terminal pass 2 p50 +262 µs, agent pass 1 p50 +192 µs and
  agent pass 2 +182 µs over the run without the program; the pass 1 terminal baseline saw 15 keys more than were
  posted (someone typed), so it is not used. Of these three p50 figures only agent pass 2's observer files were
  kept; the other two are console output. The tap also saw a few mouse downs (13, 7 and 4 in agent pass 1, agent
  pass 2 and terminal pass 2) and two flags changes per run; they are not in the key percentiles.
- The §3.9 trigger (bar 2 missed) is not reached: the stack switch stays out.

### 14.8 The rest of bar 3 (2026-12-07, on 2efc6628)

`handoff.c` gained the mode `app`: the `handoff` design with `[NSApp run]` (accessory policy) in place of
`CFRunLoopRun`, as the runtime runs. `handoff`, `app` and `keys_zt` (built by main bef3b8dd's compiler, cached), two
interleaved passes (not the five runs of §14.4) of 10,000 keys from the VS Code terminal, `taskinfo` instructions per key:

| Program | Pass 1 | Pass 2 |
|---|---|---|
| `handoff handoff` | 455.3k | 458.1k |
| `handoff app` | 465.4k | 464.7k |
| `keys_zt` | 480.2k | 483.5k |

- The rest, 25k per key in these passes (26k in §14.6), splits into the run loop, 7k to 10k (`[NSApp run]`
  against `CFRunLoopRun`, the same in C), and the Zontan side, 15k to 19k (`keys_zt` against `app`: it includes the stub's steps and the std.desktop decode into
  a `KeyEvent`, and the runtime's setup that `app` lacks, such as the request source on the main run loop). Against `handoff` this is 1.055x by instructions; against `app`, the bar's base, 1.03x to 1.04x.
- The run loop is the system's: stage 3 is expected to need `[NSApp run]` for the menu bar item and its window;
  no other AppKit loop was tried. The user chose `app` as bar 3's base (2026-12-07); the bar stays missed by the
  Zontan side.
- Time is not read: the P-core share went from 71% to 100% between runs of one binary, and `keys_zt` took 0.805 s
  in pass 2, under both C rows of pass 1.
- The Zontan side is not split further here; a `sample` of `keys_zt` (14.6) shows Zontan routines rare against the system
  frames, so the next step would be a count per routine, not a profile by time.

### 14.9 Bar 3 counted per routine (2026-12-07, on 937442af)

Both programs read `thread_selfcounts(1)` (the calling thread's instructions, kernel included, unprivileged; one
read costs about 1.5k instructions, measured in a separate process) at the same five points: tap entry and tap
return on the tap thread; on the program thread, before the answer, after the answer, and once a new record is
seen. A segment is the sum of the differences between consecutive marks of one thread, so a thread's segments
cover all of its instructions, and each segment carries one read per event on both sides. The Zontan points were in
`rt.desktop_tap` and `rt.desktop_next` of a throwaway compiler build (never merged), the C points in a copy of
`handoff.c` mode `app`. One plain pass (`app`, `keys_zt`), then five interleaved passes of the probed pair, 10,000
keys each (one unit of text per key), from the VS Code session. The probe block covers the first 16,384 program
events (8,192 keys). Pass 1's C block was lost (the decoder read the latency lines `handoff.c` prints at exit;
fixed from pass 2); its `taskinfo` line is valid.

Instructions per key, passes 2 to 5 (side medians, then the median of the per-pass differences):

| Segment | `app` probed | `keys_zt` probed | Zontan - C, paired median | Zontan - C per pass |
|---|---|---|---|---|
| Tap callback (entry to return, verdict wait included) | 34,139 | 33,630 | -537 | -517, -580, -280, -557 |
| Tap thread outside the callback | 416,270 | 421,233 | +3,681 | +2,661, +13,511, +3,555, +3,807 |
| Program: from `desktop_next` return to its next entry | 3,312 | 5,357 | +2,046 | +2,058, +2,045, +2,039, +2,046 |
| Program: answer | 11,692 | 11,994 | +295 | +442, +281, +301, +289 |
| Program: wait and take | 24,433 | 24,556 | +85 | -169, +79, +226, +90 |
| Sum of segments | 490,046 | 496,731 | +5,758 | +4,475, +15,335, +5,841, +5,675 |
| `taskinfo`, whole task | 489,957 | 496,413 | +9,473 | +5,701, +14,773, +13,244, +1,989 |

Pass 1's `taskinfo` pair is -301 (Zontan under C); over all five passes the paired median is +5,701. The plain
pass: `app` 468,809, `keys_zt` 486,473, +17,664 (1.038x), in line with 14.8 (+14.8k, +18.8k).

- The probes cover the task: the sum of segments is within 1.5k of `taskinfo` in seven of the nine probed runs,
  3.3k and 5.9k off in the other two (`taskinfo` also counts the last 1,808 keys, which the block leaves out). No
  third thread carries the probed gap.
- One segment is steady: from `desktop_next`'s return to its next entry, Zontan minus C is 2,039 to 2,058 per key
  in every pass. It holds the `std.desktop` decode into a `KeyEvent`, the program's loop and the routine's register
  saves, which the probes do not separate: about 1.1k per event against about 0.1k in C once the read is taken
  out. The answer (+0.3k) and wait and take (+0.1k) move by a few hundred per pass. The Zontan tap callback is
  0.5k per key cheaper than C's (C reads `clock_gettime_nsec_np` at entry, in the verdict wait and at return,
  and keeps latency samples; Zontan reads the counter register).
- The probes change the gap. Both sides add ten reads per key (about 15.4k), yet `taskinfo` rose by 23.3k for C
  (468.8k to 492.1k, median of five) and by 9.8k for Zontan (486.5k to 496.3k). Under the probes the gap is
  -0.3k to +14.8k by pass, and +3.7k (paired median) of it lies on the tap thread outside the callback, in
  system code: `[NSApp run]`, the tap's Mach message path, timers and the kernel; C alone spans 407.7k to
  420.4k there over four passes.
- Which thread holds the plain pass's 15k is not measured. The plain pair's thread times do not point at the tap
  thread (tap thread 0.721 s Zontan against 0.733 s C, program thread 0.071 s against 0.058 s), but time is not
  reliable here (14.8).
- The permission timer is not part of the gap: both programs call `AXIsProcessTrusted` every 100 ms (`watch` in
  `handoff.c`). The runtime's request source adds no wake-ups per key: 18.67 Mach calls per key against 18.53,
  12.05 Unix calls against 12.02.
- So about 1.9k per key is in Zontan routines, mostly the decode segment. The rest moves with timing, and the
  probes, which slow both program threads, shrink it. That fits a hand-off timing cause (the Zontan program
  answers about 1k instructions later per event, which changes when the threads block and wake), but does not
  prove it.

Next steps, none built or run (the user decides):

1. `std.desktop` decode. Per event the path allocates and zeroes a 128-byte record (`zeroed_str`), reads each
   record word with eight byte reads, builds the units as a `List` through a closure, concatenates the text from
   `from_code_point(...).unwrap_or`, and allocates `Some(Key(KeyEvent { ... }))`. Reading words with `le64` and
   units with `le16`, decoding UTF-16 straight from the record and keeping one record per shell would cut it. The
   saving is not estimated: a count of the disassembled path, or a test without real keys, would size it first.
2. Find the thread of the plain gap without probes on the hot path: per-thread instruction counts of an unchanged
   binary (`proc_pidinfo` with `PROC_PIDTHREADCOUNTS`, read by `taskinfo` before and after), over five interleaved
   plain passes.
3. Test the hand-off timing cause: `handoff.c` mode `app` with a delay of about 1k instructions before the answer.
   If C then shows most of the gap, step 1 also shrinks the remainder.

### 14.10 Decode fix and a late answer in C (2026-12-07, on 0953c96e)

The user chose 14.9 step 1 (decode) and one tap batch that also runs step 3 (a late answer in C).

The decode change in `lib/std/desktop.zt`: a record word is `str_word` (big-endian, one load) byte-swapped in three
mask-and-shift steps instead of eight byte reads; a key record with no units returns `""` at once, one unit below
0x80 becomes its text with `ascii_char` (an inline string, no allocation), other texts keep the `List` and
`utf16_text` path. Tests decode words written by `word_bytes`, negative ones too, and one-unit records of "a", "ấ",
a lone surrogate, NUL and U+0080.

Sized without real keys first (a scratch copy of `lib/std` through `ZONTAN_STD_DIR`, a loop of `zeroed_str(128)` and
`record_event` on a prefilled one-unit key-down record, `/usr/bin/time -l` instructions at 0 and 10^6 rounds): 885
instructions per event before, 431 after. Rough parts of the 885 (rounded and overlapping, so they sum past it):
loop, `Some` and match about 158, `zeroed_str` allocation and free about 103, `KeyEvent` and `Key` about 160, three
byte-loop word reads about 210, text through the `List`, the closure and `from_code_point` about 300. These sizing
figures are console output; the scratch std copy and the loop were not kept.

Two cuts were sized and not taken:

- Returning the event without `Some` on the `next_event` path (a tail-recursive inner function) measured 525 per
  event, worse than 431.
- One record per shell instead of one per call saves about 100 per event, but the record would be a public field
  of `Shell` (there are no private fields yet), a buffer that `desktop_next` writes in place under the program's
  eyes; a task slot instead needs `compiler/slots.zt` and the 96-byte slot reservation. Not worth it for 0.1k.

`handoff.c` mode `app` takes an optional number of answer delay rounds: an empty `volatile` loop on the program
thread before the verdict is published, on every event. clang -O2 arm64 compiles a round to 7 instructions, so
146 rounds is about 1,022 instructions per event, the extra per event of 14.9's program segment (decode, loop and
register saves).

The batch: four binaries in five interleaved passes, order rotated per pass, 10,000 keys each from the VS Code
session, every run saw 10,000 keys. `app` and `app_delay` are `handoff app` and `handoff app 146`; `keys_old` is
`keys_zt` built by 937442af, `keys_new` by this branch (byte-identical to the build before the review's test edits).
Instructions per key from `taskinfo` (side medians, then the median of the per-pass differences):

| Pass | `app` | `app_delay` | `keys_old` | `keys_new` | delay - app | old - app | new - app | new - old |
|---|---|---|---|---|---|---|---|---|
| 1 | 465,113 | 467,465 | 477,749 | 476,548 | +2,352 | +12,636 | +11,435 | -1,201 |
| 2 | 463,395 | 466,113 | 478,023 | 477,732 | +2,718 | +14,628 | +14,337 | -291 |
| 3 | 463,909 | 466,105 | 476,732 | 476,851 | +2,196 | +12,823 | +12,942 | +119 |
| 4 | 463,988 | 466,009 | 478,276 | 477,232 | +2,021 | +14,288 | +13,244 | -1,044 |
| 5 | 463,891 | 466,150 | 478,194 | 480,797 | +2,259 | +14,303 | +16,906 | +2,603 |
| Median | 463,909 | 466,113 | 478,023 | 477,232 | +2,259 | +14,288 | +13,244 | -291 |

- A late answer of about 1k instructions per event costs C only the loop: +2.26k per key (2.02k to 2.72k by pass)
  against the 2.04k it executes (two events per key: key down and key up both carry the text). An answer that
  much later does not by itself produce the gap in C. The hand-off timing cause of 14.9 is not ruled out: by
  thread time the delay slowed C's program thread by 0.7 to 1.4 us per key, while `keys_old`'s program thread is
  2.8 to 3.6 us per key slower than `app`'s in every pass (time not reliable, 14.8); a delay matched in time was
  not run.
- Bar 3 stays missed: `keys_new` 1.029x `app` (477,232 / 463,909), `keys_old` 1.030x (478,023 / 463,909).
- The tap batch cannot resolve the decode saving: the expected -0.9k per key (two events at -454) lies inside a
  paired spread of -1.2k to +2.6k; four passes of five are at or below +0.1k, and pass 5's +2.6k is the run with
  the most Mach calls of the batch (18.52 per key against 18.36 to 18.43 in the other nineteen). `keys_new`'s
  program thread is below `keys_old`'s in all five passes, by 0.4 to 1.0 us per key (same time caveat). The
  sizing bench is the evidence for the saving; the batch shows no rise beyond the noise.
- What is left, 13.2k per key (11.4k to 16.9k by pass), lies mostly outside the Zontan routines (about 1k per key
  remains there by 14.9 and the sizing), and a 1k-instruction late answer does not explain it. 14.9 step 2
  (per-thread instruction counts of unchanged binaries, `PROC_PIDTHREADCOUNTS` read by `taskinfo` before and
  after, five interleaved plain passes) is the next measure; it needs a tap batch and the user's yes.

### 14.11 Bar 3 counted per thread (2026-12-07, on f3ce893e)

14.9 step 2. `taskinfo` now lists threads by id (`PROC_PIDLISTTHREADIDS`, 28) and reads each thread's instructions
(`PROC_PIDTHREADCOUNTS`, 34, summed over core levels): both flavors are private in xnu (`proc_info_private.h`),
answered for a process of the same user without privileges, and their layout was checked on a two-thread test
process, where the threads' sum came within 0.05% of the task's `ri_instructions`. The binaries are unchanged and
byte-identical to 14.10's `app` and `keys_new`: `handoff app` and `keys_zt` of this branch, five interleaved passes, 10,000 keys each from the VS Code session.
`app` of pass 1 saw 10,004 keys (four keys not from the typist); every other run saw 10,000.

Instructions per key (side medians of passes 1 to 5, then the median of the per-pass differences):

| Thread | `app` | `keys_zt` | Zontan - C, paired median | Zontan - C per pass |
|---|---|---|---|---|
| Tap thread (first thread: `[NSApp run]`, the tap callback) | 432,113 | 443,250 | +11,370 | +4,069, +11,411, +11,370, +6,778, +11,640 |
| Program thread | 29,836 | 31,248 | +1,493 | +1,480, +1,563, +1,545, +1,403, +1,493 |
| Whole task | 462,004 | 474,543 | +12,929 | +5,547, +12,989, +12,929, +8,197, +13,162 |

- The two threads hold the task: whole task minus the two threads differs by -2 to +29 per key between the sides.
- The program thread's extra is steady at 1.4k to 1.6k per key: 14.9's program segments (+2.4k, mostly the
  decode, the loop and the register saves), less 14.10's decode fix.
- The rest of the gap, +11.4k per key, is on the tap thread. Where both sides made the same Mach calls (passes 2,
  3, 5: 18.24-18.29 per key) it is 11.4k to 11.6k; passes 1 and 4 are lower because C made more Mach calls there
  (18.85, 18.40), and on both sides the tap thread costs about 30k instructions per extra call per key. By 14.9's
  probed split (callback -0.5k under probes) most of it is likely outside the callback, in `[NSApp run]`, the run
  loop and its sources, the tap's Mach message path and the kernel; this batch does not separate the two, and
  both callbacks block in `__ulock_wait`, whose kernel instructions count. At equal call counts the Zontan tap
  thread spends more instructions per call; whether that is code or the hand-off timing of 14.9 (a delay matched
  in time was not run, 14.10) is open.
- Bar 3 stays missed: 474,543 / 462,004 = 1.027x by side medians.

Next steps, none run (the user decides): (1) the delay matched in time of 14.10, to settle the timing cause;
(2) find which code on the tap thread outside the callback costs more, by
instructions per symbol on that thread (Instruments CPU Counters sampling on retired instructions, or `kperf`
through `xctrace`) for one plain run of each side; candidates to compare first are the run loop sources and
timers each program adds to the main run loop, and the objc message path from the Zontan binary's own import
stubs.

### 14.12 Delay matched in time (2026-12-07, on 61c8f44e)

14.11 step 1: the late answer of 14.10 again, now long enough that C answers about as late as `keys_zt`.

Choosing the rounds: a scratch C program at user-interactive QoS ran one round of `handoff.c`'s delay loop in 0.25
to 0.28 ns in warm, back-to-back short bursts (console output, not kept; the figure depends on the loop's length,
and the review's rerun gave 1.0 ns per round in one run of 10^9 rounds). In 14.10, 146 rounds had cost 0.7 to 1.4
us per key of program thread time, far more. So the rounds were sized from the program thread times of 14.10 and
14.11: 300 (meant to match `keys_zt`) and 1,200 (about four times that).

The batch: `handoff app`, `handoff app 300`, `handoff app 1200` and `keys_zt` (named `app`, `app_matched`,
`app_far` and `keys` in the log), in five interleaved passes with the order rotated per pass, 10,000 keys each from
the VS Code session. The binaries are byte-identical to 14.11's (`compiler/` and `lib/` are unchanged from f3ce893e
to 61c8f44e). Every run saw 10,000 keys; Mach calls per key were 18.17 to 18.95. `taskinfo` reads the task and
each thread as in 14.11. The batch script, the log and the script that reads it are in
`~/.cache/zontan-native/bar3-timing` (outside the repository); the batch script takes `run.sh`'s functions from the
main worktree, so a rerun needs main's `run.sh` unchanged.

Timing is judged by the program thread's user time (thread time less system time): the C delay is user-mode work on
that thread before the answer, and the system time around both programs' waits is not part of the answer's delay.
Total thread time (14.10's measure) is given beside it.

Per key, side medians of the five passes (instructions, then the program thread's user time):

| Run | Whole task | Tap thread | Program thread | Program user, us |
|---|---|---|---|---|
| `app` | 466,222 | 436,520 | 29,583 | 0.9 |
| `app 300` | 469,274 | 435,511 | 33,405 | 1.2 |
| `app 1200` | 482,014 | 435,759 | 46,207 | 2.2 |
| `keys_zt` | 478,883 | 448,288 | 30,938 | 2.2 |

Against `app`: instructions per key and program user time, each as the paired median, then the differences of
passes 1 to 5:

| Run - `app` | Tap thread | Tap thread per pass | Program thread | Program user, us: median; per pass |
|---|---|---|---|---|
| `app 300` | -481 | -2,482, -2,381, -481, -310, +155 | +4,374 | +0.4; +0.4, +0.4, +0.2, +1.9, +0.4 |
| `app 1200` | -761 | -4,851, -1,621, -761, +916, +1,243 | +16,743 | +1.5; +4.4, +1.4, +1.3, +5.3, +1.5 |
| `keys_zt` | +11,420 | +8,936, +23,473, +8,071, +11,420, +12,932 | +1,406 | +1.3; +0.4, +1.5, +1.3, +1.5, +1.2 |

- The delay costs C its loop and nothing more: the program thread gains +4,374 at 300 rounds and +16,743 at
  1,200, against 4.2k and 16.8k executed (7 instructions a round, two events per key). C's tap thread moves by
  -481 and -761 (paired medians); its per-pass values, -4,851 to +1,243, follow the runs' Mach call differences
  (pass 1: `app 1200` 18.38 calls per key against `app`'s 18.57, -0.19 x about 26k = -4.9k; the `app` runs alone go
  from 18.22 to 18.57 calls and from 431,367 to 440,408 instructions, about 26k per call).
- The cores changed from 14.10 and 14.11: their runs had 11 to 19% of cycles on P-cores, this batch has 100% in 13
  of 20 runs (every run of passes 2, 3 and 5; passes 1 and 4 have 20 to 100%). On P-cores the delay loop ran about
  0.6 ns per round, against about 3 ns in 14.10 (and 3.0 to 3.7 ns at background QoS in the review's scratch rerun):
  most of 14.10's "far more" was E-core placement, not the tap. The loop sped up 4 to 5 times, `keys_zt`'s extra
  program user time only about 1.5 times (+2.0 us per key in 14.10, +1.3 here), which is why 300 rounds fell short
  (+0.4 us against +1.3).
- 1,200 rounds made C's answer about as late as `keys_zt`'s, not later: +1.5 us per key of program user time
  against +1.3, and the side medians are equal (2.2 and 2.2). Thread times are printed in whole milliseconds, 0.1 us
  per key, and user time and the pairing each subtract two of them, so the two are a tie. Per pass, `app 1200` less
  `keys_zt` is -0.1, 0.0 and +0.3 us in the all-P-core passes 2, 3 and 5, and +4.0 and +3.8 us in passes 1 and 4,
  where C's runs had fewer P-core cycles and E-core time stretched the delay. By total thread time C is ahead
  (+2.2 us against +0.6). The whole C delay runs before the verdict is published (`handoff.c`), so C's answer is
  at least as late as the same extra program time could make `keys_zt`'s.
- C's own hand-off probe is consistent with a later answer and cannot confirm it. `app 1200` less `app`, p50 per
  pass: tap entry to program awake -2, 0, -1, -1, +2 us; program awake to tap return 0, +1, +1, +2, +1 us (3 to 7
  us against 2 to 5); tap entry to tap return -2, +1, 0, 0, +2 us. The expected shift, about 0.75 us per event,
  is below the probe's 1 us resolution, and `keys_zt` prints no such probe.
- The two hand-offs wait the same way, so C's result carries over to the Zontan tap thread: both callbacks load the
  verdict word and loop on `__ulock_wait` until it is set (`handoff.c` `tap`, `compiler/desktop.zt`'s tap routine),
  both program threads wake the tap with `__ulock_wake`, and both program threads run at user-interactive QoS.
- `keys_zt`'s tap thread is +11.4k per key again (14.11: +11.37k), in both core regimes, although `keys_zt`'s
  program time differs between them. At equal call counts it stays: pass 3 +8.1k (Mach calls 18.41 and 18.43 per
  key, Unix calls 11.99 and 12.00), pass 4 +11.4k (18.23 and 18.22; 11.95 and 11.95). Pass 2's +23.5k comes with
  the batch's most Mach calls (18.95 per key against 18.17 to 18.62 in the other nineteen runs; 0.54 calls more
  than `app` predict about 14k to 16k of it).
- A C answer about as late as `keys_zt`'s leaves C's tap thread unchanged; with the same wait code on both sides,
  the late answer of 14.9 and 14.10 does not explain the gap. The extra is code or state on `keys_zt`'s tap thread
  itself; by 14.9 most of it is likely outside the callback (`[NSApp run]`, the run loop and its sources, the tap's
  Mach message path, the kernel).
- Every run, C and Zontan, lists 2 to 4 threads that exited during the run (present at `taskinfo`'s first read,
  gone at the second). `run.sh` gained that line with 14.11's commit, after its batch ran, so this batch is the
  first to print it. The whole task minus the two listed threads (`run.sh` lists threads above 10 ms) is 25 to 95
  instructions per key, so the per-thread counts hold.
- No bar 3 batch from 14.10 on ran under Seatbelt: a plain `zontan build` (no `--sandbox`, no `--allow-*`) leaves
  the run policy off, so the start calls get no `desktop_policy_start` (14.3.3), by `compiler/zontan.zt`
  (`no_policy`, `policy_flag`) and `compiler/codegen.zt`. Both `keys_zt` builds of 14.10 to 14.12 (937442af's and
  f3ce893e's) carry no profile text and no `sandbox_init`, and their only entitlement is
  `com.apple.security.network.client`.
- Bar 3 stays missed: `keys_zt` 1.027x `app` (478,883 / 466,222).

Next step, not run (the user decides): 14.11 step 2, instructions per symbol on the tap thread for one plain run of
each side. Checked without a tap, on a plain C loop: `xctrace record --template 'CPU Counters'` with a recording
options file (`--recording-options`, manual mode, `pmiEventAliasOrMnemonic` `FIXED_INSTRUCTIONS`, `sampleByTime`
false) records unprivileged and needs no template made in the GUI, but its `counters-profile` samples carry no
backtrace and cover only about 58M of about 1.7G instructions (578 samples at a 100k threshold); the `Processor
Trace` template refuses until Processor Trace is enabled in System Settings. Candidates to compare first: the run
loop sources and timers on the main run loop (both sides add the tap source and a 100 ms permission timer; Zontan
adds a request `CFRunLoopSource`), the objc message path through the Zontan binary's own import stubs, and what
comes with each Mach call on the tap thread (about 26k to 30k instructions per extra call per key on both sides,
user code included, likely a whole run loop pass).

### 14.13 The cause: the SDK version the binary declares (2026-12-07, on 25a74bd6)

The Mach-O writer declared `LC_BUILD_VERSION` with `minos 11.0` and `sdk 11.0` (`compiler/macho.zt`). clang's
`handoff` declares `minos 26.0`, `sdk 27.2`. The system libraries read the `sdk` field of the main executable and
take other paths for an old one; on this machine (macOS 26.7.3) the paths behind an event tap cost more below
13.0. That field, not Zontan code, is most of the tap-thread gap of 14.11 and 14.12 (a real build still leaves
+1.4k per key there, below).

**Probes without a tap.** Two C programs (`evsplit.c`, `msplit.c`, in `~/.cache/zontan-native/bar3-sdk/probes`,
outside the repository), each built once per declared version with `-mmacosx-version-min=11.0
-Wl,-platform_version,macos,11.0,<sdk>` and run for 100,000 rounds; instructions per call from
`proc_pid_rusage`:

| Call | sdk 11.0 | sdk 12.0 | sdk 13.0 | sdk 15.0 | sdk 26.0 | clang default (sdk 27.2) |
|---|---|---|---|---|---|---|
| `CGEventCreateFromData` + release | 47,299 | 47,306 | 45,808 | 45,809 | 45,736 | 45,811 |
| `CGEventCreateData` + release | 23,863 | 23,962 | 22,771 | 22,766 | 22,767 | 22,767 |
| `CGEventCreate` + release | 2,451 | 2,451 | 2,121 | 2,049 | 1,977 | 2,049 |
| `CGEventCreateCopy` + release | 2,502 | 2,524 | 2,199 | 2,127 | 2,055 | 2,127 |
| `CFDataCreate` of 200 bytes + release | 1,981 | | 1,533 | | 1,534 | |
| `malloc(64)` + `free` | 363 | | 417 | | 489 | |
| `malloc(600)` + `free` | 780 | | 526 | | 526 | |
| `malloc(5000)` + `free` | 308 | | 591 | | 591 | |

- The step is between 12.0 and 13.0: one event decoded and encoded again costs about 2.6k instructions more below
  it (1.5k and 1.1k), 5.2k for the down and the up of a key. The readers (`CGEventGetIntegerValueField` 50,
  `CGEventGetFlags` 17, `CGEventKeyboardGetUnicodeString` 33) do not move.
- libSystem's `malloc` changes with the field too, in both directions by size. The mechanism was not
  identified; no documentation was found for either effect.
- The table holds one reading per cell. The review's five reruns per cell reproduced the two large rows within 80
  instructions and found three small ones unsteady: `malloc(64)` at 13.0 gave 489 four times and 417 once (so 417
  against 489 is not a step from 13.0 to 26.0), `CFDataCreate` at 11.0 ranged from 1,729 to 1,986, and
  `CGEventCreate` moves by the same 72 instructions between 13.0, 15.0, 26.0 and 27.2 without an order by
  version. From 13.0 on the versions are the same within those 72 instructions.
- Not causes, by a third probe (`sdkprobe.c`: `[NSApp run]` with a `CFMachPort` source fed by another thread): at
  sdk 11.0 one message costs about 1.2k fewer instructions than at the clang default (47.2k against 48.4k), and
  adding the Zontan first thread's other differences (all signals blocked, a 1 GiB aligned stack from `mmap`, the
  keyboard layout preload, the request source, an autorelease pool push, 4,000 VM regions) changes nothing (48.9k
  with and without). These figures are from the session that found the cause and were not rerun.
- Changing the field in a built file (8 bytes, then `codesign -f -s -`) behaves like linking with that version:
  `evsplit` built at 11.0 and patched to 27.2 gives the figures of the clang default.

**dyld and `LC_UUID`.** dyld on this machine refuses an executable that declares sdk 16.0 or later and has no
`LC_UUID` ("missing LC_UUID load command", abort before `main`); 15.99 and below are accepted without one (clang
builds with `-Wl,-no_uuid` at 15.4, 15.99, 16.0, 26.0 and 27.2, and a patched copy of
`bootstrap/zontan-macos-arm64`). It does not read the UUID's value (the review ran all-zero and all-ones UUIDs). The writer emitted no `LC_UUID`
and leaves no room after the load commands, so one cannot be patched in.

**Tap batch** (user's yes). Four binaries: `handoff app` (`app`), the same source built with
`-mmacosx-version-min=11.0 -Wl,-platform_version,macos,11.0,11.0` (`app_sdk11`), `keys_zt` of 14.11 and 14.12
(`keys`), and a copy of it with the sdk field set to 15.0 and re-signed ad hoc with its entitlement kept
(`keys_sdk15`). Five interleaved passes with the order rotated, 10,000 keys each from the VS Code session; every
run saw 10,000 keys except `keys_sdk15` in passes 2 and 3 (10,001: one key not from the typist). 13 to 40% of
cycles were on P-cores. Kit, log and scripts are in `~/.cache/zontan-native/bar3-sdk`.

Instructions per key, side medians of the five passes:

| Run | Whole task | Tap thread | Program thread | Mach calls per key |
|---|---|---|---|---|
| `app` | 466,646 | 436,861 | 29,764 | 18.24 to 18.76 |
| `app_sdk11` | 479,371 | 449,605 | 29,910 | 18.23 to 18.83 |
| `keys` | 478,931 | 447,707 | 31,242 | 18.21 to 18.71 |
| `keys_sdk15` | 477,508 | 446,204 | 31,301 | 18.28 to 19.03 |

The raw pairs are too noisy to read: Mach calls per key ran from 18.21 to 19.03 and each call costs about 29k
instructions on the tap thread (14.11, 14.12), so 0.5 calls move a run by more than the gap. `adjust.py` fits one
slope over all twenty runs (each run's calls and instructions taken from its own binary's mean: 29,029
instructions per call on the tap thread, 29,103 on the task), moves each run to `app`'s call count of the same
pass and subtracts `app`:

| Run - `app`, adjusted | Tap thread, median | Tap thread per pass | Whole task, median | Whole task per pass |
|---|---|---|---|---|
| `app_sdk11` | +10,555 | +8,880, +11,002, +10,539, +10,555, +10,993 | +10,614 | +8,838, +11,072, +10,614, +10,612, +11,175 |
| `keys` | +9,370 | +9,304, +10,877, +9,370, +11,885, +9,030 | +10,734 | +10,726, +12,528, +10,734, +13,898, +10,571 |
| `keys_sdk15` | -3,459 | -3,459, -2,609, -3,714, -1,732, -4,016 | -1,836 | -1,836, -1,033, -2,296, +206, -2,508 |

- C built at sdk 11.0 gains what `keys_zt` has: +10.6k per key on the tap thread against +9.4k. `keys_zt` at sdk
  15.0 loses it and goes below C: -3.5k on the tap thread, -1.8k on the task. The program thread is unchanged
  (`keys` +1.5k, `keys_sdk15` +1.6k over `app`, raw paired medians, as 14.11). `app_sdk11` differs from `app` in
  `minos` (11.0 against 26.0) and in the compile as well as in the sdk; the pair that changes the sdk field alone
  is `keys` and `keys_sdk15` (-12.8k on the tap thread), with the probes above. Why the patched binary lands 3.5k
  below C was not found.
- Bar 3 on this batch, a patched binary re-signed by `codesign`, not a build: 1.023x by side medians, the form of
  14.10 to 14.12 (477,508 / 466,646; `keys` 1.026x); 1.005x by the raw paired median (+2,529); 0.996x by the
  adjusted task count ((466,646 - 1,836) / 466,646). Only the adjusted figure is below 1.0, and it assumes that
  the Mach call rate does not depend on the binary. `keys_sdk15` averaged 18.67 calls per key against 18.42 to
  18.46 for the other three (at or above 18.7 in three of its five runs, three of the other fifteen); if the newer
  path or the re-signed file makes about 0.25 more calls per key, the adjustment removes a real cost of about 7k
  and the bar is missed. For chance: at near-equal calls the raw task difference is -1,344 (pass 5, 18.36 against
  18.32) and -5,615 (pass 4). The batch on a real build has to report call counts and all three figures.
- This fits 14.12 (the extra is on the tap thread, outside the callback, and does not follow the answer's
  timing). The probes account for about 5.2k of the 10.6k per key (event decode and encode); the rest was not
  attributed call by call.

**Decision (decided for agents; the file format is expensive to reverse).** Every macOS binary the writer makes
declares `minos 11.0`, `sdk 26.0`, and carries an `LC_UUID`.

- `minos` stays 11.0: the oldest macOS a binary runs on (the floor of [os-primitives](os-primitives.md)).
- `sdk` is the newest macOS release the repository's verify runs on, 26.0 today. For a compiler without an SDK
  the field means "the system behaviors this runtime was tested against"; the system keeps those behaviors for the
  binary on later releases. Raising it is a deliberate change with a verify on that release. 26.0 over 15.0 (which
  needs no `LC_UUID` today): the measured paths are the same from 13.0 on, and a value below the verify machine's
  release asks the system for compatibility behavior nobody here runs; for stages 3 and 4 it also selects the
  current AppKit window and menu behavior. 27.x is not chosen: this machine runs 26. The cost: `std.desktop`'s
  shims were written at 11.0 and now get every AppKit and CoreGraphics behavior tied to 12 through 26 at once,
  and no tap ran at 26.0 before the build (the batch tested 15.0; 26.0 could not be patched in).
- `LC_UUID` in every binary, since dyld demands it from sdk 16.0. The value is deterministic: SHA-256 over the
  code signature's page hashes of the unsigned file with a zero UUID, first 16 bytes, marked as a version 8
  (custom) UUID of RFC 9562. The same program builds to the same bytes; one changed data word changes the UUID.
  A second SHA-256 over the whole file was built first and cost 3.4% of self-build instructions (163 per byte of
  the 23 MB compiler); the page hashes are computed for the signature anyway.
- Every binary, not only the ones that import frameworks: one rule, and programs outside `std.desktop` are not
  moved by it. The runtime imports no `malloc` (hello binds 13 libSystem symbols: `write`, `read`, `poll`, `open`,
  `mmap`, `munmap`, `mprotect`, `madvise`, `lseek`, `fstatat`, `close`, `_exit`, `__error`). Self-build by the
  compiler of main and by a copy patched to sdk 15.0: 111.71 G and 111.73 G instructions (medians of five
  interleaved builds, `ZONTAN_CPUS=1`, `/usr/bin/time -l`).

**As built.** `compiler/macho.zt`: `LC_UUID` after `LC_LOAD_DYLINKER`, 13 fixed load commands of 776 bytes (12 of
752 before); `write_macho` hashes the pages once with the UUID zero, stamps the UUID, hashes the first page again
and hands the hashes to `code_signature`. Measured on the built compiler:

- dyld accepts the binaries, `codesign -v` passes, `otool -l` shows `minos 11.0`, `sdk 26.0` and the UUID; two
  builds of one program are byte-identical; stage 2 equals stage 3.
- Self-build: 111.76 G instructions by main's compiler, 111.48 G by the new one (0.997x, medians of five
  interleaved builds of the new source; the review's one pair: 111.62 G and 111.39 G). The new compiler patched
  back to sdk 11.0 gives the same count (111.51 G against 111.51 G, three builds), so the saving is from the
  writer change, not the field; which line of it saves was not shown.
- Start of a hello: 11.15M instructions at sdk 11.0, 11.42M at sdk 26.0 (+2.4%, medians of five interleaved runs);
  the difference is in dyld and libSystem before `main`.
- Bytes: the load commands grow by 24 bytes and `__text` starts 32 bytes later with one library (816 against
  784; 16 bytes later where the commands ended 8 past a multiple of 16), so every macOS binary differs from main's in the header, in each PC-relative reference from code to
  data, and in the signature. Sizes change only where the 32 bytes cross a page (hello: 121,011 bytes before and
  after).

- Verify on the change: Ubuntu x86-64 host ok (golden 760, no-opt 760, wasm 471, fuzz seeds 1 to 5), `--mac` ok
  without its last step (golden 1,067, no-opt 1,058, wasm 471, fixed point), Linux binaries byte-identical to
  main's (78 of 78 that build, both Linux targets). Reviewed by a separate agent: no defect found in
  the writer; its findings on this section are worked in above.

**Real build** (2026-12-08, on bb7f8137, user's yes). `tests/desktop_real` passes on binaries by the new writer (loopback,
order, no_lock texts and time, split), so no AppKit or CoreGraphics behavior tied to sdk 12 through 26 broke
these cases. Bar 3 batch: `handoff app` (`app`), `keys_zt` of 14.12 at sdk 11.0 as control (`keys`) and `keys_zt`
built by the new compiler (`keys_sdk26`); five interleaved passes with the order rotated, 10,000 keys each from
the VS Code session; every run saw 10,000 keys; 8 to 15% of cycles on P-cores. Kit, log and scripts are in
`~/.cache/zontan-native/bar3-sdk-real`.

Instructions per key, side medians of the five passes:

| Run | Whole task | Tap thread | Program thread | Mach calls per key, range (mean) |
|---|---|---|---|---|
| `app` | 459,687 | 429,844 | 29,755 | 18.12 to 18.18 (18.14) |
| `keys` | 472,112 | 440,811 | 31,253 | 18.05 to 18.10 (18.08) |
| `keys_sdk26` | 462,576 | 431,270 | 31,258 | 18.10 to 18.29 (18.16) |

| Run against `app`, whole task | Side medians | Raw paired median | Adjusted for Mach calls |
|---|---|---|---|
| `keys` | 1.027x | +12,467 (1.027x) | +13,519 (1.029x) |
| `keys_sdk26` | 1.006x | +2,931 (1.006x) | +2,434 (1.005x) |

- **Bar 3 is missed: 1.006x.** All three figures are above 1.0. The raw pairs are above it in every pass (+2,090
  to +3,671); the adjusted pairs in four of five (-110, +3,415, +2,244, +2,434, +2,891). Pass 1 is high for `app`
  too (463,886 against 459,513 to 459,947).
- The writer change removes 9.5k of the 12.4k per key by side medians. `keys` and `keys_sdk26` differ in the sdk
  field, the `LC_UUID`, code placement (`__text` 32 bytes later) and the signature; the pair that changes the sdk
  field alone is the patched one above. By raw paired medians the tap thread's extra
  falls from +11.0k to +1.4k (+2,040, +1,894, +1,426, +646, +659 per pass); the program thread stays at +1.5k, as in 14.11. What is
  left is split about evenly between the two threads; its cause on the tap thread was not looked for.
- `keys_sdk26` makes no measurably higher number of Mach calls: its mean is 0.02 per key above `app`'s, the
  paired median difference 0.00; one run (pass 1, 18.29) is above the others. Calls moved far less than in the
  patched batch, so the slope `adjust.py` fits here (34k to 35k per call, 29k before) rests on little variation;
  the raw figures do not depend on it.
- The patched copy's 3.5k below C on the tap thread was an adjusted figure, and it did not appear here. The raw
  paired medians of the two batches agree: the patched copy was +2,529 on the task and +895 on the tap thread
  against `app`, the real build +2,931 and +1,426. The likeliest reading is the one warned of above: the
  adjustment removed a real cost with `keys_sdk15`'s extra Mach calls, so "goes below C" does not stand.
- Accepted by the user 2026-12-08 at 1.006x, the cause of what is left not explained; no further chase
  ([Missed bars](../goals.md#missed-bars)).

### 14.14 The key code of a replacement's text (2026-12-08, on 5131116b)

Found by hand with the Vietnamese input method (zontan-vi-ime) in TextEdit and VS Code: a fast `ddaw` gave `đ` and a
fast `tas` lost its tone, while `tos`, `aa` and `vieetj` were fine. The `a` showed and vanished when the next key came
before `a` was released.

- **Cause**: `post_units` created the text events with virtual key code 0, the code of the `a` key. While the
  physical `a` was down, the system took the replacement for the same key already held and dropped it; the delete
  (code 51) still ran, so the `a` vanished. The typist helpers press and release at once, so `tools/real.zt` could not
  show it (`ddaw` passed at gaps 0 and 10 ms).
- **Choice**: the text events carry `TEXT_KEY_CODE` 90 (F20), a key almost nobody holds. Code 255 was tried first and
  was worse by hand (more applications dropped events with an unknown code). With 90, `tas`, `ddaw`, `vieetj` and a long
  sentence were right in TextEdit and VS Code and in the other applications the user tried.
- **Limit**, written in [std.desktop](../../lib/doc/std.desktop.md): a global hotkey bound to F20 sees every
  replacement, and a user who holds F20 (a Karabiner hyper key) can still lose text. Applications that read the key
  code rather than the text were not all tried (a terminal in key-reporting mode, JetBrains, Google Docs).
- **Not tested by a program**: a typist that holds a key down needs a down/up API that `press` does not give. The
  regression is checked by hand (`tas` fast against `tos`).

## 15. Stage 3 plan: menu bar item and front application (2026-12-08)

Status: WRITTEN 2026-12-08 on branch `desktop-s3` (worktree `../zontan-desktop-s3`, from main f694841e, after the
merge of memory-safety stage 3 part 3); REVISED 2026-12-09 after three reviews by separate agents: the blocking
findings of the first two are the first two points of 15.1, and the third added the bounded give-up, the deadline
that a perform moves, the front-application record without a name and the text check that leaves the runtime
untouched; APPROVED by the user 2026-12-09. Building starts with a rebase onto main. Stage 3 makes `set_status`,
`front_app`, `FrontApp` and `MenuPicked` real on macOS arm64, which is what the per-application modes and the
autocomplete fix of the input method need (§9, the user's order of 2026-12-08). The window stays stage 4:
`open_window`, `send_page` and `close_window` keep their stage-2b stubs. The session (`lib/std/desktop_session.zt`)
and every program that does not import `std.desktop` do not change. Every choice below was decided for agents.

### 15.1 Shape

- **Only `main` uses a shell.** Nothing stops a spawned task from using the `Shell` that `main` opened today: E0247
  forbids building one, not passing one. Stage 3 makes that unsafe: the first thread reads a request's bytes from the
  requester's heap while the requester waits, a second requester would overwrite the request record and the held text
  of the first, and `stop(task)` discards a heap the first thread may still be reading (d1-threads §3.5). So every
  public function of `std.desktop` that opens or takes a shell (`open_shell`, `next_event`, `next_event_within`,
  `set_status`, `front_app`, `open_window`, `send_page`, `close_window`, `watch_keys`, `replace_key`, `press`)
  starts with one private check, before it branches to the real or the session code: `running_task()` is true, so
  `fail("std.desktop is used only from main")`. The task aborts, `wait` gives its report, and `main` keeps its shell.
  The session refuses the same way, so a program the session accepts runs for real. With `main` the only requester,
  request memory belongs to a task nobody can stop (`stop` takes a spawned task; the end of `main` is `exit_group`).
  Rejected: a check inside each intrinsic against a context base saved at start (real only, so the session would
  accept what the real build aborts), and a check-time rule that a `Shell` does not cross into a task (capture
  analysis through structs, lists and closures, for one type). D2's parallel workers never reach `std.desktop`: a
  function runs on them only when it and every callee have no effect (`compiler/parallel.zt` `pure_funcs`, 30-44,
  and its users at 106-110), and `desktop` and `keys` are effects.
- **A request is served while a key waits.** The tap stub holds the first thread for up to 50 ms
  (`VERDICT_MILLIS`) waiting for a key's verdict, and the run loop performs requests only after it returns. The code
  that handles a key may issue a request before it answers: zontan-vi-ime returns `[Save, ShowStatus]` for the
  modifiers event that completes its switch chord. That request would wait until the stub gives up: input held 50
  ms, the key passed unchanged, `replace_key` false. The session answers such a request at once, so the two would
  differ. So a request bit in the verdict word is the one flag that a request is waiting. It is bit 2, and the
  sequence moves up to bit 3 (`SEQUENCE_SHIFT` 3): `UL_COMPARE_AND_WAIT` compares the low 32 bits only, so a sleeper
  would not see a higher bit change. The requester fills the request record, stores done 0, sets the bit with an
  exclusive pair (release), wakes the verdict word and signals the run-loop source as today. A key's stub stores its
  expected value with an exclusive pair as `expected | (old & bit)`, so a new key never erases a waiting request.
  One routine, `desktop.perform`, serves both callers: it clears the bit with an exclusive pair, returns at once
  when the bit was already clear, and otherwise runs the request, stores done and wakes the requester. The stub's
  wait loop reads the word with `ldar`: answered goes to the answer as today; the bit set calls `desktop.perform`
  and goes on waiting, its deadline moved later by the counter ticks the call took (the deadline counts from the
  key's arrival, `compiler/desktop.zt` 803-805, so a slow perform would otherwise make `replace_key` false where
  the session gives true); otherwise it sleeps on the word. The run-loop source calls the same routine. Whoever
  clears the bit performs, so a request runs exactly once, without a lock. The bit is clear before done is stored,
  and `main` is both the only requester and the only answerer, so an answer never meets the bit. An answer followed
  at once by a request leaves both bits set: the stub takes the answer, and the run loop performs the request as
  soon as the callback returns. At the deadline the give-up exchange compares against `expected`. Today a mismatch
  there returns to `wait` (813-818), which is right only while an answer is the one thing that changes the word.
  The give-up becomes bounded: a mismatch with answered or the bit set still returns to `wait`, whose loop takes
  the answer or performs and comes back to give up again (the deadline had passed before that perform, so the moved
  deadline has passed too); any other word passes the key, counted as a dropped click is, and leaves the word as it
  is. So a key is held at most 50 ms and the time of the performs it served, under the system's own tap timeout
  (`timed_out`, 830-836). The stub calls `desktop.perform` with
  its own state live in x19 to x28, so the routine saves the callee-saved registers it uses (`emit_perform` saves
  x19 and x20 today). Stage 4's `send_page` takes the same path.
- **A tap entry inside the first thread's own work passes its event.** The perform now runs AppKit code
  (`statusItemWithLength:`, `setMenu:`, `frontmostApplication`), and the tap source is in the common modes
  (`add_to_main_loop`, 373-375): if one of those calls runs the run loop, the stub is entered again, inside a stub
  that waits or inside a perform. The inner stub would store its own expected value over the outer key's, and wait
  50 ms for a verdict `main` cannot give while it waits for done. So one bss word, read and written by the first
  thread only, is above zero while a stub is between its record and its return and while `desktop.perform` runs a
  request; a tap entry that finds it above zero passes its event unqueued and counts it. The stub reads the word
  after its branches for the timeout notice and the kinds it does not take (769-772), so a nested timeout notice
  still turns the tap back on. The stub raises the word after `publish_record` and lowers it on the give-up and
  answered exits only, because entries that never raised it share `pass` and `out` (837-840); `desktop.perform`
  raises and lowers it around a request it runs, not when it found the bit clear. Step 0 (f) asks whether
  the three calls ever run the run loop; the word and the bounded give-up are built whatever it answers, because
  the probe cannot show that no system version does.
  Rejected: a posted word beside the bit (the first draft: it could leave the bit set with nothing posted, and the
  give-up then looped), and answering the pending key as passed before any request (cheaper, but it changes the
  session and its golden outputs, and the key the program was about to replace passes unchanged).
- **One handler object, made at start, before `start_program_thread`** (as `load_keyboard_layout`), so before the
  program thread applies the sandbox: `desktop_policy_start` is a start call on that thread, and it races the first
  thread's `[NSApp run]` (step 0 settles whether `finishLaunching` moves before `start_program_thread`). A class
  `ZontanDesktopHandler` made from `NSObject` (`objc_allocateClassPair`, `class_addMethod` with type `v@:@` for
  `menuPicked:` and `frontChanged:`, `objc_registerClassPair`), one instance (`new`) kept for the life of the
  process, and that instance added as observer of `NSWorkspaceDidActivateApplicationNotification` on
  `[[NSWorkspace sharedWorkspace] notificationCenter]`; `frontChanged:` reads nothing from the notification and
  queues a kind-6 record. `objc_allocateClassPair` returns Nil when the name is taken:
  the start stops with a message and exit 1, as a program thread that does not start. At start, not at
  `open_shell`: every program that reaches a `desktop_*` intrinsic opens a shell first, and a request round trip at
  open buys nothing.
- **The status item** is made by the first `set_status` (`statusItemWithLength:` -1.0, the variable length, in `d0`;
  returned +0, so retained) and lives as long as the process (§3.1). No removal: an empty title and menu leave an
  empty item.
- **Requests carry bytes.** The request record gains a bytes pointer, a length and a text word. The intrinsic reads
  the length from the `Str` header on the program thread (after `box_inline`, as `desktop_replace`); the first thread
  reads exactly those bytes while `main` waits in the request, so no Zontan code runs on that heap meanwhile. Two
  kinds join `WATCH_REQUEST`: `STATUS_REQUEST` 2 and `FRONT_REQUEST` 3.
- **Text up, first thread to program: a copy in `malloc` memory, by request only.** The front request answers the
  byte length and leaves the pointer in the request's text word. On the program thread one held-text pair in bss
  (pointer, length) takes it over, freeing a held text nobody claimed, and the text word is zeroed once taken.
  `desktop_text(buffer)` copies at most the buffer's length into a `zeroed_str` and frees it. The first thread
  calls `malloc` only for a length above 0, and a NULL from `malloc` is length 0. No pointer is ever in a ring
  record, so none becomes a Zontan value (§3.7). `held_text` gives "" when the bytes copied differ from the length,
  and makes its text from the copied bytes with `std.fs.text_of_bytes` (no effect; valid UTF-8 or `None`, which is
  ""), the rule of memory-safety for texts made from outside bytes. `UTF8String` gives valid UTF-8, so `None` is
  not expected. The runtime does not change: `valid_text` is private there, `pub` alone would not let std reach it
  (std reaches a runtime body through a name in `lib/runtime_roots` and a declaration without a body, as
  `lib/std/fs.zt` 32), and a new root is wanted by every program unless it is listed as optional
  (`compiler/zontan.zt` `wanted_root`, 535-538), a risk to bar 1 for nothing. Any length works. Stage 4's
  `PageMessage` needs a text in a record and plans that path then.
- **Records**: kind 6 front application (no fields), kind 7 menu pick (index at 16). Neither is pending (kind 4 and
  above, as a click). `std.desktop` decodes kind 6 as `FrontApp(front_app())`: the application in front when the
  program reads the event, not the one of the notification. A program that lags sees the newest name more than
  once and never an application that is no longer in front, which is what a mode per application needs. Carrying
  the notification's name in the record was the alternative: an exact history, for a `malloc` in the callback, a
  pointer in the ring read before the head moves, a free on every drop and a second record kind for a drop. A full
  ring (15 records for every producer but the permission watch, 14.3.2) drops both kinds as it drops a click,
  counted. A dropped front application still arrives: the drop stores a front-stale flag (`stlr`) and then reads
  the head again (`ldar`); when the ring has room by then, it takes the flag back with an atomic exchange and, if
  the flag was still set, queues the record as usual. `desktop_next` takes the flag with an atomic exchange
  whenever it finds the ring empty, before its time check (so `next_event_within(shell, 0)` gets it too), and
  answers kind 6. The second read closes the case in which `main` drains
  the ring and sleeps between the producer's first read of the head (`ring_used_into`, 668-674) and its store of
  the flag; `desktop_next` stores the head with `stlr` (934), so one of the two always sees the other. A dropped
  pick is lost and counted, as a click. All producers stay on the first thread. `FrontApp` records come from the
  start, whenever the front application changes, asked or not; a session run gives them only when its script
  does, so the doc says to handle them.
- **The name** of an application: `bundleIdentifier`; when nil, `executableURL.path`; when nil, "" (the process is
  gone, or nothing is in front). Read with `UTF8String` inside the autorelease pool of the request; a NULL result
  (a string it cannot convert) is length 0 and nothing held, never `strlen(NULL)`.
- **The menu travels packed in one `Str`**: the title, then per entry a NUL byte, a kind byte (`i` item, `c` checked
  item, `s` separator) and the entry's title. The public `set_status` drops NUL characters from titles before it
  branches, so the session shows what the real menu shows (written in the doc). The first thread scans the bytes once,
  every read below the length, and builds a new `NSMenu` (`setAutoenablesItems:` NO): items by
  `initWithTitle:action:keyEquivalent:` with action `menuPicked:`, target the handler, tag the entry's index
  (separators counted), `setState:` 1 when checked; `separatorItem` for `s`. Then `setTitle:` on the item's button
  and `setMenu:` on the status item itself (the button's `setMenu:` is the contextual menu of a view), and our
  references released. Strings through `CFStringCreateWithBytes` (UTF-8, length given, no NUL needed, released
  after use); bytes that are not UTF-8 give an empty string made the same way with length 0 (the Mach-O writer has no
  `__cfstring` section for a constant). It may answer NULL even then: the title is then not set and the entry not
  added, never a nil passed on, and `CFRelease` is never called on NULL. `separatorItem` returns +0 and is not
  released. No title and no key equivalent is ever nil (the key equivalent is the empty string): AppKit raises an
  Objective-C exception for nil, and none can unwind through emitted frames. An empty menu (`[]`) is `setMenu:` nil,
  so a click on the item opens nothing; an empty `NSMenu` would draw an empty box. One request per `set_status`, so
  the menu never shows half built; one request per entry was the alternative, with a half-built menu to hide.
- **A pick**: `menuPicked:` reads `[sender tag]` and queues it. A pick made in a menu that was open while `set_status`
  replaced it carries its index in that open menu. Programs keep entries at fixed places and change titles and checks
  (written in the doc). A generation check that drops such picks was the alternative; it loses the user's pick
  whenever a `set_status` lands while the menu is open, and zontan-vi-ime sets the status on events the open menu
  does not stop: the switch chord typed with the menu open, a change of front application.
- **`front_app`** is a request: `[[NSWorkspace sharedWorkspace] frontmostApplication]` on the first thread.
- **`FrontApp` is asynchronous to keys.** The workspace posts the notification after the switch, so a key typed right
  after Cmd-Tab can reach the program before `FrontApp`. Step 0 measures the delay; the doc states it, and that
  `front_app()` reads the application in front now when a key's application matters.

### 15.2 Intrinsics and the module

| Intrinsic (`std.native`) | Runs on | Does |
|---|---|---|
| `desktop_status(menu: Str) -> Int` | first thread (request) | makes the item on the first call, sets title and menu from the packed text; returns 0 |
| `desktop_front() -> Int` | first thread (request) | the byte length of the front application's name; the text is held |
| `desktop_text(buffer: Str) -> Int` | program thread | copies the held text, at most the buffer's length, frees it; returns the bytes copied |

`desktop_text` refuses a buffer the task may not write, inside the routine, as the room writers do:
`branch_unless_writable` (`compiler/rt.zt` 5196) and the length, then `forget_text_kind` (5206) on the buffer it
writes; refused, it copies nothing, frees nothing and returns 0. `desktop_next` gains the check its 16-word copy
lacks, first, before it answers the pending key and before it takes a record: a record that is not a writable heap
text of at least 128 bytes gets no copy and the answer `NOTHING_YET`. `std.desktop` passes `zeroed_str` buffers to
both, so neither refusal is reached from std.

`lib/std/desktop.zt` real branch: `set_status` calls `desktop_status(status_text(title, menu))`; `front_app` is
`held_text(desktop_front())`; `native_event_within` gives `FrontApp(front_app())` for kind 6 and
`MenuPicked(index)` for kind 7; `held_text(0)` is "" with no call.
`desktop_text` joins the buffer writers of `compiler/codegen.zt` (`writes_buffer`) and `compiler/cse.zt`
(`is_clobber`) in the commit that makes it write. None of the three is in cse's pure list, so two `front_app` calls
are never merged. The main-only check of 15.1 sits in the public functions, before the real and session branches;
`desktop_session.zt` is untouched.

### 15.3 Steps

Each step ends with its own tests passing and one commit; the stage ends with the review of step 6 and the verify of
15.4.

0. **Probe, outside the repository** (`~/.cache/zontan-native/desktop-s3-probe`, C and one JXA script; no tap, so
   no yes is needed, but it brings Finder to the front about thirty times: hands off for about three minutes, said
   before and after). A C accessory program on `[NSApp run]`, built in the order the runtime uses: the application and
   the observer of 15.1 on the main thread, then a second thread that applies the profile of
   `seatbelt_desktop_profile` with `sandbox_init` (as the program thread does) and then asks the main thread for the
   status item, its menu and `frontmostApplication`. Run plain and sandboxed, the sandboxed run twice: the profile
   applied before the main thread enters `[NSApp run]` (the worst case of the race in 15.1) and after it. Questions:
   (a) does `frontChanged:` run on the main thread (`pthread_main_np`)? (b) do notifications arrive for
   `open -b com.apple.finder` and back, plain and under the profile, and also with an observer added after the
   profile? (c) does `frontmostApplication` read a name, and does the item show with its menu, under the profile? (d)
   can `osascript -l JavaScript`, started from the VS Code terminal, reach the item through Accessibility
   (`AXExtrasMenuBar` of the process, the item's title, `AXPress`, the menu's entries with their titles and
   `AXMenuItemMarkChar`, `AXPress` on entry 2) so that the action runs, also against the sandboxed probe? (e) the
   delay of the notification: a thread reads `frontmostApplication` every millisecond and notes when it changes,
   against the notification's arrival, over ten switches. (f) do the three perform calls run the run loop, and what
   do they cost? A source0 in the common modes is signalled before each of `statusItemWithLength:`, a menu of five
   entries with `setMenu:`, and `frontmostApplication`, all called from a run-loop callback; the probe notes
   whether the source performed during the call and the call's time, the first and the median of 100. (g) is
   `[NSApp run]` after an explicit `finishLaunching` harmless (the runtime sends `run` in a loop,
   `compiler/desktop.zt` 315-321)? Rules: the two sandboxed orders differ: `finishLaunching` is sent
   before `start_program_thread`, as `load_keyboard_layout` runs there, unless (g) says no: then stop and ask. (a)
   no: stop, the single-producer ring needs another hop, write it and ask. (b) works only through the observer
   added before the profile: `FrontApp` rides a connection opened before the sandbox, and the doc says it stops if
   that service restarts. (b) or (c) fail under the profile: find the smallest added rule from the denial log. In
   every configuration that is kept (a rule added, or a connection opened before the profile and used after it),
   probe whether it opens a path past the profile, as §11.12 did for `nsurlsessiond`. For `net`: the sandboxed
   probe asks LaunchServices to open `http://127.0.0.1:<port>/` while a local listener watches. For `process`: it
   asks LaunchServices to open a file URL to a script and to an application bundle it wrote in its own directory
   (nothing may run), asks `NSWorkspace` to open an application of the system with arguments and an environment
   (`openApplicationAtURL:configuration:`; it may open, the arguments and the environment may not arrive), and, if
   the denial log names the Apple events service, sends one Apple event to Finder. None of these opens a path: a
   rule joins `seatbelt_desktop_profile` in step 4 on an existing line (a service on the `DESKTOP_SERVICES` line,
   `lib/std/sandbox.zt` 302; a new line in a module the runtime imports shifts abort-site lines, 14.3.3), and
   [sandbox](../sandbox.md) names the paths tested, not "no path". One opens: stop and ask the user (front application
   off under `--sandbox`, or the rule with its limit written as the window's network is). (d) no: the menu cases of
   step 4 become hand steps. (f) a source performs during a call: the doc says a key typed during that call passes
   unchanged; the costs are reported, and a first call above 50 ms goes into the doc beside it. Answers go into
   15.3.1 before step 1.
1. **Main-only check, intrinsics and the module.** The check of 15.1 in the eleven public functions; a golden
   `desktop` program in which a spawned task calls `set_status` on `main`'s shell: `wait` gives the report, and the
   program prints its message only (no trace: std lines move in steps 2 and 3), then `main` sets the status itself
   (session on every host; the real build joins `tests/desktop_real` in step 4). The three intrinsics declared in
   `lib/native.zt`; `desktop_intrinsics()` grows to nine; native bodies that change nothing yet (`desktop_status`,
   `desktop_front` and `desktop_text` return 0), so a real build behaves as on main apart from the check;
   `lib/std/desktop.zt` real branches, `status_text`, NUL dropped in `set_status`, `held_text` with
   `std.fs.text_of_bytes`, kinds 6 and 7; `compiler/stdlib.zt` regenerated (in every step that touches `lib/`).
   Tests: std (`status_text` for items, checked items, separators, an empty menu and a NUL in a title; a kind-7
   record is `MenuPicked`), compiler (`zontan.zt` 2361: a macOS lowering of a program calling `set_status` and
   `front_app` reaches the three, a session lowering none). Then bar 1 at once (`zt-byte-identity` against the
   merge base with main): the declarations of `lib/native.zt` are the change most likely to reach other binaries,
   and a miss found here costs one step, not five.
2. **Requests while a key waits, and the front application.** The request bit, `SEQUENCE_SHIFT` 3, the stub's
   loop with the moved deadline and the bounded give-up of 15.1; `desktop.perform` as the one routine that clears
   the bit and saves what it uses; the first-thread word that makes a nested tap entry pass its event; handler
   class, instance and observer before `start_program_thread`; the `frontChanged:` stub; the name helper of the
   request; the kind-6 record and the front-stale word with its second read of the head; `desktop_next` taking the
   flag when the ring is empty and checking its record; `FRONT_REQUEST`; real `desktop_front` and `desktop_text`
   with its refusal, named in `writes_buffer` and `is_clobber`. The two refusals (`desktop_text`, `desktop_next`)
   cannot be reached from std, and a program cannot import `std.native` (`compiler/check.zt` 340): they are not
   run by any test, and step 6 names them for the reviewer to read. Tests: the bss layout test with the new words;
   proof by hand (no tap): a program prints `front_app()` and the next two `FrontApp` events across
   `open -b com.apple.finder` and back, and the path of a test program without a bundle identifier brought to the
   front through System Events. At the end, tap runs, each asked: the four `tests/desktop_real` cases (`loopback`,
   `order`, `no_lock`, `split`) and two new ones. `during_key`: at least 500 typed keys; the program calls
   `front_app` on every key down before `replace_key`, on every other key again right after `replace_key` (an
   answer followed at once by a request, both bits set), and also between events at times that do not follow the
   keys (`next_event_within` with short waits), so requests land both while a key waits and while none does.
   Passes when the typed output is the replacements exactly (no original key leaks) and no key waits 50 ms (the
   program's measured time from key to answer). `late_request`: the typist leaves 200 ms between
   keys, and on one key in ten the program sleeps, 45 to 55 ms and 80 ms in turn, then calls `front_app`, then
   `replace_key`. Passes when every such `front_app` returns a name, each such key is in the output replaced where
   `replace_key` gave true and unchanged where it gave false (always false after 80 ms), and every other key is
   replaced: requests land on both sides of the deadline, and the stub is alive after each. No case can place the
   bit between the stub's last read and its give-up exchange (a few instructions): that branch is the `wait` loop
   the other cases run. Switching applications while it types is left
   out: the typed keys would go to the other application.
3. **Status item and menu.** Request bytes, `STATUS_REQUEST`, the item made once, the menu from the packed bytes
   (never a nil title, the empty key equivalent, `[]` as `setMenu:` nil), the `menuPicked:` stub and the kind-7
   record. Tests: the bss layout test; proof by hand: a program shows `ZT` with `a`, a separator, `b` checked; the
   probe's script picks entry 2 and the program prints `MenuPicked(2)`. At the end, the same six tap cases, asked,
   with `during_key` and `late_request` now calling `set_status` and `front_app` before `replace_key`.
4. **Real cases and the sandbox.** `tests/desktop_real` gains `front` (the program prints `front <name>` for
   `front_app()` and each `FrontApp`; `run.sh` brings Finder forward, or System Settings when Finder is already in
   front, and then the first application back, `open -b` for a bundle identifier, `open -a` for a path; then a slow
   reader: the program reads until 500 ms pass with no event, then stops reading while `run.sh` makes 20 switches
   and waits a settle time well above the delay of step 0 (e), then reads until 500 ms pass with no event. It
   reads 16 `FrontApp`, the ring's 15 and the one the flag gives, each naming the application in front; 15 means
   the flag was lost. The second read of the head needs a preemption no case can place: step 6 names it), `menu`
   (a JXA
   script `tests/desktop_real/menu.js` checks the title, the entries and the mark and picks entry 2, and the program
   prints `picked 2`; then the program replaces the menu with new titles at the same places while the script holds
   it open, and the pick still prints `picked 2`; the script cancels an open menu on any failure), `short` (status
   texts of at most 7 bytes, which take `box_inline`: "V" with `[]`, "" with `[]`, a trailing `Separator`, a last
   item with an empty title, read back by the script) and `main_only` (the program of step 1, real). Each case runs
   twice, plain and built with `--sandbox --allow-desktop`. No GUI session (ssh, CI) prints `SKIP`, as missing
   Accessibility for the script does, as the tap cases do. The skip becomes one per case: today the first `skip`
   line ends the whole script (`run.sh` 29, `exit 0`), and the four new cases make no tap, so they run first and
   run without the tap's permission. The profile rule of step 0 if one is needed, with the
   [sandbox](../sandbox.md) row. Round trips: 1,000 and then 10,000 calls of `set_status` (five entries) and of
   `front_app`, with the process footprint before and after each; growth with the count means a leak in the
   hand-written retain and release. The script drives the system's interface only; Zontan has no surface for that,
   so it is not a tool to port.
5. **Documents.** `lib/doc/std.desktop.md`: the real `set_status`, `front_app`, `FrontApp`, `MenuPicked`; only `main`
   uses a shell; the delay of `FrontApp` measured in step 0 and `front_app()` for a key's application; `FrontApp`
   arrives unasked in a real run and only by script in a session, so handle it; a `FrontApp` names the application
   in front when the program reads it, so a program that lags may read the same name twice; what step 0 (f) found
   about a key typed during `set_status`; the fixed-places rule; NUL dropped; an empty menu opens
   nothing; what a name is; the window still stage 4. [capabilities](../capabilities.md) line 219 ("the menu bar item
   and the window come in later stages" becomes the window alone); [sandbox](../sandbox.md) if the profile grew; this
   note's results.
6. **Review by a separate agent, before verify.** The diff of steps 1 to 5 and the goal of this stage, not these
   conclusions, with the request hand-off between threads, the held text, the two refusals and the second read of
   the head that no test runs, and the main-only rule (memory safety) named as the parts to read first. Findings
   acted on in one commit.

#### 15.3.1 Facts of step 0

Run 2026-12-09 on main 12b161a2 (macOS 26.7.3, arm64), outside the repository in
`~/.cache/zontan-native/desktop-s3-probe` (`probe.m`, `menu.js`, `run.sh`, outputs in `runs/`). The probe declares
`minos 11.0`, `sdk 26.0`, as the Mach-O writer does (14.13). It makes the application (accessory policy), the
`ZontanDesktopHandler` class with `objc_allocateClassPair` and its instance as observer on the main thread, then a
second thread that applies the desktop profile of `seatbelt_desktop_profile(no_rules())` with `sandbox_init` and asks
the main thread for the front application, the status item and its menu through a run-loop source, as the runtime
does. A second observer is added by a request after the profile. Configurations: plain; `before` (the main thread
waits until the profile is applied, then enters `[NSApp run]`); `after` (the profile is applied once the main thread
runs); each with an explicit `finishLaunching` before the second thread starts, and `plain` and `before` also without.

| Question | Answer |
|---|---|
| (a) `frontChanged:` on the main thread | yes, every notification, every configuration (`pthread_main_np` 1) |
| (b) notifications under the profile | yes: `open -b com.apple.finder` and back arrive in all five configurations, to the observer added before the profile and to the one added after it |
| (c) name and item under the profile | yes: `frontmostApplication` reads the bundle identifier; the item shows with its five entries (JXA reads them) |
| (d) JXA reaches the item | yes, plain and in both sandboxed orders with an explicit `finishLaunching`: System Events lists one menu bar for the accessory process (`menuBars[0]`, the extras bar), title `ZT`, entries `a`, `""` (separator), `b` with `AXMenuItemMarkChar` `✓`, `c`, `d`; `AXPress` on entry 2 runs `menuPicked:` with tag 2 on the main thread. `AXPress` on the item returns after 1.5 s (System Events waits while the menu tracks). Fails in `before` without `finishLaunching` (below) |
| (e) delay of the notification | it leads: a background thread reading `frontmostApplication` every millisecond sees the change 0.4 to 2.7 ms after the notification, and the on-screen window order (`CGWindowListCopyWindowInfo`, first layer-0 window) changes 10 to 45 ms after it, over 16 switches. When keys start going to the new application is not measured: that needs a tap |
| (f) do the calls run the run loop | no: a source0 in the common modes signalled before each call never performed during it, 0 of 100 for each of the three calls, in plain, `before` and `after`. Cost, first / median of 100 over the four runs: `statusItemWithLength:` 13.9 to 23.5 ms / 0.88 to 0.94 ms; title, a five-entry menu and `setMenu:` 4.5 to 7.2 ms / 0.020 to 0.025 ms; `frontmostApplication` and the name 0.08 to 0.10 ms / below 0.001 ms. No first call reaches 50 ms |
| (g) `[NSApp run]` after an explicit `finishLaunching` | harmless: `NSApplicationDidFinishLaunchingNotification` is posted once (count 1 at ready, never 2), the run loop runs, items, notifications, picks and JXA all work |

**The two sandboxed orders differ.** With the profile applied before `[NSApp run]` and no explicit
`finishLaunching`, `run` finishes launching under the profile: the denial log names `mach-register
com.apple.axserver`, `com.apple.tsm.portname`, `mach-lookup com.apple.coreservices.appleevents` and
`com.apple.hiservices-xpcservice`, and JXA cannot reach the item (`Invalid index`). With `finishLaunching` sent first,
only `com.apple.hiservices-xpcservice` is denied in that order, and AppKit writes five `Connection invalid` lines to
stderr when the profile lands; the item, the menu, notifications and JXA all work. The `after` order has neither. A
stage-2 program (`open_shell`, one `next_event_within` of 300 ms, built with `--sandbox --allow-desktop`) on main
showed no denial in two logged runs and no such line in nine runs: in practice the program thread applies the profile
after `run` has started.

**Paths past the profile.** Each sandboxed order against a plain control, with a loopback listener on 47124 and
markers the opened code would write:

| Attempt | plain (control) | `before` | `after` |
|---|---|---|---|
| `openURL:` `http://127.0.0.1:47124/` | opens, the listener gets the request | refused (0), no request | refused (0), no request |
| `openURL:` a `.command` script in the probe's directory | runs | refused, nothing runs | refused, nothing runs |
| `openURL:` an application bundle in the probe's directory | runs | refused, nothing runs | refused, nothing runs |
| `openApplicationAtURL:` that bundle with an argument and an environment | runs, both arrive | not reached (the call before it fails) | refused ("You do not have permission to run"), nothing runs |
| `openApplicationAtURL:` Calculator with an argument and an environment | opens with the argument | refused ("corrupt") | opens, without the argument |
| Apple event `misc/actv` to Finder (`kAEDoNotPromptForUserConsent`) | sent (0) | -600, lookup denied | -600, `appleevent-send com.apple.finder` denied |

The environment of a system application cannot be read (`ps -E` shows none for Calculator), so for it only the
argument is known not to arrive; the bundle shows that neither reaches code the probe chose. None opens a path: the
`after` order opens a system application without its arguments, the case the rule of step 0 allows.

#### 15.3.2 Decided while building

- `finishLaunching` is sent before `start_program_thread`, beside `load_keyboard_layout` (rule of step 0, (g) yes).
  Today's runtime has the race it closes: a program thread that wins it leaves the program without its own
  Accessibility server (no other program can read its interface) and without the text input port.
- No profile rule is added: (b) and (c) hold under the profile as it is. `com.apple.hiservices-xpcservice` stays
  denied; the five `Connection invalid` lines are left to the rare order in which the profile lands before `run`
  starts, and step 4's sandboxed cases report any such line on stderr.
- The doc of step 5 says: the notification led the window order by 10 to 45 ms here, when keys change target is not
  measured, and `front_app()` reads the application in front now when a key's application matters. (f) found no call
  that runs the run loop, so it says nothing about keys typed during `set_status`; the nested-entry word is built
  anyway (15.1).
- The menu cases of step 4 run by JXA (d), not by hand.

Step 2 (2026-12-09):

- Start order on the first thread: activation policy, `load_keyboard_layout`, the handler class, its instance and the
  observer, `finishLaunching`, the request source, `start_program_thread`; the order of the probe.
- The nested-entry check sits right after the branches for the timeout notice and the kinds above it, before the
  own-post check, so a nested entry of our own post is passed and counted as well; the count is `DROPPED_AT`, the word
  a dropped click raises.
- The stub sleeps on the word it read (no answer, no request bit), not on `expected`: the same value whenever no
  request is set, and a request stored between the read and the sleep then wakes it.
- A kind-6 record that finds the ring full is counted as dropped even when the second read of the head then queues
  it.
- `desktop_next` also clears the text kind of its record buffer once the check passes, as the room writers do.
  `desktop_text` with no held text returns 0 and touches nothing.
- `tests/desktop_real/run.sh` prints one `NOTE` line per new case (the counts of `during_key`, the sleeps and answers
  of `late_request`); `verify.sh --mac` shows them beside the `PASS` lines.
- Proof by hand, no tap: `front_app()` then two `FrontApp` across `open -b com.apple.finder` and back read
  `com.microsoft.VSCode`, `com.apple.finder`, `com.microsoft.VSCode` (3 of 3 runs, one with a bundle-less program
  running). A bundle-less program (`NSApplicationActivationPolicyRegular`, no bundle) brought to the front by System
  Events gives `FrontApp` with its executable path, then VS Code (4 of 5 runs). The run that failed got no event at
  all within 8 s, the return to VS Code included; its cause is not known (a stray copy of the program from an earlier
  run whose `kill` hit only the subshell is the likely one), and 4 runs after it passed.
- Tap runs (asked): the six cases of `tests/desktop_real` (`loopback`, `order`, `no_lock`, `split`, `during_key`
  with 500 keys, `late_request` with 60) all pass, 38.7 s.

Step 3 (2026-12-09):

- Three bss words after `HANDLER_AT`: the request's bytes pointer and length, and the status item; the ring and the
  action list move up by 24 bytes (`RING_AT` 256, total 10,496).
- `desktop.status` walks the bytes with two pointers (scan position, end), so every read is below the end. The title
  is set on the item's button only when both the string and the button exist. The empty key equivalent is made
  once per request from a zero-length range; when even that is NULL, items are skipped and separators still added.
  The menu is `[NSMenu new]`; a NULL menu leaves the title set and the old menu in place. A kind byte other than
  `s` is an item, checked only for `c`.
- `menuPicked:` queues kind 7 with the sender's tag at 16, under the same 15-record limit as `frontChanged:`.
- Proof by hand (no tap): a program sets `ZT` with `a`, a separator, `b` checked and `cờ`; the probe's `menu.js`
  reads the four titles and the mark on `b`, presses entry 2, and the program prints `MenuPicked(2)`, then sets
  `V` with no menu and exits.
- `during_key` calls `set_status` (five entries, the title and the checks alternate) on every key down before
  `front_app`; `late_request` calls it after the sleep, before `front_app`.
- Tap runs (asked): the six cases of `tests/desktop_real` with these `set_status` calls all pass, 38.5 s.
  `during_key`: keys 500, refused 0, unnamed 0, between 1592, slowest 24 ms. `late_request` (sleep, answer): 45
  true, 80 false, 50 false, 80 false, 55 false, 80 false.

Step 4 (2026-12-09):

- The new cases run before the tap cases and only in a GUI session (`launchctl managername` is `Aqua`); otherwise
  one `SKIP shell cases` line. A tap case's `skip` now skips that case only: `ready` returns, `run_case` stops the other
  program (`pkill -P`, as `limited` runs in a subshell) and the case's verdicts are left out.
- Programs that wait for a cue read a line from stdin (a FIFO `run.sh` writes) and mark each stage on stderr. Stdout
  written to a file is buffered until the program blocks, so `run.sh` waits on stderr only, and `front` writes its
  lines there. The first `front` runs failed for that reason: `run.sh` waited for the Finder line, which arrived only
  when the program paused, so the switch back landed after the pause.
- `front`: `run.sh` waits for each switch with `lsappinfo front` (bundle identifier, else the executable path). The
  quiet time of both reads is 1,500 ms, the tap cases' `QUIET_MILLIS`, not 500: 500 never failed on time here
  (`open -b` back took 80 ms), but it leaves little room on a loaded Mac. Settle time 1 s. Plain and sandboxed read
  16 `FrontApp` after the 20 switches, each the first application.
- `menu`: the program replaces the menu 1,000 ms after it reads the first pick; the script opens the menu again 0.2 s
  after its pick and holds it 2 s before it reads it and picks again. Timed once (1 s hold): the press that opens the
  menu returned after 0.33 s (not the 1.5 s of step 0); in the program's time the menu was open from at most 550 ms
  after the first pick, and the second pick came 1,338 ms after the first. Verdicts: the title and the first read,
  `picked 2` twice, and `replaced` on stderr once (the program replaced the menu before it read the second pick). What
  the held read shows is a NOTE, not a verdict: it read the new titles when the menu was replaced, so System Events
  either reads the item's current menu or the open menu was redrawn; it cannot tell the two apart. The first version
  (700 ms, held read expected new) could replace the menu before the script opened it again and pass without testing
  the case (the review of step 4 found it); 1,500 ms with a 1 s hold never replaced it. Through System Events a
  separator reads as title `""`, disabled; an item with an empty title reads as `null`, enabled.
- `short`: the four texts read back as written; the item with an empty title and no menu is still listed.
- `main_only`: the golden program built real prints the task's message only, plain and sandboxed.
- Round trips (plain build): `set_status` median 568 to 572 µs (five entries, the title alternating), `front_app` 30 to
  38 µs, over three runs. The leak verdict reads `leaks`, not the footprint: the leaked bytes after 1,000 and after
  11,000 calls must be equal (they were: 283 blocks before the first call, 287 after it, then constant, all AppKit
  `NSXPCConnection` cycles of about 14 KB). The footprint is reported: +9 to +10 MB over the first 1,000 `set_status`,
  then +2.5 to +8 MB to 11,000; over 50,000 calls in steps of 10,000 it stayed between 18.9 and 23.5 MB with no trend,
  so it cannot show a leak of less than a few hundred bytes a call.
- Sandboxed runs wrote no stderr line besides the markers (no `Connection invalid`). No profile rule was needed;
  [sandbox](../sandbox.md) is unchanged by this step.
- The new cases take about 40 s, builds apart. Not run: the no-GUI skip (ssh), the script's skip without
  Accessibility, and the tap cases since the per-case skip (they run in the verify, asked).

### 15.4 Bars, hand steps and verify

| # | Bar | How |
|---|---|---|
| 1 | Every binary of a program that does not import `std.desktop` byte-identical, all targets, golden included. Programs that import it change by design: the real builds, and the session builds by the main-only check, with their golden outputs unchanged | `zt-byte-identity`, the merge base with main (after the rebase) vs branch; run after step 1 and again at the end |
| 3 | No new wake-up while idle | `top -stats idlew` over 30 s after the start, as 14.5, on a program with a status item, a menu and the observer, against the keys-only program. Key CPU is not re-measured: the tap stub gains an exclusive pair and two plain stores per key and a bit test per wake, `desktop_next` one compare per call. A tap batch only with the user's yes |
| 5 | Self-build instructions <= 1.01x | `/usr/bin/time -l`, 5 interleaved runs, idle Mac |
| 7 | Binary size of the keys-only program and of a menu bar program | reported |
| - | Round trip of `set_status` (five entries) and of `front_app`; footprint after 1,000 and 10,000 calls | reported, median of 1,000 calls; no growth with the count |

Bar 4 (memory against C) stays in stage 5. Hand step, once, with the user looking: the letter shows in the menu bar,
the menu opens under it, the mark and the separator look native, the title changes when the program sets a new one,
the item follows light and dark mode, a pick closes the menu, and an empty menu opens nothing. Then the same program
started as a launch agent, as zontan-vi-ime is installed, plain and built with `--sandbox --allow-desktop`: the item
shows, `FrontApp` arrives, a pick works.

Verify: `zt-ubuntu-verify` first, Docker arm64 and `verify.sh --mac` in parallel with it (`--mac` runs
`desktop_real`, now with the new cases and their taps: asked, and the user is told before and after), the x86-64
golden. Then the report, and the merge only with the user's yes.

### 15.5 Results

Step 5 (2026-12-09): `lib/doc/std.desktop.md` states the real `set_status`, `front_app`, `FrontApp` and `MenuPicked`, the
main-only rule, fixed places, NUL dropped, the empty menu, what a name is, the 10 to 45 ms notification lead and
`front_app()` for a key's application; `docs/capabilities.md` says the window alone is still to come;
[sandbox](../sandbox.md) is unchanged (the profile did not grow; the tested paths stay in 15.3.2). `compiler/stdlib.zt`
regenerated by `tools/embed.zt`.

Step 6 review (a separate agent, read-only): no memory-safety finding. Acted on in one commit: the doc now states the
50 ms plus served requests, the empty name, the 15-event ring that drops a pick, held keys and the pick-from-old-menu
reason; sandbox 3.6 names the connections opened before the profile. Not acted on: `make_handler` does not test the
result of `new` (nil only when out of memory at start; a `cbz` to `stop_starting` would change the real binary, left for
the user), main-only is tested through `set_status` only, and the old-menu pick is not proven by the `menu` case.

Verify (2026-12-09, tree f869c872): Docker arm64 ok (fuzz 5 x 200, 0 mismatch); `--mac` ok (golden 526 s, wasm golden
486/0, `desktop_real` 91 s with taps, all PASS; `set_status` median 532 us, `front_app` 35 us, leaked bytes constant
14,400 from 1,000 to 11,000 calls, `during_key` 500 keys 0 refused, slowest 22 ms, sandboxed stderr 0); Ubuntu x86-64
ok on the second Ubuntu box (the first box was unreachable; third-party check skipped, no git checkout there; fuzz 5 x 200, 0
mismatch). x86-64 golden only, as agreed.

Bars: 1 met, 1,479 of 1,506 byte-identical against main 12b161a2; the real differences are `desktop_keys`
(191,721 -> 192,425 B) and `kernel_mac_desktop` (191,961 -> 192,393 B) on macOS, both import `std.desktop`; the other 25
DIFFERS lines are programs that fail to build on both sides with identical output. 3 met: a program with a status item,
a three-entry menu and the observer, `top -stats idlew` over 30 s: 0, 0, 0, 2 (no tap run: the keys-only baseline is the
1 to 2 of 14.5, not re-measured in the same session). 5 met: 1.0083x instructions (112.76 G against 111.84 G, median of 5
interleaved, main as base). 7: keys-only 192,425 B (+704), status item program 192,777 B, hello unchanged.

Hand step (user looking): the letter shows, the menu opens under it with item, separator, three items; the tick and a
pick close the menu; the title changes Z, A, B, Z; an empty menu opens nothing. The letter stayed white in light and in
dark mode, and so did the clock and Wi-Fi next to it (the menu bar follows the wallpaper here), so the item follows the
system as the other items do. The same program as a launch agent, plain and built with `--sandbox --allow-desktop`:
the item shows, `FrontApp` arrives for each application switch, a pick works, stderr has no line besides the program's.

Open: `make_handler` does not test the result of `new` (step 6); the keys-only idle comparison in one session.

## 16. Stage 4 plan: the window and the page bridge (2026-12-09)

Status: WRITTEN 2026-12-09 on branch `desktop-s4` (worktree `../zontan-desktop-s4`, from main 5139b338); REVISED the same day after a review by a separate agent
(read-only, the note and the code): the start that cannot hang, the wider probe with the delegate as a layer of its
own, the closed flag and the message limit of the ring, the view check of the two stubs, and bars 1 and 8 reworded
came from it; APPROVED by the user 2026-12-09, with a yes to each of the ten points of 16.5. Stage 4 builds web stage 9 ([web](web.md) §3.9: `send_js`,
`listen_js`, effect `js`) and makes `open_window`, `send_page`, `close_window`, `PageMessage` and `WindowClosed` real
on macOS arm64, with the policy, the navigation refusal, the `WKContentRuleList` layer and the reach test of §3.5 and
§5. The session (`lib/std/desktop_session.zt`) does not change. Every choice below was decided for agents; those that
are expensive to reverse are repeated in 16.5 for the user's yes. Nothing here is measured yet: step 0 measures, and
each of its questions has a rule for both answers.

### 16.1 Shape

The page's side (web stage 9):

- **`send_js(name, text) -> Cmd[M] uses js` is a command, not the plain call of [web](web.md) §3.9.** Commands are
  issued after the frame (`issue_hosted`, `lib/std/web.zt` 1657), so the script finds the element the same step's
  `view` just made: the reason `focus` is a command, and what the uses named in §3.9 need (a canvas, a third-party
  widget). `update` stays without an effect call, the driver records sends on the page value as it records
  requests, and the first message of a page ("ready", §3.5) is a command of the first step, which `open(app)`
  issues in a test. The plain call was the alternative: a send from `update` reaches the script before the frame,
  the record lives in a slot beside storage and not in the page, and `main` would send "ready" where no test
  of the page sees it. The cost: commands after the first step go out in `web_frame`, which the host runs from
  `requestAnimationFrame` (`lib/web_host.js` 97-104), and a hidden page may get no frame, so an answer to
  `send_page` would wait until the window shows again. Step 0 (l) asks; if so the host schedules the frame with
  `setTimeout` while `document.hidden`. This changes approved text (16.5).
- **`listen_js(app, name, handle: fn(Str) -> Option[M]) -> App[S, M] uses js` is a window listener.** It is
  `listen(app, "js:" + name, ...)` with the event's `value` as the text. A message from the script is a
  `CustomEvent` named `js:<name>` on `window`, its `detail` the text; `deliver` (`lib/web_host.js` 117) passes a
  string `detail` as the value. So there is no `web_message` export, no new entry to prune, and `App`, `Listener`
  and `Entries` keep their layout: a page that does not use `js` keeps its module. The export of [web](web.md) §3.5
  (`web_message(name, text) -> flags`) is not built and its row goes. A listener for a `js:` event runs its
  delivery in a microtask (`queueMicrotask`), so a script that sends from inside a patch (a custom element's
  callback) never enters an export that is running. A `detail` that is not a string is dropped there.
  `listen(app, "js:shell", ...)` would hear the same messages without `js` in the manifest. It is left so: a
  script can already hand text to any window listener (a made-up `keydown` with the text as its key), so no
  check in `listen` bounds what comes in, and one would change the module of every page that calls `listen`
  (bar 8). `js` bounds what goes out, and `listen_js` is the declared way in.
- **Out: one import, `web_send(name, text)`, last in `web_import_list()` and imported only when reached.** Today
  every page imports the whole list (`compiler/wasm_rt.zt` 402-407). `web_send` is added only when the program
  still calls it after unmade variants are folded (`SendCommand` never made: no call), and it is last, so no other
  import's index moves. A `mount` that was given a table hands the text to `handlers[name]` only, in a
  microtask; without a table (the `.html` form) the host hands it to `window.webkit.messageHandlers[name]` when
  the page has one (the window, below); with neither, nothing. §3.5 had the webview's handler first: a `.js`
  page shown inside another application's webview would then hand its text to that application.
- **The site's side.** The `.js` form becomes `mount(element, handlers)` and resolves to an object with
  `send(name, text)`, which dispatches the event above. The `.html` form has no table: it is a page opened from
  disk, where sends go nowhere, or the page of a window. The host's text grows for every page (about ten lines);
  the module of a page without `js` must not change (bar 8).
- **Driver and session.** `message_js(page, name, text) -> Page` delivers a script's message (it is
  `window(page, "js:" + name, ...)`), `sent_js(page) -> List[Str]` gives every send since `open` as
  `"<name> <text>"`. The session prints `send_js <name> <text>` when the command is issued and reads the line
  `message_js <name> <text>`, with the escapes `respond` takes for its body. Four places: `play` in
  `lib/std/web.zt`, `SCRIPT_COMMANDS` in `lib/std/web_dom.zt`, `play_line` and a new `env_web_send` in
  `lib/wasm_host.zt`, and the browser harness (`tests/web/browser/harness.js`: the word, and a handler table that
  prints).
- **Effect `js`**, the twelfth (`compiler/types.zt` 115-118), approved with the web design ([web](web.md), the
  decisions table). No flag and no policy: a page has none, and a native session only prints. The page gate
  (`compiler/web_gate.zt`, E0303) already lets an unlisted effect through; a test says so for `js`. Only the
  manifest of a program that declares it changes. SPEC §7 gains the name and §9's `std.web` row the effect:
  bar 6 of §6 becomes "the two effect names, and `js` with web stage 9".

The window:

- **The document is the policy, then the page.** `std.desktop` builds, in Zontan, `<!doctype html><meta
  http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' 'wasm-unsafe-eval';
  style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">` followed by the page text unchanged. Under the
  claim of §7 the page text is the program's, so it is hostile: nothing of it may be parsed before the policy. The
  spike put the tag after the page's own `<meta charset>`, so a script placed before that tag ran without a
  policy. The page's own doctype then arrives inside the head, where the parser ignores it; the load is a string,
  so the charset tag decides nothing. `base-uri` and `form-action` are named because `default-src` does not cover
  them. No `img-src data:` (the spike had it): §3.5 says "nothing else", and adding a source later is one token.
- **One window, made by the request.** `open_window` is a request to the first thread (as `set_status`): an
  `NSWindow` (titled, closable, miniaturizable, resizable; `setReleasedWhenClosed:` NO), a `WKWebView` whose
  configuration has the non-persistent data store, the handler object as script message handler under the name
  `shell`, and the rule list; the handler is navigation delegate and window delegate; then `loadHTMLString:` with
  a nil base URL, `center`, `makeKeyAndOrderFront:`, and the application activated. Link previews
  (`allowsLinkPreview`) and the fraudulent-site check (`fraudulentWebsiteWarningEnabled`, a lookup on the
  network) are turned off. No UI delegate, so
  `window.open`, file choosers and script dialogs do nothing. With a window open, the request only brings it to
  the front and answers `Ok`; title, page and size of that call are not used, as in the session.
- **The request's arguments.** Title and document travel packed in one `Str` (the title, a NUL, the document), as
  the menu does; width and height in two request words. The public `open_window` drops NUL from the title and
  refuses a size of 0 or less before it branches, with the session's message, so both sides answer alike.
- **Navigation.** The delegate allows one navigation per view: the first (a word the open request zeroes), only
  when its target frame is the main frame, and only when the stub's web view is the one in the view word, so a
  view that is closed but not yet gone gets nothing. Every later action and every subframe or new-window action is cancelled (the block's `invoke` at +16,
  policy 0). That covers links, `location`, forms, `<meta refresh>`, the context menu's reload, a dropped file,
  and addresses another application would open (`mailto:`).
- **The rule list is compiled at start, before the program thread.** One rule, `url-filter` `.*`, action `block`.
  `WKContentRuleListStore` compiles only asynchronously, with a completion block. A program that reaches
  `desktop_window` compiles at start, after the handler is made, and the completion stub keeps the list and then
  starts the program thread. So `main` never waits on it, and the store writes its file before the program thread
  applies the sandbox profile. The stub is entered from WebKit, on the first stack and with WebKit's registers,
  while `start_program_thread` takes the context base in x19 (`compiler/desktop.zt` 494): the start saves it in a
  bss word. A one-shot timer of 2 s is armed with the compile, and whichever of the two comes first starts the
  thread, once (a word only the first thread touches): a completion that never runs cannot keep `main` from
  starting. After the timer there is no list until a late completion stores one. Compiling at the first `open_window` was the alternative: `main` would sit in that
  request while the first thread is free, so each key typed meanwhile waits 50 ms and passes unchanged, and under
  `--sandbox` the store's file write is denied. No list (the compile failed, or is not back): `open_window` answers
  `Err("the window's load rules did not compile")`, an answer the session never gives. A layer that is skipped quietly is not a layer. The block is
  four words in bss filled at start (`_NSConcreteGlobalBlock` from libSystem, the global flag, the stub, a
  descriptor of two words): the writer has no pointer bind in a data section.
- **WebKit is loaded only by a program that reaches `desktop_window`**: the runtime imports one WebKit symbol
  then (`_WKErrorDomain`, as the spike), which is what puts the load command into the binary. The three delegate
  methods, the rule list and their stubs are emitted under the same condition. A keys-only or menu program gains
  no load command and only the two new record kinds in `desktop_next`.
- **Program to page.** `send_page` is a request: `callAsyncJavaScript:arguments:inFrame:inContentWorld:
  completionHandler:` (macOS 11, the oldest the binary declares, `compiler/macho.zt` 33) with the fixed body
  `window.dispatchEvent(new CustomEvent("js:shell", { detail: text }))`, the text as the argument `text`, the
  page's world, no completion handler. The text is an `NSString` argument, never part of the source (§3.5).
  Without a window: nothing. A text sent before the page's script listens is lost; the page's first message says
  it listens (§3.5), and the doc says so.
- **Page to program.** The stub of `userContentController:didReceiveScriptMessage:` runs in its own autorelease
  pool. A message whose web view is not the one in the view word, a body that is not an `NSString`, or one whose
  `UTF8String` is NULL, is dropped and counted. Otherwise it
  copies the bytes (`strlen`, so a message ends at its first NUL; above 1 MiB a drop; `malloc` only above length
  0, NULL from it is a drop), stores the pointer in a side array of 16 words in bss, one per ring slot, and queues a kind-8 record with
  the length at 16. `desktop_next`, when it takes a kind-8 record, moves that slot's pointer into the held-text
  pair (freeing a held text nobody claimed, as the front request does) and zeroes the slot, both before it stores
  the head, so the producer cannot reuse the slot first; `std.desktop` reads it
  with `desktop_text` and `text_of_bytes`, as `front_app`. No pointer is in the bytes copied to Zontan. A page
  message is dropped, before any `malloc` and counted, when the ring already holds 8 records: a page that floods
  cannot fill the ring, where a key that finds it full passes unchanged (`compiler/desktop.zt` 934-939). The page
  gets no sign of a drop, and the doc says so. The length is `strlen`, kept although `send_page` carries a NUL
  the other way: the exact length needs `getBytes:` with a range passed on the stack.
- **Closing.** `windowWillClose:` queues kind 9 (`WindowClosed`), clears the window and view words and sends both
  objects `autorelease`, so they go when the pool around the close is popped: the event's pool for the red
  button, the request's pool for `close_window`, which sends `close`. The stub has no pool of its own (the
  objects would go inside `close`). A full ring must not lose the event, which the session always gives: the
  drop stores a closed-stale word that `desktop_next` takes when the ring is empty, built as the front-stale word
  of 15.1. Messages queued before the close arrive before `WindowClosed`; the session refuses a `message` line
  after a close, and the doc says a program may still read some. `close_window` without a window does
  nothing. The page's model goes with the view; the next `open_window` builds both again.
- **Keys in the window.** A program without a main menu has no key equivalents, so paste may not reach a field of
  the page. Step 0 asks (j); if so, the first `open_window` sets a main menu that is never shown, with the
  standard edit actions and Close.
- **Storage.** The page's origin is opaque. `storage()` in the host (`lib/web_host.js` 247) already answers null
  when the getter throws, so `load_item` is `None` and `save_item` keeps nothing. The program keeps the
  settings (§3.5). Step 0 (h) checks that the getter is what throws.
- **Not built:** several windows; a message for a page whose process died (the window stays blank until the
  program closes it); images in the page; a size or position the program reads back; a name other than `shell`.

### 16.2 Intrinsics and the module

| Intrinsic (`std.native`) | Runs on | Does |
|---|---|---|
| `desktop_window(packed: Str, width: Int, height: Int) -> Int` | first thread (request) | opens the window with the title and document, or brings the open one to the front; 0, 1 when there is no rule list, 2 when an object could not be made, 3 when a private selector of 16.6 is missing, 4 below macOS 26.0 |
| `desktop_page(text: Str) -> Int` | first thread (request) | sends the text to the page of the open window; 0 |
| `desktop_close() -> Int` | first thread (request) | closes the open window; 0 |
| `web_send(name: Str, text: Str)` | the page | the import of 16.1; a native build never reaches it |

Request kinds 4 to 6 join `WATCH_REQUEST`, `STATUS_REQUEST` and `FRONT_REQUEST`; they take the path of 15.1, so a
`send_page` is served while a key waits. Record kinds 8 (page message, length at 16) and 9 (window closed) join
kinds 6 and 7; neither is pending. New bss words: width, height, window, view, rule list, navigated, closed-stale, the context base, the started mark,
the block, the side array; the layout test (`compiler/desktop.zt`, the test at its end) follows.

`lib/std/desktop.zt`: `window_document(page)` (public to the module's tests only) builds the document;
`open_window` checks, packs and maps 1 to the `Err` above, 2 to `Err("the window could not be made")`, 3 to
`Err("this macOS lacks a switch the window needs")` and 4 to `Err("a window needs macOS 26 or later")`;
`send_page` and `close_window` call their intrinsics; `native_event_within` gives `PageMessage(held_text(length))`
for kind 8, beside kind 6 (it calls an intrinsic, and `record_event` stays without one), and `record_event` gives
`WindowClosed` for kind 9. `WINDOWS_LATER` goes.
`lib/std/web.zt`: `SendCommand { name, text }` as the last variant of `Command`, `send_js`, `listen_js`,
`message_js`, `sent_js`, `Page.sent`, the session word and line.

### 16.3 Steps

Each step ends with its own tests passing and one commit; the stage ends with the review of step 8 and the verify
of 16.4.

0. **Probe, outside the repository** (`~/.cache/zontan-native/desktop-s4-probe`: one Objective-C program on
   `[NSApp run]` built in the runtime's order, a listener, one JXA script). No tap. It shows a window about forty
   times and types into it through System Events: hands off for about six minutes, said before and after, and
   only with the user's yes. Every run is made plain and under `seatbelt_desktop_profile`, the profile applied by
   a second thread after the rule list compiled, as the runtime will. Questions:
   (a) Does WebKit take a block built by hand as 16.1 says (no signature), and does the completion run on the main
   thread? The compile's time, the first and the median of 20; the time to `main` and the footprint with WebKit
   linked and the list compiled, against the same program without WebKit.
   (b) Where is the store's file and how large? Does a list compiled before the profile block loads in a window
   opened after it? What does a compile under the profile answer?
   (c) Reach. A page tries each channel against a listener on loopback and on the Mac's own address (TCP and
   UDP), and names made for the run (a `.local` name watched on the multicast group). The delegate is a layer
   like the other two, so five runs: no layer (the control: each channel must arrive, or the row proves nothing
   and is marked so), the delegate alone, the policy alone, the rule list alone, all three. In every run the
   page itself reports each channel as attempted, and the run with the rule list alone first shows the page
   loaded and running (a list that blocks the page's own document passes every row for nothing).
   Channels: `fetch`, `XMLHttpRequest`, `WebSocket`, `EventSource`, `sendBeacon`, `WebTransport` when present,
   `RTCPeerConnection` with a STUN and a TURN server at the listener, `<img>`, `<script src>`, `<link>`
   stylesheet, `@import`, CSS `url()`, a font face, `<video>`, `<object>`, a worker from a blob, `<link>`
   `dns-prefetch`, `preconnect`, `prefetch` and `preload`, `<a ping>`, `<iframe src>`, `<iframe srcdoc>` and a
   frame without `src`, each trying `fetch` and `RTCPeerConnection` from inside, a form submit, `location =`, a
   link click, a link with `target=_blank`, `<meta refresh>`, `window.open`, `mailto:`, a policy tag removed by
   script, `document.write` of a document that tries again, and a script placed before the page's own charset tag
   (the spike's hole). Through Accessibility, on a link and on an image: the context menu's download, search and
   look-up entries and the Services menu. From script, as what leaves the page without the network: a link with
   `download` and a blob, `navigator.share`, `window.print()`, a copy to the pasteboard with and without a click.
   (d) `callAsyncJavaScript`: is the selector there, is a nil handler taken, does a text with quotes, a newline,
   U+2028, an emoji, a NUL and 1 MB arrive equal, do 1,000 sends arrive in order, is a send before the page's
   script ran harmless? The first thread's time per call.
   (e) Page messages: the body's class for a string, a number, an object; a lone surrogate; the empty string;
   1 MB.
   (f) Closing by `close` and by the red button (pressed through Accessibility): `windowWillClose:` once each,
   `autorelease` in it safe, and after 20 open and close rounds the leaked bytes (`leaks`), the footprint and the
   count of WebKit processes.
   (g) Does a real page start behind the policy tag: the `tests/web` counter and ZTKey's settings page (about 151
   KB): standards mode, the module compiles, a click works.
   (h) `localStorage` on this origin: what throws.
   (i) Cost of an open for the 151 KB page, cold and warm: the first thread's time inside the open (keys typed
   then are late by it) and the time to the page's first message.
   (j) Keys: paste, copy, cut, select all and undo typed into a field of the page, without a main menu and with
   the hidden one; Cmd-W.
   (k) Does any of the open, load, send and close calls run the run loop (a source signalled before each, as
   15.3 (f))?
   (l) Does a page that is miniaturized, or fully covered, still get animation frames: an echo of a program's
   text through a command, in both states?
   Rules. (a) refused: the block gets a signature as a compiler's has, asked again; a compile above 50 ms: the
   number is written and the user asked (the alternative is a lookup before the compile). (b) fails after the
   profile: the smallest rule, probed for a path past the profile as §11.12 was, or stop and ask. (c) a channel
   arrives with the three layers: stop and ask; for `RTCPeerConnection` the probe first tries the preference that
   turns it off, a private one, which is the user's choice; for an entry of the context menu it first tries a
   subclass of the view that empties the menu (`willOpenMenu:withEvent:`). Names cannot be watched: stop and ask,
   the claim of §7 is not shown for DNS. A download, a share sheet, a print dialog or a pasteboard write that
   works: written into [capabilities](../capabilities.md) as what a page reaches through the user's own hands, or
   closed, the user's choice (16.5). The rule list blocks the page's own document: stop and ask. A channel the policy lets through and the rule list
   stops, or the other way: written into [sandbox](../sandbox.md) as what each layer carries. (d) no: stop and
   ask (the other route splices text into source, which §3.5 forbids). (f) not once each, or unsafe: the objects
   are released by the next window request instead. (h) another call throws: the host catches it there. (i) the
   first thread's time in an open is above 500 ms (the system turns a tap off after 1.0 to 1.25 s, §11.5): stop
   and ask. (j) the menu is built only if paste needs it. (k) yes: the doc says keys typed during that call pass
   unchanged. (l) no frames: the `setTimeout` of 16.1. The doc of step 7 names the macOS version the probe ran
   on as the tested floor of the policy and of `callAsyncJavaScript`; the binary declares 11.
   Answers go into 16.6 before step 1.
1. **Effect `js`, `send_js`, `listen_js`, natively.** The effect in `compiler/types.zt` (count, names, the E0301
   list) with its tests; `SendCommand`, the two functions, `Page.sent`, `message_js`, `sent_js`; the session word
   and line in `play` and `SCRIPT_COMMANDS`; `compiler/stdlib.zt` regenerated (in every step that touches `lib/`).
   Tests: std (a page that sends "ready" in its first step and answers a message; `sent_js` and `message_js`; a
   name nobody listens to gives nothing), a `tests/web` case `script_echo` (native kind), `tests/errors` for a
   missing `js`, a gate test that a page may use `js`. Then bars 1 and 8 at once.
2. **The web target and the hosts.** `web_send` in `lib/native.zt` and `web_import_list()`, imported only when
   reached; `issue_hosted`; `env_web_send` and the word in `lib/wasm_host.zt`; `lib/web_host.js` (the import,
   `detail`, the microtask, `handlers`, `send`, the frame by `setTimeout` while `document.hidden`); `mount(element, handlers)` in `compiler/web_page.zt`; the harness.
   Tests: `script_echo` equal on the engine and, on `--mac`, in Chrome; a compiler test that a page without
   `send_js` has no `web_send` import. Bars 1 and 8 again, the host's lines and compressed size.
3. **Intrinsics and the module.** The three `desktop_*` declarations with bodies that answer 0 and do nothing;
   `window_document`, the packing, the checks before the branch, kinds 8 and 9 in `record_event`. A real build
   now answers `Ok` and shows nothing, for this step only. Tests: std (`window_document` starts with the policy
   and ends with the page unchanged, also for a page that starts with a script; packing; a kind-9 record; kind 8
   has no std test, its text comes from an intrinsic), compiler (a macOS lowering reaches the three, a session lowering none). Bar 1.
4. **The window.** The WebKit import and the reach condition, the block, the rule list at start with the program
   thread started by its completion, the open request, the navigation stub, `windowWillClose:` and kind 9, the
   close request, the hidden main menu of (j), and the additions of 16.6: the two private switches with
   answer 3 when one is missing, answer 4 below macOS 26.0, the view subclass that empties the context menu, the
   AutoFill default and the one profile rule. Tests: the bss layout; proof by hand (no tap, hands off): a program
   opens the counter page, closes it after two seconds, reads `WindowClosed`, opens it again, and a second run is
   closed by the red button.
5. **Messages.** The message stub, the side array, kind 8 in `desktop_next`, the page request. Proof by hand: a
   page that sends "ready" and echoes; 1,000 texts each way arrive in order and equal.
6. **Real cases** in `tests/desktop_real`, GUI session only, plain and built with `--sandbox --allow-desktop`.
   `window`: open, "ready", an echo each way with the texts of (d), `close_window`, `WindowClosed`, open again,
   the red button pressed by the script, `WindowClosed`; a second `open_window` while open answers `Ok`.
   `reach`: a page written by hand runs the channels of (c) against a listener and reports each through the
   handler; it passes when the page reported every channel attempted, each channel that has a failure signal
   reported it, the listener stayed quiet through a settle time, and a control connection made by `run.sh`
   itself arrived. The control of the page: the same file opened in the Chrome of the web browser kind, without
   the policy, where every network channel must reach the listener. `rules`: a program started with
   `CFFIXED_USER_HOME` at a directory it cannot write, if step 0 (b) shows the store follows it (the real Library
   is never touched; otherwise the case is a hand step): `open_window` is the `Err`. Reported: the costs of 16.4. One tap case, asked:
   `page_during_key`, 200 keys with a window open, `send_page` before `replace_key` on every key; it passes as
   `during_key` does, and the page counts 200 texts; then `open_during_key`, one key answered by a cold
   `open_window` and then `replace_key`: the key arrives once, replaced or unchanged, and the tap is still on.
7. **Documents.** `lib/doc/std.desktop.md` (the window as built, send after the first message, a message ends at
   a NUL, the ring, late keys during an open), `lib/doc/std.web.md`, SPEC §7 and §9, [web](web.md) §3.5, §3.9 and
   §9 row 9, [capabilities](../capabilities.md), [sandbox](../sandbox.md) (what each layer carries, the paths
   tested), §3.5 and bar 6 of this note, the host's line count in [goals](../goals.md).
8. **Review** by a separate agent (the diff and the goal, not the conclusions), findings acted on, then the verify.

### 16.4 Bars, hand steps and verify

| # | Bar | How |
|---|---|---|
| 1 | Every binary of a program that imports neither `std.desktop` nor `std.web`: byte-identical, all targets, golden included. Programs that import either change by design (native builds of pages by the driver and the session: `tests/web`, `tests/leak/web_page_leak`, `tests/capabilities/web_gate`), named in the results | `zt-byte-identity` against the merge base, after steps 1, 2, 3 and at the end |
| 8 | The module (`.wasm`) of every `tests/web` and `bench/perf/web` page that does not use `js`, built optimized: byte-identical (unmade variants are folded only then, `compiler/zontan.zt` 1446-1448; a `--no-opt` page may import `web_send`). The `.html` and `.js` files grow by the host's new lines only. A miss at step 1: the cause is found and removed, or the bytes and the cause go to the user before step 2 | the modules compared; the host <= 600 lines and <= 5 KB compressed (3,551 B today), the counter page's size reported |
| 3 | No new wake-up while idle | `top -stats idlew` over 30 s on a program that reaches the window and never opens it, against the menu program; with a window open and idle: reported |
| 5 | Self-build instructions <= 1.01x | as 15.4 |
| 7 | Binary size of a window program; growth of the keys-only and menu programs | reported |
| - | Start added by WebKit and the rule list; footprint before any window; an open to the first message (151 KB page); `send_page`, median of 1,000; the first thread's time in an open; leaked bytes and footprint after 20 and 200 open and close rounds | reported; the leaked bytes equal at both counts |

Bar 4 (memory against C) stays in stage 5; the probe of step 0 is its C side for the window. Hand step, once, with
the user looking: the window comes to the front with its title, the page works, a field takes typing and paste,
the red button closes it, it opens again, it follows light and dark mode. Then the same program as a launch agent,
plain and sandboxed (row 10 of §11, open since stage 0).

Verify: `zt-ubuntu-verify` first, Docker arm64 and `verify.sh --mac` in parallel with it (`--mac` runs the web
browser kind and `desktop_real` with its windows and taps: asked, and the user is told before and after), the
x86-64 golden. Then the report, and the merge only with the user's yes.

### 16.5 For the user

Expensive to reverse; the user said yes to all ten on 2026-12-09.

1. `send_js` is a command (16.1), which changes the "(a plain call)" of [web](web.md) §3.9.
2. The public names: `send_js`, `listen_js`, `message_js`, `sent_js`; the session's `send_js` line and
   `message_js` word.
3. Effect `js` enters SPEC §7 and §9 (approved with the web design on 2026-11-25; bar 6 of §6 is reworded).
4. The site's side of a `.js` page: `mount(element, handlers)`, its result's `send(name, text)`, and messages to
   the page as `CustomEvent` `js:<name>` on `window`.
5. In a window the page's name for the program is `shell`, fixed.
6. The policy text of 16.1, with no image source.
7. A program that reaches `open_window` loads WebKit and compiles the rule list at every start, `main` starts
   when the compile is back (2 s at most), and one file stays in the user's Library (step 0 names it); without
   the list `open_window` is an `Err` the session never gives.
8. Page messages can be lost without a sign to the page (the ring), end at a NUL, and a text sent to the page
   before its first message may be lost.
9. A `mount` with a table never uses a webview's handler (changes a sentence of §3.5); `listen` on a `js:` name
   is not refused.
10. What a page may reach through the user's hands (download, share, print, pasteboard) is decided after step 0
    shows which of them work.

### 16.6 Results

#### Step 0: the probe (2026-12-09)

macOS 26.7.3 with the WebKit of Safari 27.2, arm64: the tested floor of the policy, the rule list,
`callAsyncJavaScript` and the two private selectors below. The probe is `~/.cache/zontan-native/desktop-s4-probe`
(`probe.m`, `run.sh`, `listen.py`, `ui.js`, `reach.html`, `summary.py`; logs in `runs/<tag>.*`). "Plain" is no
profile; "sandbox" is `seatbelt_desktop_profile`, applied by a second thread after the compile. The probe carries
the entitlement of §3.6 (without it no WebKit helper starts under the profile) and declares min 11.0, SDK 26.0, as
the Mach-O writer does (`compiler/macho.zt` 33-34). Numbers are from runs with that declaration; what was
measured only with the toolchain's default declaration (27.2) says so.

**The declared SDK decides whether the profile closes the page's network.** Found because the probe was first
built with the toolchain's default declaration and its sandbox control failed.

| SDK in `LC_BUILD_VERSION` | Under the profile, no layer |
|---|---|
| 11.0, 12.0, 13.0, 14.0, 15.0, 25.0, 26.0 (min 11.0) | every channel of the control arrives: loopback, the Mac's address and the name, TCP and UDP (tags sx-sdk11 to sx-sdk26.0, sy-sdk250, ms-none, w-sn) |
| 27.0 (min 11.0), and the toolchain's default (min 26.0, SDK 27.2) | no TCP or UDP of the page arrives, only the DNS queries of its names (sx-sdk27.0, sy-sdk27, and six runs of six in `runs-sdk27/`). `(allow network-outbound)` whole restores every channel; `(remote ip "localhost:*")` and `(remote tcp)` restore nothing; no denial is logged |

So the sentence of §3.5, "the OS layer does not close the webview's network", stands for every binary Zontan
writes today, and row 12 of §11 is not contradicted: the spike declared 11.0. The user decided (6) that the
declaration stays 26.0 in stage 4 (bar 1); declaring 27 so that the OS layer closes the page's network is a
research item for after the stage, because it changes every binary and every other linked-on-or-after behaviour.
The window runs of the first passes were made with the default declaration (logs in `runs-sdk27/`). Made again
with 26.0: the start, bridge, keys, close and page runs, the layer matrix without a window, and with a window the
control and the full set of layers. Not made again: the single layers with a window, the switches tried for the
link click, and the narrowing of the lookup names. With 26.0 plain and sandbox agree row for row (the count of
bare connections differs by one in two rows). The sx-sdk runs carried one more `file-read*` rule.

**Answers.**

- **(a)** WebKit takes the block without a signature and runs the completion on the main thread (20 of 20). The
  first compile of a start: 8.5 to 12.9 ms (5 plain starts), 8.5 to 12.2 ms (3 sandbox starts); 20 more compiles
  of the same source: median 0.50 to 0.62 ms; a lookup: median 0.05 to 0.06 ms. Under 50 ms, so the compile at
  every start stays. The program thread runs 77.9, 87.6, 88.0, 99.0, 103.4 ms after exec with WebKit and the
  compile, against 66.9, 72.2, 75.5, 89.9, 92.0 ms without WebKit. Footprint there 9.0 to 9.6 MB against 7.4 to
  7.6 MB; after 1 s 9.2 to 9.4 against 8.1 to 8.4 MB, and 11.7 to 11.9 MB under the profile.
- **(b)** The store's file is `~/Library/WebKit/<process name>/ContentRuleLists/ContentRuleList-<identifier>`, 142
  bytes for the one-rule list; it follows `CFFIXED_USER_HOME`, so the `rules` case of step 6 is automatic. Under
  the profile a compile answers `WKErrorDomain` 6 and a lookup 7, also for a list that exists. A list compiled
  before the profile works in every window opened after it.
- **(c)** below.
- **(d)** The selector is there and takes a nil handler. Six texts arrive equal (quotes, a newline, U+2028, an
  emoji, a NUL inside 3 units, 1 MB). 1,000 sends arrive in order: 37 ms plain, 98 ms sandbox. The first
  thread's time per send: first 0.017 ms, median 0.004 ms plain; 0.093 and 0.046 ms sandbox. A send before the
  page's script ran is harmless.
- **(e)** A string body is an `NSString`, a number and a boolean an `NSNumber`, an object an `NSDictionary`, an
  array an `NSArray`, null an `NSNull`; `postMessage(undefined)` gives a nil body. A lone surrogate arrives as 3
  units whose `UTF8String` is NULL, so the stub drops it as 16.1 says. The empty string has length 0; 1 MB
  arrives. A message from a subframe reaches the handler with `isMainFrame` 0.
- **(f)** `windowWillClose:` runs once per `close` and once per red button (20 rounds and the red button, both
  modes: 21); with zombies and scribble on, 3 rounds and the red button: no crash, so `autorelease` in it is
  safe. `leaks`: 14,592 bytes after round 2 and after round 20 plain; 16,240 and 16,320 under the profile (one
  block of 80 bytes more). Footprint 27.3 MB after round 2, 32.0 MB after round 20 (26.1 and 31.3 MB sandbox).
  WebKit processes: 6 before, 10 to 12 during.
- **(g)** The settings page (147,579 units) and the counter start behind the policy in standards mode
  (`CSS1Compat`) and mount; the counter's click works, both modes. Without a window on screen the click does
  nothing.
- **(h)** The origin is "null". The `localStorage` getter, the `sessionStorage` getter and `indexedDB.open` throw
  `SecurityError`; a cookie read or write is quiet and empty. The getter is what throws, so `storage()` needs no
  change.
- **(i)** The settings page: the first thread spends 117 to 125 ms in a cold open and 32 to 38 ms in a warm one
  (80 and 9 to 13 ms sandbox); the first message comes 217 to 225 ms after a cold open, 67 to 75 ms after a warm
  one (176 and 53 to 56 ms sandbox). Under 500 ms.
- **(j)** Without a main menu Cmd-A, C, V, X, Z and Cmd-W do nothing (the page sees the keydown only). With the
  hidden menu all of them work and Cmd-W closes the window (`windowWillClose:` once). Both modes. So the menu is
  built.
- **(k)** No open, load, send or close call ran the run loop (none of over 1,100 timed calls in the bridge,
  keys, close, page and reach runs).
- **(l)** Miniaturized and fully covered: `document.hidden` is true, a `setTimeout` fires at once, and the
  animation frame comes only when the window shows again (3.6 s and 3.1 s later, when the probe showed it). So
  the host schedules the frame with `setTimeout` while `document.hidden` (16.1).

**(c) Reach.** Without a window the page is hidden and `<video>` never loads, so the control with a window counts
for that row (w-pn plain, w-sn sandbox: every channel arrives on loopback, the Mac's address and the name,
except `WebTransport`, which is absent, `prefetch`, `window.open`, which is null, and `dns-prefetch`, which sends
its query only; a `_blank` click is a query and a bare connection even there). A name is a `.local` name
watched on the multicast group, so a query to the configured resolver was never observable; addresses are IPv4;
loads are http and ws. The layers one by one, without a window (`./run.sh matrix`, tags mp-* and ms-*; plain and
sandbox equal row for row except the external scheme):

| Layer alone | Stops | Lets through |
|---|---|---|
| navigation delegate | `<iframe src>`, form, `location`, `<meta refresh>`, the external scheme | every subresource tried; a link click and a `target=_blank` click are refused, yet the name's query and a TCP connection with no bytes leave |
| policy tag | every subresource tried, also from a script before the page's charset tag, after the tag is removed and after a looser tag is added; the form | `RTCPeerConnection`, `preconnect`, the `dns-prefetch` query, `location`, a link click (also to an address), `<meta refresh>`, the external scheme |
| rule list | every http load, `preconnect`, `dns-prefetch`, form, `location`, `<meta refresh>` | `RTCPeerConnection`, the click's query and bare connection, the external scheme |
| all three | all of the above | `RTCPeerConnection` in the page and in a frame without `src` (STUN and TURN, UDP and TCP, all three hosts); the click's query and bare connection (one per click case: name, `_blank` name, address, `_blank` address) |
| empty host set alone (declared 27.2, plain) | every http and ws load, the click's connection | `RTCPeerConnection`, the `dns-prefetch` query |

The single-layer rows are runs without a window, where `<video>` has no valid control; with a window and the
27.2 declaration, plain, the policy alone and the rule list alone stopped it (`runs-sdk27/` pp, pr), and with
26.0 the full set does (w-pm, w-sm). The external scheme was tried through `location` only, without a window.

The external scheme (`zt-s4-probe:` with a marker application, standing for `mailto:`) is launched plain with no
layer, with the policy alone and with the rule list alone; only the delegate stops it. Under the profile it is
never launched. Under the three layers the script of a `srcdoc` frame and the worker never run. The rule list
alone loads and runs the page's own document.

Two channels arrived with the three layers, so the user was asked (rule (c)):

- `RTCPeerConnection`: closed by the private `-[WKPreferences _setPeerConnectionEnabled:]` NO (decision 1); the
  constructor is then absent in the page and in the frame.
- The link click. Cause, read in WebKit's source (`HTMLAnchorElement::handleClick`): after the navigation is
  asked, the anchor preconnects to its target with no rule-list, policy or delegate check;
  `WebLoaderStrategy::preconnectTo` asks `Page::allowsLoadFromURL` first, which the allowed-hosts set feeds.
  `<meta http-equiv="x-dns-prefetch-control" content="off">` changes nothing; a public
  `WKWebsiteDataStore.proxyConfigurations` with a dead proxy stops names and not addresses (both tried with the
  27.2 declaration only). Closed by the private
  `-[WKWebViewConfiguration _setAllowedNetworkHosts:]` with an empty set (decision 5).

With the three layers and both switches the listener saw nothing outside the control connection over the main
page, form, `location`, click, `_blank` click, the two address clicks, `<meta refresh>` and `document.write`
(101 attempt lines a run): without a window plain and sandbox (h5-p, h5-s), with a window plain and sandbox
(w-pm, w-sm). The bridge of (d), (e), (h) and both pages of (g) work with the switches set.

The context menu, through Accessibility. A link has Open Link, Open Link in New Window, Download Linked File,
Copy Link, Share, Services; an image Open Image in New Window, Download Image, Share, Services; selected text
Look Up, Translate, Search with Google, Copy, Copy Link with Highlight, Share, Speech, Services. With the three
layers and both switches, "Download Linked File" and "Download Image" each send a GET that reaches the listener
(w-pa-menu plain, w-sx-menu sandbox; no file lands in `~/Downloads`); the two Open entries are refused. The
empty host set does not cover a download. Only these five entries were pressed: Look Up, Translate, Search
with Google, Share, the two Copy Link entries and Speech were listed and not pressed, and the menu of a text
field or of the page's background was not opened. A view subclass that empties the menu in `willOpenMenu:withEvent:`
(decision 2) leaves, plain, a menu of one entry, `Services`, and no menu under the profile, and nothing arrives
(w-pa, w-sx). So every entry of the menu is closed by this one layer, and each needs the user's hand.

What leaves the page without the network, control and all layers equal, plain and sandbox: `navigator.clipboard`
is absent; `execCommand('copy')` is false at load and true inside a click, and the pasteboard then holds the
page's text (kept, decision 4, also under the profile); a link with `download` and a blob is clicked and no file
appears; `navigator.share` is absent; `window.open` is null; `window.print()` returns with no dialog or sheet.

**Under the profile.**

- **Accessibility.** The page was invisible to Accessibility (the window showed one group and three buttons), so
  VoiceOver could not read it and no menu row could be driven. Cause: WebKit gives the web process a generic
  sandbox extension, `com.apple.webkit.mach-bootstrap`, with which that process's own profile lets it send
  bootstrap messages after launch (`com.apple.WebProcess.sb.in`), and the host's profile denied issuing it
  (`generic-issue-extension`). `(allow generic-issue-extension (extension-class
  "com.apple.webkit.mach-bootstrap"))` alone restores the page: a link, an image, a text field (ax-g5, w-sx;
  ax-g2 the rule without the class). The sandbox Apple gives App Store applications grants the same rule
  (`appsandbox-common.sb`). Probed for a path past the profile (`axrule/issue.c`, a deny-default program with the rule): it
  can issue this class and no other (another generic class, a mach and a file extension: NULL), and consuming its
  own token changes nothing (a loopback connect EPERM, four lookups refused, a file in the home directory
  EPERM, before and after). No path found; the token only means something to a process whose profile names the
  class, which is WebKit's web process. The user decided (8) to add the rule.
- **Typing floods stderr**: `+[NSXPCSharedListener endpointForReply:withListenerName:replyErrorCode:] ...
  'ClientCallsAuxiliary': Connection invalid`, about 13,000 lines a second (60,901 to 61,223 in a run of a dozen
  keys of the first pass). The cause is AppKit's AutoFill, not WebKit: `-[SPSafariPlatformSupport
  viewServiceDidTerminateWithError:]` sets its completion-list remote view up again, the request fails, the view
  invalidates, and it starts over (`runs/f3-base.sample`). WebKit's source never names `SafariPlatformSupport`;
  the caller is taken to be `NSAutoFillHeuristicController` (not in the sample: inferred from the gate in its code and
  the default's effect), which reads its switches with `_NSGetBoolAppConfig` (the default
  names were read from AppKit's code, `autofill/dis.sh`, and measured on 26.7.3). Keys runs under the profile
  with the extension rule only, the default set to NO on the command line (argument domain), `sample` running
  beside each of them (which may be why the base count is below the first pass's):

  | Tag | Default set to NO | Flood lines |
  |---|---|---|
  | f3-base | none | 23,755 |
  | f3-panel | `NSAutoFillPanelEnabled` | 24,440 |
  | f3-context | `_NSEnableTextInputContextBasedAutoFill` | 3 |
  | f3-insert | `_NSAutoFillOrSystemInsertMenuEnabled` | 3 |
  | f3-all | all three | 3 |

  The page's text field is seen by Accessibility in all five. So the flood stops with no lookup rule
  (decision 9). Before that, the two lookups of `com.apple.SafariPlatformSupport.Helper` and
  `com.apple.ViewBridgeAuxiliary` had been found to stop it, probed without a window for a path past the profile
  (`lookups/run.sh all`: none found, the audit incomplete) and accepted (decisions 3 and 7); they are not added.
- **The profile that ships** (the extension rule only, with the default above, both switches and the subclass),
  with a window: keys (f3-context), the emptied menu and the gesture rows (f4-empty: no menu, the listener
  quiet), and the main page, form, `location`, click, `_blank` click, the two address clicks, `<meta refresh>`,
  `document.write` and the anchor-prefetch case below (f4-nav, 104 attempt lines: nothing outside the control).
  The default with no added rule stops the flood and leaves the page invisible to Accessibility (f4-keys-none),
  so the extension rule is still needed. No single run had every part: the keys runs had no subclass, f4-empty
  and f4-nav no hidden menu; step 4's proof is the first with all of them.
- **stderr is no longer empty** for a sandboxed window program: 8 to 89 lines a run from WebKit and AppKit
  without typing in the first pass ("Could not create a 'com.apple.coreservices.launchservicesd' sandbox
  extension", a `hiservices` connection), 44 to 69 lines a run with the profile that ships. AppKit also prints
  `_NSEnableTextInputContextBasedAutoFill=NO` when it reads the override, so a plain window program is expected
  to have that line too (not run): no case of step 6 asserts an empty stderr.

**Decisions of the user** (1 to 8 on 2026-12-09, 9 to 13 on 2026-12-10):

1. WebRTC is turned off with the private `_setPeerConnectionEnabled:`.
2. The context menu is emptied by a view subclass.
3. The two lookup rules enter the profile only after a probe for a path past it; a path found: asked again.
   Replaced by 9.
4. The pasteboard write by `execCommand('copy')` inside the user's click is kept and written into
   [capabilities](../capabilities.md).
5. The link click's preconnect is closed with the private `_setAllowedNetworkHosts:` and an empty set (macOS 12
   and later). It is a fourth layer: WebKit refuses every http and ws load to any host.
6. The declared SDK stays 26.0 in stage 4.
7. The two lookups enter the profile although two paths that need a window were not probed; with them a
   sandboxed window may have AutoFill as a plain one may (not measured in either mode). Replaced by 9.
8. The extension rule for Accessibility enters the profile.
9. AutoFill is turned off with the private AppKit default `_NSEnableTextInputContextBasedAutoFill` NO in every
   program that reaches the window, plain and sandboxed, and the two lookup rules are not added.
10. `Services` stays in the plain window's menu and is written into [capabilities](../capabilities.md) as what a
    page reaches through the user's hands (16.5 point 10).
11. `open_window` is an `Err` below macOS 26.0; keys and the menu bar item keep 11.
12. The hidden `Edit` menu showed AppKit's own `AutoFill` item at step 4, so the menu gate
    `_NSAutoFillOrSystemInsertMenuEnabled` is set NO too, in the same argument domain. `NSAutoFillPanelEnabled`
    stays unset: it did not change the flood, and nothing measured asks for it.
13. The sandboxed `window` case of step 6 keeps its bar of 100 stderr lines; step 4 records the spread of three
    keys runs, and a run above 100 goes back to the user before step 6.

A private selector that is missing makes `open_window` an `Err`. The effect of both switches is measured on
macOS 26.7.3 only: that `_setAllowedNetworkHosts:` exists from macOS 12 was read, not run, hence decision 11.

**What rests on one mechanism** (each of the others lets it through): `RTCPeerConnection` on the private
WebRTC switch; the link click's query and connection on the private host set; the `dns-prefetch` query on the
rule list; an external scheme, plain, on the delegate; every entry of the context menu on the emptied menu; a
quiet stderr while typing, and in the plain window AutoFill's suggestions themselves (not measured), on the
private AutoFill default, whose loss no answer reports. A DNS prefetch of an anchor that is not clicked is no
row: the installed WebKit has none (follow-up, item 1). That was read for 7624.5.1.11.3 only; the same source
marks `_dnsPrefetchingEnabled` deprecated in macOS 26.0, so an older WebKit may well prefetch, and the empty
host set does not stop that query. The floor of decision 11 and the `prefetchon` case of step 6 hold this row.

**Changes to the plan**, binding for steps 1 to 7:

- 16.2: `desktop_window` answers 3 when either private selector is missing, and `open_window` maps it to
  `Err("this macOS lacks a switch the window needs")`; it answers 4 below macOS 26.0, before it makes any
  object, mapped to `Err("a window needs macOS 26 or later")`. The session gives neither. The version is read
  once at start, before the profile; a read that fails counts as below. 4 is checked first, then 3, 1 and 2.
  Below 26 the start is unchanged (WebKit loaded, list compiled). No verify host below 26 runs `desktop_real`,
  so answer 4 is untested.
- Step 2: the host schedules the frame with `setTimeout` while `document.hidden` (l).
- Step 4: the configuration sets `_setPeerConnectionEnabled:` NO and `_setAllowedNetworkHosts:` to an empty
  set, each after `respondsToSelector:`; the view is a subclass of `WKWebView` made at start whose
  `willOpenMenu:withEvent:` removes every item; the first `open_window` sets the hidden main menu with the
  standard edit actions and Close (j).
- 16.1: the delegate does not cover a link click's preconnect ("that covers links"); the configuration of "One
  window" gains the two switches and the view its subclass; 16.5 point 7 now has three answers the session never
  gives.
- Step 4: `seatbelt_desktop_profile` (`lib/std/sandbox.zt` 305) gains, beside the WebKit services it already
  names for every desktop program, only `(allow generic-issue-extension (extension-class
  "com.apple.webkit.mach-bootstrap"))`, and no lookup. Keys-only and menu programs get the rule too, as they get
  the WebKit services.
- Step 4: a program that reaches the window sets `_NSEnableTextInputContextBasedAutoFill` NO in the argument
  domain of `NSUserDefaults`, in the process (`setVolatileDomain:forName:` with `NSArgumentDomain`, keeping what
  the domain holds), on the first thread before the program thread starts, and writes no preference file. A
  registered default would lose to an argument in the program's launch agent. That call was not run (the probe
  used the command line), so step 4 proves it with keys runs under the profile, one of them started with
  `-_NSEnableTextInputContextBasedAutoFill YES`: each stays under 100 stderr lines.
- Step 4, same proof: the keys also go into `type=password`, `autocomplete=username` and
  `autocomplete=one-time-code` fields; a plain pair (default unset, then set) compares AppKit's stderr line and
  whether a `SafariPlatformSupport` helper starts; the items and key equivalents of the hidden `Edit` menu are
  listed after the first open. AppKit has two more gates (`NSAutoFillPanelEnabled` for the password and AutoFill
  panels, `_NSAutoFillOrSystemInsertMenuEnabled` read when a menu is made). Any of these showing AutoFill: ask
  the user about setting those too.
- Step 6: the `reach` case clicks links to a name and to an address, counts a TCP connection with no bytes as an
  arrival, and runs its control under the profile too (with SDK 26.0 the control arrives there); it has the
  `prefetchon` case (anchors never clicked, the meta `on`). The sandboxed `window` case types one key and fails
  above 100 stderr lines or on a denial naming `SafariPlatformSupport`. The `rules` case uses
  `CFFIXED_USER_HOME`.
- Step 7, [sandbox](../sandbox.md), §3.5 and §7 of this note and [web](web.md) (the policy and the delegate
  alone do not hold: WebRTC, `preconnect`, the `dns-prefetch` query and the click pass them): the table of the
  declared SDK; what each layer carries, with what rests on one mechanism and the declaration each row was
  measured with (delegate:
  navigations and external schemes; policy: subresources and the form; rule list: http loads, `preconnect`,
  `dns-prefetch`; empty host set: every http and ws load and the click's preconnect; the WebRTC switch:
  `RTCPeerConnection`; the emptied menu: the context menu's downloads, alone); the rule added to the profile
  with its probe; the AutoFill default; stderr under the profile. [capabilities](../capabilities.md): through the
  user's hands a page reaches the pasteboard (a copy inside a click) and, in the plain window, the `Services`
  menu, which can hand selected text or a link to any installed service, also one that opens an address (its
  entries were not probed), so §7's "cannot send what is typed anywhere" carries that exception there too. The
  AutoFill suggestions that follow typing are turned off by a private default, measured only as the end of the
  flood under the profile for a plain text field.
  `lib/doc/std.desktop.md`: a window needs macOS 26 and is tested on 26.7.3.

**Follow-up probe (run 2026-12-10).** Asked for by the review of this section. Declared 11.0/26.0, macOS 26.7.3,
installed WebKit 21624.5.1.11.3, its source read from tag `WebKit-7624.5.1.11.3` (`src/WebKit`);
`followup.sh`, summary `runs/followup.out`.

1. **No anchor prefetch, also with `<meta http-equiv="x-dns-prefetch-control" content="on">`.** The case
   `prefetchon` has a parsed anchor and a script-made one to names made for the run, never clicked, and a
   `<link rel=dns-prefetch>` as its control. No layer but the WebRTC switch, no window (pf-pn plain, pf-sn sandbox): only the link's
   name is asked. All layers and both switches (pf-pa, pf-sa) and with a window under the profile (f2-nav,
   f4-nav): nothing. The installed WebKit has no handling of that meta at all (no match in WebCore or WebKit);
   outside iOS the only caller of `prefetchDNS` is `LinkLoader` for `<link rel=dns-prefetch>`, through
   `FrameLoader::prefetchDNSIfNeeded`, which asks the content rule lists first. So the `off` of the first pass
   changed nothing either. One row of pf-sn's listener is another host of the LAN repeating pf-pn's question,
   not the probe.
2. **The three rules together** (the two lookups and the extension rule, both switches, the subclass): keys
   (f2-keys) 2 flood lines, the text field seen, Cmd-W closes; the emptied menu (f2-empty): no menu on a link,
   an image or selected text, so the lookups add no entry, the listener quiet, the gesture rows as before; with
   the menu not emptied (f2-menu) the two Download entries each send a GET; the ten cases of f2-nav (104 attempt
   lines): nothing outside the control. stderr 43 to 67 lines a run.
3. **The flood** is under "Under the profile". With the extension rule and one form (global name or service
   name) of each lookup, all four pairings are quiet (f3-xg, f3-gx, f3-xx, f3-gg), which no longer matters.
   `menu.allowsContextMenuPlugIns = NO` in `willOpenMenu:withEvent:` does not remove `Services`: plain the menu
   keeps its one entry (f3-plug-p), under the profile there is no menu (f3-plug-s).
4. The two questions for the user are decisions 10 and 11.

**Open.** Not tried: a file dropped into the page, `execCommand('paste')`, a `download` link with an http
address, `<input type=file>`, `<link rel=icon>`, `manifest` and `modulepreload`, the unpressed entries of the
context menu. The `Services` submenu's entries and a drag out of the page were not probed. The AutoFill default
was measured through the argument domain and under the profile only: a plain window with it was not run. The
download entries of the context menu rest on one layer. Removing `Services` was tried one way only; the public
`validRequestorForSendType:returnType:` answering nil in the subclass was not. Declaring SDK 27 (decision 6). A
message from a subframe is delivered like one from the page (the page's author wrote both).

**Cost.** The plan said about forty windows in six minutes. The runs took about 190 windows in 35 minutes with
the wrong declaration, and about 125 more in 10 minutes with the right one, in three hands-off spans; the follow-up
took one more span, 18 runs with 39 window opens in about 6 minutes.

**Review** of this section by a separate agent (read-only, the diff and the logs): the numbers and the layer
table held; acted on: claims narrowed to what was run (the declaration of each run, single layers without a
window, the entries pressed, the two lookup probes, macOS versions), the list of what rests on one mechanism, the
contradictions with 16.1, 16.5 and §3.5 named, and the follow-up probe above. The follow-up's results were
reviewed the same way: numbers and tags held but the cost line; acted on: how the default is set, how far
"AutoFill is off" reaches and what detects its loss, the anchor-prefetch claim's tie to decision 11, answer 4,
stderr of a plain program, and the `Services` exception to §7.

**Steps 1 and 2 (2026-12-10).**

- Bar 8 missed at step 1: every page module grew by exactly 86 B (counter 94,921 -> 95,007 B; gzip -9 26,642 ->
  26,649 B), the `.js` files equal. Cause: the wasm drop glue (`gen_drop`, `compiler/wasm_codegen.zt`) emits one
  arm per enum variant with a heap field, made or not, and `SendCommand` added one to the drop of `Command[M]`;
  the unmade-variant fold works on the IR only. The user chose to remove the cause: the fold now leaves its table
  in the IR program (`unmade_variants`) and the drop glue emits no arm for a variant of a closed enum that no
  function makes. Only optimized `--target web` builds fill the table, so native and plain wasm builds keep
  their bytes. Reviewed by a separate agent (no finding; a leak, not a double release, if the table were ever
  wrong, and the tag-test fold already trusts it).
- So bar 8 now reads "no module grows" instead of byte-identical: every page module is smaller than on main
  (`tests/web` and `bench/perf/web`, by 195 to 637 B: abort 82,356 -> 81,796, counter 94,921 -> 94,530, regex_filter
  298,057 -> 297,420, todo 136,892 -> 136,697; gzip -9 of the counter 26,642 -> 26,527 B), because pages that
  never make `FocusCommand` lose that arm too. Between step 1 and step 2 the modules differ only in the digits of
  `std.web` line numbers in the call-site table (the prefix constant moved into `std.web_dom`).
- Step 2: `web_send` is the fourteenth web import and the last; a page imports it only when it still calls it
  after the fold (compiler test in `compiler/zontan.zt`: the counter-like page has no `web_send`, a page that
  sends has it last). The host gives a `js:` window listener the event's string `detail` in a microtask and drops
  any other `detail`; `mount(element, handlers = {})` of the `.js` form hands a send to `handlers[name]` (own
  names only) in a microtask, the `.html` form to `window.webkit.messageHandlers[name]` when present, and resolves
  to `{ send(name, text) }`; a frame is scheduled with `setTimeout` while `document.hidden`. The engine host
  prints `send_js` and reads `message_js`; the browser harness reads `message_js` through `send` and prints every
  send from a table. `script_echo` equal natively, on the engine and in headless Chrome (all nine `tests/web`
  pages equal in both).
- The host: 351 -> 367 lines, brotli -q 11 3,551 -> 3,751 B (bars 600 lines and 5 KB).
- Review of step 2 (a separate agent): no fault in the import list or its indices (`web_send` last, added
  before any function), in `compiler/stdlib.zt` (regenerated copy equal) or in escaping (names are only property
  keys and event names). Four host faults, fixed in 36f6c929 and reviewed again (no blocking finding; its two small points
  fixed in f586f156):
  - A send of the first step ("ready") reached `handlers[name]` in a microtask before `await mount(...)` had
    given the site its page, so `shell: (t) => page.send(...)` threw. Sends to a table now wait for a
    `MessageChannel` task posted after `start` (not `setTimeout`: the harness runs timers on its own clock, and a
    hidden tab throttles them), keep their order, and reach the handler in a microtask after that, so a handler's
    throw reaches `window.onerror` as before. The limit: a site that waits for another task (a timer, a fetch,
    `Promise.all` with one) before it holds the page can still get a message first; it should hold the
    promise, not the page, or answer later.
  - `mount(element, null)` (or any non-undefined value) sent through `window.webkit.messageHandlers` like an
    `.html` page; the module form passes `handlers ?? {}` and the host takes the table route for anything but
    `undefined`.
  - The webkit route threw inside the import for an inherited name (`toString`, `constructor`), so the page
    aborted; it is `?.postMessage?.(value)` now.
  - A frame requested by `requestAnimationFrame` while shown stayed pending when the page hid before it ran, so
    no later frame was scheduled and an answer to `send_page` waited. `visibilitychange` to hidden requests the
    pending frame again by `setTimeout`; whichever callback comes first runs it, the other finds nothing pending.
  - Left: the browser harness prints a send in the handler, after lines it prints at once (`request`, `go`,
    `title`), while the engine prints in command order, so a step with `send_js` beside a fetch would differ
    between the two (no test has one). Headless Chrome never hides the page, has no webkit table and no handler
    that answers, so those three branches are checked by reading only. The `visibilitychange` listener stays on
    `document` after the element goes, as `web_listen`'s window listeners already do.
- The host after the fixes: 380 lines, brotli -q 11 3,866 B (bars 600 lines and 5 KB). All nine `tests/web` pages
  and the `.js` page equal on the engine and in headless Chrome.
- Bar 1 against 76890aba (`zt-byte-identity`, golden programs included, three targets): 1,475 of 1,506
  byte-identical. 25 fail to build on both sides with the same message (test files without `main`, library
  shapes, platform-only capability tests). The other six are the two programs that import `std.web`:
  capabilities `web_gate` and leak `web_page_leak` on each target (Linux +160 to +480 B; macOS +16 KiB, one more
  `__TEXT` page for the same growth).
- Verify on 36f6c929: Ubuntu x86-64 (second box) ok: stage2 == stage3, golden 820/0 native and `--no-opt`, wasm
  486/0, fuzz 5 x 200 with no mismatch. Docker arm64 ok: stage2 == stage3, golden 1,125/0 native and `--no-opt`,
  wasm 486/0, fuzz 5 x 200 with no mismatch. f586f156 changes two lines of the host's JavaScript only; on it the
  nine `tests/web` pages and the `.js` page equal on the engine and in headless Chrome, and `compiler/web_page.zt`
  4/0. Not run: `--mac` verify (its web browser kind needs the user's yes), the window and tap runs.

**Step 3 (2026-12-10).**

- `desktop_window`, `desktop_page` and `desktop_close` are declared and answer 0; a real build's `open_window`
  answers `Ok` and shows nothing until step 4. `open_window` refuses a size of 0 or less and drops NUL from the
  title before it branches; the size message moved out of `std.desktop_session`, whose `open_session_window` now
  only prints, so the session's lines are unchanged except a title with a NUL, which now prints without it (no
  test has one). The document is the policy tag of 16.1 followed by the page unchanged; the request packs the
  title, a NUL and the document. Answers 1 to 4 map to the errors of 16.2 and 16.6; any other answer reads as 2.
  Kind 8 gives `PageMessage` with the held text whose length is at 16; kind 9 gives `WindowClosed`.
- Tests: `std.desktop` 20/0 (the document equals the whole policy string written out in the test, followed by
  the page, also for a page that starts with a script; the packing; each answer; a kind-9 record), the session
  4/0, the `tests/desktop` golden 10/10 on the session, compiler `desktop.zt` 4/0 and `zontan.zt` 14/0 (a macOS
  lowering of `open_window`, `send_page` and `close_window` reaches the three intrinsics, a session lowering
  none). A macOS build of a window program links no WebKit yet.
- Review (a separate agent): no correctness fault. Acted on: the
  policy test compared only the start of the string, so a typo after `default-src` passed; it now pins the whole
  string (bd0c7405; changing `form-action` in the constant fails it). Carried to later steps: the numbers 8 and 9
  are pinned only on the library side (step 4's layout test pins both sides); `lib/doc/std.desktop.md` still says
  `open_window` is an `Err` (step 7; the branch does not merge before); `held_text` builds a list per byte, to be
  measured with the 1 MB and 1,000-text checks of step 5; a NUL in the page stays in the packed text, so step 4
  reads the document with its length, not as a C string.
- Bar 1 against 76890aba (`zt-byte-identity` with the golden programs, against main 87e59b81, which differs from
  76890aba in docs only): 1,473 of 1,506 byte-identical. 25 fail to build on both sides with the same message
  (after path normalization). The other eight import `std.web` or `std.desktop`: `web_gate` and `web_page_leak`
  on each target as at step 2, and on macOS `desktop_keys` (+48 B) and `kernel_mac_desktop` (same size).
- Verify on 44f09d2f: Docker arm64 ok (stage2 == stage3, golden 1,125/0 native and `--no-opt`, wasm 486/0, fuzz
  5 x 200 with no mismatch). Ubuntu x86-64 (second box; .140 was down) ok (stage2 == stage3, golden 820/0 native and `--no-opt`, wasm
  486/0, fuzz 5 x 200 with no mismatch). bd0c7405 changes a test of `std.desktop` only; on it `std.desktop`
  20/0. Not run: `--mac` verify, the window and tap runs.

**Step 4 (2026-12-10).**

- A program that reaches `desktop_window` imports Foundation and WebKit and gets the window; any other desktop
  program links neither (a compiler test now builds a keys-only and a window program for macOS and looks for
  `WebKit.framework`; making it expect WebKit in the keys-only program fails it). At start, on the first thread:
  the macOS version (26.0 or later, else every `open_window` answers 4), the two AutoFill defaults of decisions
  9 and 12 set NO in the argument domain, the view subclass that empties its menu, and the rule list compiled
  with a global block; the program thread starts once, from the completion or from a 2 s one-shot timer,
  whichever comes first. The claim is `ldaxr`/`stlxr`, and the list is stored with `stlr`, so the two may run on
  different threads. A list that never arrived answers 1, and the page is never loaded without it.
- `open_window`: answer 4, then an open window answers `Ok` (title and page unchanged), then 3 (a missing
  private selector), 1, the hidden menu once (Close, Undo, Redo, Cut, Copy, Paste, Select All), the window
  (non-persistent store, fraud warning off, WebRTC off, an empty host set, the rule list, the navigation delegate
  that allows only the first main-frame load of the current view), the document read with its length, 2 when
  the window or view is not made. `windowWillClose:` queues `WindowClosed` (or marks it stale when the ring is
  full, as `FrontApp` does) and lets both go; a fresh open clears a stale close of the window before it.
  `desktop_page` still answers 0 and no message handler is registered (step 5).
- The profile gains `(allow generic-issue-extension (extension-class "com.apple.webkit.mach-bootstrap"))` for
  every desktop program, as 16.6 says; the sandbox test pins it.
- Proof by hand (the user's yes, harness outside the repo): `rounds` plain and sandboxed (open, a second open
  while open, `close_window`, open again, the red button) each `WindowClosed` once and exit 0 in 7 s. `keys` into
  a plain, a `username`, a `password` and a `one-time-code` field, Cmd-A/C/V/X/Z and Cmd-W, sandboxed and plain,
  each with and without `-_NSEnableTextInputContextBasedAutoFill YES` on the command line: the four values as
  typed, Cmd-W closes, no flood (at most one line), no denial naming `SafariPlatformSupport`. With the first
  default alone the hidden menu also listed `Close All`, `AutoFill`, `Start Dictation` and `Emoji & Symbols`
  (AppKit adds them); with the menu gate `AutoFill` is gone, the rest stay. stderr of the sandboxed keys runs:
  96, 96, 98, 98 lines (bar 100); 80 of them are `dataFromGeneratingCandidatesForSelectedRange` errors, absent
  from the sandboxed `rounds` run that types nothing (17 lines), so step 6's one key is expected far below the bar (not run yet). Plain: 2
  lines, both naming the two defaults. A `SafariPlatformSupport` helper seen by `pgrep` was the system's own,
  the same before and after: no finding either way.
- Tests: compiler `desktop.zt` 7/0 (bss layout with the block and descriptor at their ABI offsets, request,
  answer and record numbers, the reach rule, the menu actions) and `zontan.zt` 15/0, `std.desktop` 21/0 (the
  answers and record kinds now pinned as numbers on the library side too, so both sides are pinned; step 3's
  note said step 4's layout test did that, which was only the compiler's side), `std.sandbox` 16/0,
  `std.desktop_session` 4/0, the `tests/desktop` golden 10/10.
- Review (a separate agent): no serious fault. Acted on: the
  start claim was a plain load and store (now exclusive, above); a stale close survived a fresh open and would
  have read as the new window closing (now cleared); the number and block tests pinned too little, and the
  keys-only link rested on a manual `otool` check (tests above). Carried to step 7's docs: a rule compile longer
  than 2 s makes the first `open_window` answer 1 for the whole run (under the profile the late write is
  presumably refused); a second `open_window` while one is open answers `Ok` and keeps the first title and page.
- Bar 1 on cb3ef49a against main 87e59b81 (76890aba in docs only), golden programs included: 1,473 of 1,506
  byte-identical, the same list as step 3 (and as before the review fixes): 25 fail to build on both sides,
  `web_gate` and `web_page_leak` on each target, and on macOS `desktop_keys` (+48 B) and `kernel_mac_desktop`
  (same size).
- Verify on cb3ef49a: Docker arm64 ok (stage2 == stage3, golden 1,125/0 native and `--no-opt`, wasm 486/0, fuzz
  5 x 200 with no mismatch). Ubuntu x86-64 (second box; .140 was down) ok (stage2 == stage3, golden 820/0 native
  and `--no-opt`, wasm 486/0, fuzz 5 x 200 with no mismatch). Not run: `--mac` verify, the tap runs.

**Step 5 (2026-12-10).**

- The handler is the page's script message handler under `shell`, added to the configuration's content controller
  at each open. Its `userContentController:didReceiveScriptMessage:` stub runs in its own autorelease pool and drops
  (counted) a message when no view is open, when the message's web view is not the one in the view word, when the
  ring already holds 8 records, when the body is nil or not an `NSString`, when `UTF8String` is NULL, when
  `strlen` is above 1 MiB (added after the review below), or when `malloc` fails; otherwise it copies `strlen` bytes, stores the pointer in the side array (16 words in bss, after
  the descriptor and before the ring, one per ring slot) and queues kind 8 with the length at 16. `desktop_next`
  moves the slot's pointer into the held-text pair (freeing a held text nobody claimed) and zeroes the slot before
  it stores the head. `desktop_page` is request 5 in a window program: `callAsyncJavaScript` with the fixed body of
  16.1, the text as the `NSString` argument `text` (made with its length, so a NUL inside goes through), the page
  world, no frame and no completion handler; without a view it does nothing. A program that never reaches
  `desktop_window` keeps the answer 0 for `desktop_page`.
- `held_text` builds a list per byte: measured outside a window at about 5 ms for 1 MB and 20 to 50 us for 1 KB,
  so it stays.
- Proof by hand (the user's yes; `~/.cache/zontan-native/desktop-s4-step5`: `echo_proof.zt`, `echo.html`,
  `run.sh`), plain and built with `--sandbox --allow-desktop`, one window each, no keys:

  | | plain | sandbox |
  |---|---|---|
  | "ready" after the open | 198 ms | 224 ms |
  | 1,000 lock-step echoes, every tenth one of eight texts (quotes, CR LF, U+2028/2029, an emoji and a combining mark, a NUL inside, the empty string, `</script>`, `\u0000 ${x}`) | 1,000 equal (the NUL text compared up to its NUL), 154 ms | 1,000 equal, 94 ms |
  | `send_page` on the program thread, median / max | 29 / 230 us | 26 / 444 us |
  | 1 MB to the page and back, equal | 3.2 ms | 3.5 ms |
  | 1,000 sent by the page in one loop | 1,000 arrived, in order | 999 arrived, in order (one dropped at the ring) |
  | after the burst an echo, then `close_window` | echo, `WindowClosed` | echo, `WindowClosed` |

  stderr 1 line plain, 7 sandboxed; exit 0 both.
- Tests: compiler `desktop.zt` 7/0 (layout with the side array), `zontan.zt` 15/0, `std.desktop` 21/0.
- Review (a separate agent, clean-room prompt) of 09dad020..9992cff4: nothing serious; registers across
  the objc and C calls, the single producer (every producer on the first thread, nothing between `ring_used_into`
  and `publish_record` spins the run loop), slot reuse, retain/release, the handler's ownership (a new
  configuration at each open, no cycle) and the note text checked and found right. Acted on: no size cap on a
  page message, so a page could hold memory without bound and, with `held_text` at about 5 ms per MB, queue
  enough bytes ahead of a key record to pass its 50 ms verdict. Fixed in 5f04898c: a message above 1 MiB
  (1,048,576 bytes) is dropped, counted, before `malloc`; eight at the cap cost about 42 ms. Left, for step 7's
  docs: (1) a `Str` that `CFStringCreateWithBytes` refuses reaches the page as `""` (whether a `Str` can hold
  invalid UTF-8 there is unchecked); (2) a close found with 15 or more records queued keeps `WindowClosed` only
  in the stale word, which the next `open_window` clears, so an unread message of the old page can read as the
  new page's (rare; kind-8 records carry no window identity); (3) the drop count is never read, as in steps 1-4.
- Proof by hand again on 5f04898c (the user's yes), plain and sandbox, with a cap case: 1,048,576 bytes echo
  equal, 1,048,577 bytes dropped and the next message ("after cap") arrives; every other row as in the table
  above, the sandbox burst 1,000/1,000 this time. Denials as before (WebKit's own).
- Bar 1 on 9992cff4 and again on 5f04898c against main 87e59b81, golden programs included: 1,473 of 1,506
  byte-identical, the same list and sizes as step 4 (`desktop_keys` +48 B, no growth from the side array).
- Verify on 5f04898c: Docker arm64 ok (stage2 == stage3, golden 1,125/0 native and `--no-opt`, wasm 486/0, fuzz
  5 x 200 with no mismatch). Ubuntu x86-64 (second box; .140 was down) ok (stage2 == stage3, golden 820/0
  native and `--no-opt`, wasm 486/0, fuzz 5 x 200 with no mismatch). Not run: `--mac` verify. Tests on
  5f04898c: compiler `desktop.zt` 7/0, `zontan.zt` 15/0, `std.desktop` 21/0.

**Step 6 (2026-12-10).**

The real cases of 16.3 item 6, in `tests/desktop_real/`, run by `run.sh` (Aqua block per build, plain and
`--sandbox --allow-desktop`). Decided while building:

- Hosts. The `reach` case watches loopback and the Mac's LAN address (first `inet` not 127.x from `ifconfig`;
  none: SKIP), TCP and UDP. `.local` names are not watched: `std.net` has no multicast membership, and adding it
  is outside the stage. The DNS half of a prefetch or a preconnect is therefore not seen here; that claim rests on
  step 0's probe above.
- `listener.zt` (in Zontan, as the repo's tools): args `<port-file> <log-file> <limit-millis>`. TCP
  `listen("0.0.0.0", 0)` served by `serve` (8 workers) in a task: the first bytes within 2 s give a line
  `tcp <host:port> <first line>`, `bare` when none come, `bin <n>` when they are not text; a request line gets a
  tiny body by suffix (png, js, css, event stream, else html). UDP is bound on the same port number as TCP, so a
  WebTransport (QUIC) attempt to the page's port shows as a `udp` line; the port file holds both numbers. Lines
  are written with `append_file`, one call per line (see the `eprint` finding below).
- `reach.html`, from the probe's page, hosts `lo` and `lan` only. Cases: `main` (every subresource channel, a
  worker, an `srcdoc` frame, a bare frame, `window.open`, ping, the policy tag removed and loosened, a fetch
  before the charset tag), `form`, `location`, `click`, `blank`, `clicklan`, `blanklan`, `refresh` (the program
  adds the meta refresh tag), `write`, `prefetchon` (the program adds the prefetch-control meta `on` and a static
  anchor; only a TCP preconnect would be observable). Dropped, each covered elsewhere: `scheme` (needs a
  registered marker application), the context menu and a user gesture (need Accessibility on page content; step 0
  and the hand step). The program prepends `<script>window.ZT={run,kase,lan,port,udp}</script>` to the page.
  The page sends the lines of one task as one message, joined by newlines (a microtask flush, so a navigation
  cannot lose them), and the program splits them: see the ring finding below.
- `window_cases.zt`, the page on stdin up to a line `zt-page-end`, modes `reach`, `window`, `rules`, `costs`
  (the planned separate `reach_cases.zt` became a mode). `reach`: per case one `open_window`, messages until
  `done <case>` (main 10 s, others 4 s), then 2 s more, each printed as `page <case> <line>`, `close_window`,
  `WindowClosed` within 5 s.
- Pass rule, `reach_check.zt window`: every expected attempt (main: each channel on both hosts, plus `worker`,
  `srcdoc` and `bare` posted by the main page, the bare frame's own `bare-fetch` and `bare-rtc` on both hosts;
  `write-fetch` on both hosts in `write`; each navigation case its attempts), `done` for each case; every attempt on a
  channel with a failure signal (fetch, xhr, websocket, eventsource, element `onerror`, font face, worker, rtc,
  webtransport, window-open, the frames' fetch and rtc, the worker's import) has only signals starting with err,
  error, threw, absent or null; any `open`, `no WindowClosed` or thrown case is a miss; the listener's log holds
  exactly one line, the control request `run.sh` itself makes to the LAN address after the cases.
- Chrome control (`chrome_control`, headless Chrome as `tests/web/browser/browser.sh`, `ZONTAN_CHROME`, SKIP
  without it): the same page with `control: true`, served by `tests/web/browser/serve.zt`, no policy; every
  network channel must reach the listener on both hosts (paths per channel, `rtc` as a UDP line below 1,200
  bytes, `webtransport` as one of at least 1,200). Measured once, Chrome does not send two, listed in the checker
  with the reason: `preconnect` (the preconnected socket carries a later request, so no bare connection shows)
  and `window-open` (the popup blocker answers null without a gesture). Everything else arrives. What the control
  does not show: it runs only `main` (the navigation cases and `dns-prefetch` have no control); the three rtc
  channels (`rtc`, `srcdoc-rtc`, `bare-rtc`) share one check, a small datagram from the host; and Chrome is
  another engine, so for channels with no failure signal (`ping`, `css-url`, `font-css`, `beacon`'s send) it shows
  the page's code is right, not that WebKit would send them without the window's layers. The window case's own
  backstop is the listener: any line but the control one is a miss.
- Scripts in the window: the bare frame and the written page run (their fetches signal `err`), the worker does
  not (`error`), and the `srcdoc` frame's script does not run in either build, so its `srcdoc-fetch` and
  `srcdoc-rtc` are not required there (Chrome runs them).
- `window`: `window.html` echoes on `js:shell`. Sequence: open `Ok`, "ready", program to page to program echoes
  of quotes, a newline, U+2028/2029, an emoji, a NUL inside (compared up to the NUL) and 1 MB; `mirror` (the page
  sends the six texts itself and compares the echoes, `mirrored 6/6`); a second `open_window` while open answers
  `Ok` and the page still echoes; `close_window` gives `WindowClosed`; open again, "ready"; `red.js` types `a`
  into the autofocused input through System Events (frontmost guard) and the page posts `typed a`; `red.js`
  presses the window's `AXCloseButton`, `WindowClosed`. Sandboxed: `log stream` with `sender == "Sandbox"`
  beside it, started and its `Filtering` header seen before the program starts (a verdict); at most 100 other
  stderr lines and no denial naming `SafariPlatformSupport` (decision 13).
- `rules`: `env CFFIXED_USER_HOME=<a directory mode 555>`; the first `open_window` must answer
  `Err("the window's load rules did not compile")`.
- `costs`: a generated page of 139,048 bytes (151,000 / 50 = 3,020 filler paragraphs, each 46 bytes, not the 50 assumed; the 16.4 page is about 151 KB), open to
  "ready" cold then warm, `send_page` median of 1,000, then open/"ready"/close/`WindowClosed` rounds with
  `footprint` and `leaks` read at 20 and 200; verdicts: both opens reached "ready" and both closes gave `WindowClosed`, no failed round, leaked bytes at 200
  equal those at 20.
- `window_keys.zt`, the two tap cases, through `run_case` with a program variable (`tested`; the old cases keep
  `under_test`): `page_during_key` opens a counting page before `watch_keys`, then per key `send_page` then
  `replace_key` (200 keys, gap 10 ms; pass: 200 replaced, none refused, the page counted 200, slowest answer under
  50 ms, observer 200 x "ạ"); `open_during_key` answers the first key with a cold `open_window` then
  `replace_key`, the second with `replace_key` only (pass: observer `ạạ` or `aạ`, `keys 2`).

Results on the Mac (the user's yes, 2026-12-10; macOS 26), first the window cases alone and
then `sh tests/desktop_real/run.sh` whole, taps included: **44 PASS, no FAIL, exit 0**.

| | plain | sandbox |
|---|---|---|
| window sequence, script `typed`, `pressed` | pass | pass |
| stderr lines / sandbox denials (window case) | - | 28 / 106 to 109 (WebKit's own; none `SafariPlatformSupport`) |
| rules | `Err` as expected | `Err` as expected |
| reach, 10 cases | ok, listener: the control line only | ok, listener: the control line only |
| page bytes | 139,048 | 139,048 |
| open to "ready", cold / warm | 181 to 183 / 71 to 74 ms | 167 to 172 / 48 to 51 ms |
| `send_page` median of 1,000 | 23 to 25 us | 22 to 23 us |
| failed rounds, 1-20 / 21-200 | 0 / 0 | 0 / 0 |
| leaked bytes at 20 and at 200 | 14,336 = 14,336; 9,600 = 9,600 | 16,032 = 16,032; 15,920 = 15,920 |
| footprint at 20 / 200 | 34.5 / 35.8 MB; 36.0 / 36.5 MB | 33.9 / 35.9 MB; 34.8 / 36.4 MB |
| binary size `window_cases` | 277,417 B | 396,633 B |

Chrome control: pass (every channel on both hosts but the two listed). Taps: `page_during_key` keys 200, refused
0, page 200, slowest 0 ms (whole milliseconds); `open_during_key` first open `Ok`, both keys replaced, `keys 2`. The old cases
(main_only, front, menu, short, rounds, loopback, order, no_lock, split, during_key 500 keys slowest 24 ms,
late_request) pass as before.

The 44 PASS were on e41b1b57. Re-run on e3e09dbd (the review fixes; the user's yes, 2026-12-10) of the cases
the fixes touched, `reach` plain and sandbox, `window` sandbox, `costs` plain and sandbox: all pass, no FAIL.
Window sandbox: 28 stderr lines, 112 denials. Costs plain / sandbox: open cold 199 / 168 ms, warm 74 / 52 ms,
`send_page` median 23 / 21 us, no failed round, leaked bytes at 20 and 200 14,336 = 14,336 / 15,872 = 15,872,
footprint at 20 / 200 35.2 / 37.1 MB and 34.3 / 35.4 MB.

Findings:

- Ring drop, found by the first run: under the sandbox the page's `main` case sent a burst of lines in one task
  and the program missed nine of them (attempt and signal of beacon on `lan`, of webtransport on both hosts, of
  rtc on `lo`, the attempt of rtc on `lan`), so `reach
  sandboxed` failed with "no attempt". The page ring holds 8 records and drops the rest, counted (step 5); the
  sandboxed program drains it more slowly. Not a hole: a dropped message never reaches anything. Fixed in the
  harness (one message per task); the drop count is still never read (step 5, left for step 7's docs), and a page
  that bursts must expect loss: step 7 writes that into the guide.
- `eprint` writes the text and the newline with two `write_str` calls (`compiler/rt.zt` `emit_eprint`), so lines
  printed by concurrent tasks interleave (seen in the listener's first version: `tcp ... bin 28tcp ... bin 28`).
  Outside the stage; the listener uses `append_file`. It is gap row 26 of [goals](../goals.md#gap-list-ordered).
- Review (a separate agent, clean-room prompt) of 799a67a8..e801d50b. Acted on: the listener closed each
  connection although `serve` closes it after the handler (docs/concurrency.md), so a reused fd number could
  shut another thread's socket or log file (fixed; 60 concurrent requests all logged); the sandbox-denial check
  could pass before `log stream` attached (now waits for its header, a verdict); the frames' and the written
  page's own attempts were not required (now are, see the pass rule; `srcdoc` stated above); `costs` did not
  check its opens and closes (verdict added); the control `curl` followed proxy variables (`--noproxy`); an
  unreachable `preconnect` branch in the checker removed; the note's claim about the Chrome control narrowed
  (above). Left: an Accessibility `skip` turns the whole window case into SKIP (the 13 echo facts unchecked
  then); the page's `metas N` count is printed, not compared; WebKit's stderr can glue onto a page line (can
  give a false FAIL, not hide a miss); a failed listener start leaves the listener and `log stream` running.

**Step 7 (2026-12-10).** abf78837: the window and the page bridge in `lib/doc/std.desktop.md`, `std.web`, SPEC,
[capabilities](../capabilities.md), [sandbox](../sandbox.md), [web](web.md) and [goals](../goals.md);
`compiler/stdlib.zt` regenerated by `tools/embed.zt`. Review (a separate agent, clean-room prompt): eight points, all
acted on in 26e41935 (a `.js` mount never uses the webview handler, keys during an open are held and answerable, the
late rule list, the measured scope of each layer, `js` bounds only what goes out). Not done: a window example in
`lib/doc/std.desktop.md`.

**Step 8 (2026-12-10).**

- Stage review (a separate agent, clean-room prompt) of `76890aba..26e41935` without `compiler/stdlib.zt`: nothing
  serious. Acted on in 003b7aa1: no test loaded a compiled `std.web` page in the real window (now `window_cases page`
  and `page_case` in `run.sh`: `tests/web/script_echo.zt --target web`, open `Ok`, the first `ready`, `echo one`,
  `echo two words 😀`, closed by the program, plain and sandboxed); `macos_binary_holds` in `compiler/zontan.zt`
  returned false on a build error instead of failing (now asserts the error code is 0); the program-to-page NUL was
  not measured (`window.html` answers `length?<text>`, verdict `nul to the page length 12`);
  `lib/doc/std.desktop.md` names a stale `WindowClosed` read after a reopen.
- Hand step with the user looking, plain from the terminal: the window comes to the front with its title, `Count`
  works, the field takes typing (the Vietnamese IME included) and paste, it follows light and dark mode, the red
  button closes it and it opens again. **The sandboxed window showed an empty page**: the title bar over a dark
  background while the page ran (it posted `ready` and echoed). Every earlier sandboxed check was by script, so no
  one had looked. Bisected by rebuilding with added rules and capturing only the program's window: the profile denied
  `iokit-open-user-client` for `IOSurfaceRootUserClient`; allowing exactly that class makes the page show, the GPU's
  `AGXDeviceUserClient` alone does not. The user approved that one rule (2026-12-10), c9cab97a, with a check that
  would have caught it: `tests/desktop_real/drawn.js` captures the program's window and the window case requires
  the page's color (SKIP without Screen Recording for the terminal).
- Review of c9cab97a (a separate agent, clean-room prompt). Measured by the reviewer with a C probe under
  `sandbox-exec` on macOS 26.7.3: with the rule, native code under the profile can look up another process's surface
  by id and read it when the surface is global; a surface that is not global stays out of reach; writing was not
  tried; ids can be scanned; two programs under the profile can share memory. Acted on in 1b80a822: the rule is in
  `seatbelt_window_profile` only, applied by a new runtime root `window_policy_start` that the compiler picks when the
  program reaches `open_window` (`policy_builtin` in `compiler/zontan.zt`, `desktop_policy_root` in
  `compiler/desktop.zt`). One shared start function with a `window: Bool` kept both profiles in every desktop
  binary (reachability is static), so the two roots apply their profile apart. The tests look for the rule's
  literal `iokit-open-user-client`: a compiler test (of the sandboxed desktop programs only one that opens a window holds it), a
  `std.sandbox` test, and the desktop profile test asserts no `iokit`. Also in 1b80a822: the page's color is a
  100vh block with a gradient after the input, so the window's own background cannot pass for it; `drawn.js` runs
  after `red.js type` has brought the window to the front; the drawn verdict is printed before an Accessibility
  skip; the capture is written to a file, not into the failure dump; [sandbox](../sandbox.md) §3.3 and §3.6 state the rule and what it
  opens.
- Negative run (the user's yes): the sandboxed window case with the rule taken out (not committed):
  `FAIL window sandboxed drawn: expected [drawn], got [not drawn, center 255 255 255]`, every other window verdict
  PASS, 44 stderr lines, 108 denials.
- `sh tests/desktop_real/run.sh` on 1b80a822 (the user's yes): **51 PASS, 0 FAIL, 0 SKIP**, 3:10 min.

| | plain | sandbox |
|---|---|---|
| page bytes | 139,048 | 139,048 |
| open to "ready", cold / warm | 172 / 70 ms | 172 / 50 ms |
| `send_page` median of 1,000 | 20 us | 20 us |
| leaked bytes at 20 and at 200 | 14,336 = 14,336 | 15,872 = 15,872 |
| footprint at 20 / 200 | 37.4 / 38.8 MB | 36.7 / 38.2 MB |
| window case stderr lines / denials | - | 28 / 107 |
| binary size `window_cases` | 294,105 B | 413,417 B |

  Other sizes: `shell_cases` 210,425 / 346,201 B, `under_test` 226,889 B. `during_key` 500 keys, 0 refused, slowest
  22 ms; `page_during_key` 200 / 0 / page 200, slowest 0 ms; `open_during_key` ok; rounds: `set_status` median
  549 us, `front_app` 40 us, leaked bytes flat at 14,256.
- Hand step again on 1b80a822, the user looking, all right: sandboxed from the terminal (the page shows, `Count`,
  Vietnamese IME typing, paste, light and dark, the red button closes, it reopens, the red button ends it); the
  sandboxed program as a launch agent (the same; its log: 8 counts, 42 typed lines, closed, opened, closed, end);
  the plain launch agent (the red-button part that the first agent run missed, and typing).
- Bars. 1 met: `zt-byte-identity` (golden included) 76890aba against 26e41935 and again against 1b80a822: 1,473 of
  1,506 identical both times; 25 programs fail to build on both sides with identical output; 8 differ by design
  (macOS `desktop_keys` 192,425 -> 192,473 B, `kernel_mac_desktop` same size, `web_gate` and `web_page_leak` on the
  three targets). 3 met: `top -stats idlew` over 30 s, the menu program 0 -> 0, a program that reaches the window
  and never opens it 0 -> 1 (one wake-up at about 7 s, then none), context switches at the same pace (about 1.5/s);
  a window open and idle: idlew flat at 14 (all during the open), about 2.4 context switches/s. 5 missed, 1.0111x
  (114.00 G against 112.76 G instructions, median of 5 interleaved), accepted by the user: the new compiler on the
  base source takes 112.75 G (1.000x) and the base compiler on the new source 114.0 G, so the whole growth is the
  about 1,180 more source lines of `compiler/` at 26e41935 (`compiler/desktop.zt` +861, the window lowering; 226 of
  embedded text in `compiler/stdlib.zt`). Measured on 26e41935; re-measured on d1b1fc3f by the third review below:
  112.67 G against 113.96 G, 1.0114x, the same accepted miss. 7: the hand-step window program
  226,153 B, sandboxed 362,025 B; keys-only `desktop_keys` +48 B; the menu program `tests/desktop/menu.zt`
  209,513 -> 209,497 B; after 1b80a822 the sandboxed menu binary holds no `iokit-open-user-client`.
- Review of 1b80a822 (a separate agent, clean-room prompt): nothing serious. It built about 30 probe programs and
  searched each binary for the rule: present for `open_window` called directly, through a function value, a lambda, a
  task, a user library, a branch never taken, with `--no-opt` and with `--allow-run`; absent for menu-only,
  `open_shell`-only, `send_page`/`close_window`-only, `open_window` imported but never called, keys-only with
  `--allow-run`, `--session` builds and a plain `--sandbox` program. With a C probe under the three profile shapes:
  the base and desktop shapes refuse `IOServiceOpen` on `IOSurfaceRoot` and `IOSurfaceCreate`, the window shape
  allows both, also through `/bin/sh`; a nested `sandbox_init` fails with `EPERM`. Acted on in a9c35125: a run
  child needs no native code (the developer directory's `python3`, started by its path, with a `ctypes` script opened the client under the window shape),
  the profile follows the process tree (a window program started by a sandboxed menu program has no surface client,
  a program without a window started by a window program has one) and `zontan effects` cannot tell the two profiles
  apart: written into [sandbox](../sandbox.md) §3.6 and [capabilities](../capabilities.md) (`--allow-desktop`, run
  children); `sandbox.md`'s first desktop paragraph names the window profile; `seatbelt_window_profile` and its two
  constants moved above the tests of `lib/std/sandbox.zt`, because their place mid-file shifted the line
  numbers of abort sites below it, so every build with a policy differed from main by a few digits (a plain
  `--sandbox --allow-read=. --allow-net` hello is now byte-identical to 76890aba's on the three targets; bar 1's
  harness builds no policy programs, so it had not seen this); `run.sh` copies the window captures to a kept
  directory on a failure instead of losing them with the work directory.
- Verify of 1b80a822. The `lib` move after it makes every build with a policy differ from 1b80a822's by the abort
  sites' line digits (85 to 87 bytes for the sandboxed desktop cases), so the sandboxed desktop binaries of the final
  tree were not run by `desktop_real`; builds without a policy are unchanged, and policy builds of programs without a
  desktop function equal the merge base's again:
  Ubuntu x86-64 (.140) ok (stage2 == stage3, golden 820/0 native and `--no-opt`, wasm 486/0, fuzz 5 x 200 no
  mismatch); Docker arm64 ok (golden 1,125/0 both, wasm 486/0, fuzz 5 x 200 no mismatch); `--mac` ok (the user's yes:
  golden 1,135/0, `--no-opt` 1,125/0, wasm 486/0, `desktop_real` 51 PASS in 191 s; window sandboxed 28 stderr lines,
  105 denials; costs plain cold 176 / warm 68 ms, sandboxed 175 / 50 ms, `send_page` median 20 / 19 us, leaked bytes
  14,256 and 14,752 flat from 20 to 200 rounds). x86-64 golden only, as agreed. After a9c35125: `std.sandbox` 17/0,
  `std.desktop` 21/0, compiler 16/0, `tests/golden.sh` alone (macOS, without the TLS fixture and the browser)
  1,124/0; Ubuntu x86-64 verify of d1b1fc3f ok (golden 820/0 both, wasm 486/0, fuzz 5 x 200 no mismatch).
- Third review (a separate agent, clean-room prompt) of a9c35125 and d1b1fc3f: nothing serious. Measured: lines 1 to
  477 of `lib/std/sandbox.zt` equal the merge base's but the one changed in place; a hello under four policies and
  none, and 45 `tests/capabilities` programs without a desktop function under a full policy, byte-identical to
  76890aba on the three targets; the embed matches `lib/`; the sizes above rebuilt. Acted on in the next commit:
  a sentence of sandbox §3.6 that said the opposite of what it meant (a memory-safety hole would have a route to
  IOKit), the interpreter named by its path (the `/usr/bin/python3` shim is unsupported under the run system set),
  "reaches" for the profile pick, `zontan effects` excepted where the docs say it shows what is enforced, the
  capabilities sentence split into measured and inferred, the sandboxed hand program's size, bar 5's commit and the
  source-growth split, this paragraph's verify scope, and `run.sh` making a kept directory only when a capture
  exists. Left: a hard `exit 1` before the end of `run.sh` (a build failure, no `ready`, no listener) still loses the
  captures.
- After the merge (branch webkit-rules, the user's yes of 2026-12-10): the three WebKit service lookups and the
  `mach-bootstrap` extension moved from `seatbelt_desktop_profile` into `seatbelt_window_profile`, so keys-only and
  menu programs, which never load WebKit, no longer carry them; a compiler test requires the keys-only binary to hold
  none of the moved rule text and the window binary all of it. Lines 1 to 477 of `lib/std/sandbox.zt` keep their
  count: a hello under `--sandbox --allow-read=. --allow-net` is byte-identical to 9c47a5c9 on the three targets;
  bar 1 has 1,481 of 1,506 builds byte-identical, the other 25 fail to build on both sides. `run.sh` 51 PASS, menu,
  shell and window sandboxed included (`drawn`, `typed a`); the sandboxed window prints 28 stderr lines with 107
  sandbox denials; `window_cases` sandboxed 413,657 B (+240), `shell_cases` sandboxed 329,673 B (-16,528). Whether a
  `run` child could have started WebKit's networking process through the old rules was never tested; the route is
  now closed by the profile for programs without a window, not measured. A separate review (large tier, clean-room prompt)
  found nothing serious; it compiled the old and new window profiles with `sandbox-exec` (both load, they differ only
  in the split `mach-lookup` form) and matched the embed against `lib/`. Acted on: the compiler test also requires
  the desktop services in the keys-only binary (it could pass with no profile at all) and builds each program once;
  sandbox §3.6 and capabilities name the route that stays open for a window program's `run` children.
- Left: a window program's `run` children (`--allow-run`) inherit WebKit's lookups, so a child that loads WebKit
  could reach the network without `--allow-net` (argued, not tested). A window program started as a run child of a
  sandboxed program has none of the window's rules; whether `open_window` fails or shows a blank page was not run. Without Accessibility the drawn check runs with nothing confirming the window is in front (a false FAIL is
  possible, not a false pass). No real case checks that a sandboxed menu program is refused the surface client (two
  unit tests guard the split). `sandbox_init` on a macOS older than 26.7.3 might not know `iokit-open-user-client`
  (only window programs carry it, and `open_window` is an `Err` below 26.0; unverified). From the stage review: a
  page flooding messages loads the first thread that serves the key tap (unmeasured); `open_window` has no upper
  size bound (the AppKit raise unproven). The stderr count of a sandboxed window in a long typing run was measured
  only while the page was blank.

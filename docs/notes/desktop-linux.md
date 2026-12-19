# Desktop on Linux: an IBus front for the input method first, the `std.desktop` backend on a trigger

Status: APPROVED 2026-12-09 by the user: all nine points of §6 as written, point 6 included (the wrong letter is
accepted in both places). Proposed 2026-12-08, revised 2026-12-09 after five reviews and a short sixth pass (§10). The
fourth review changed the typing rule of §3.1 again (what a `Reset` and a selection do, how a field moves to the
preedit form); the fifth corrected the facts about inline completion and added two counts to that rule; the sixth
pass changed no rule and found a second place where a letter goes wrong. Two such places are left that the rule
does not remove (§6 point 6). Stage B0 (§7) is done 2026-12-10: `zontan-dbus` in its own repository, after three
reviews, local and not published. The spike of B1 (§4) held 2026-12-10 on linux-arm64 and linux-x86-64 (ZTKey
branch `linux-b1`). B1 then wrote the engine and `tools/linux_check.zt`, whose container cases of §3.3 passed
40 of 40 on 2026-12-10, `xterm` exempt (it never joined XIM) and Firefox not run; `gnome-shell --headless` held
the same day with keys from Mutter's own injection (both records after the §3.3 table). Folding the Shell cases into
`tools/linux_check.zt` and the test machine were next; both are done. The test-machine half ran on 2026-12-10 and
2026-12-11 (§2.1, "Test machine"): every case of the B1 row came out as read in source except two. The location
entry through the IBus module gave an edit not made instead of the wrong letter (§6 point 6), and the XIM bridge broke
the preedit form, losing words; the user chose on 2026-12-11 to turn the rules off in XIM clients (§3.1, §6 point
4; ZTKey 55a94b1). The first focus after a login was not checked (the user skipped it; B2 has it). B1 is done; B2 is
next. The bus lookup of §3.1 was taken out of this note and of
ZTKey's `ibus.zt` on 2026-12-10: it had been written from IBus's source ([sources](../sources.md) §4.2). B1 wrote it again from
black-box runs the same day (§3.1, "Finding the bus"); those runs found that Debian 12's daemon cannot be reached,
which is open for the user (§6 point 9).
The user asked on 2026-12-08 whether the Vietnamese input method (ZTKey, [desktop-shell](desktop-shell.md) §4) can
reach Linux, then asked for both routes to be tried. Both typed `vieetj nam` as `việt nam`: route B (an IBus engine)
in a container, route A (an evdev grab with uinput output) in a container and then on a real GNOME desktop. §2 gives
what was measured and what was only read.

Why a note: [desktop-shell](desktop-shell.md) §3.9 listed Linux as "a request and a design: the window has no system
webview there". This is that design. It decides three things:

1. **Route B first, outside the repository.** ZTKey gets a second front, an IBus engine in Zontan, which shares the
   pure part of the program (`decide.zt`, `settings.zt`, `vi_input/`) with the macOS front. Its D-Bus code becomes a
   library, `zontan-dbus`, in its own repository. No compiler change.
2. **Route A is not built now.** It would be the Linux backend of `std.desktop` (the same sixteen names, keys from
   evdev, text through uinput). Its open problems and its trigger are §3.4.
3. **Fcitx5 is not served by route B** (§3.5).

Every design point was decided for agents; the reason follows the pick. §6 lists what is expensive to reverse.

## Decisions at a glance

| Question | Decision |
|---|---|
| First route | an IBus engine: the way Linux input methods work (ibus-unikey, ibus-bamboo, fcitx5-unikey, fcitx5-lotus are all framework engines), no root for keys, and it sits after the compositor, so it should also get keys injected there (§2.2 fact 5; not tested) |
| Where it lives | `engine.zt` (the engine) and `ibus.zt` (its starter) in the ZTKey repository beside `ime.zt`; `engine.zt` and `ime.zt` both call `decide.handle` |
| The shared part | `decide.zt` imports only types from `std.desktop`; a Linux build of such a program is accepted (§2.1) |
| D-Bus | library `zontan-dbus` in its own repository, pure Zontan over `connect_unix`; ZTKey pins a copy as it pins `vi_input/` |
| Erasing typed letters | in GTK 3 and GTK 4 through the IBus module, in Qt's IBus plugin, and in the context of GNOME Shell 49 and later (every Wayland client that reports its text; of those GTK was traced as holding): `DeleteSurroundingText` then `CommitText`, sent only when that text shows the word as typed; no underline. Everywhere else (terminals, Chromium on X11, GNOME Shell older than 49, clients not traced), and in a field that shows its text late or not at all or changes it with no key, from then until focus leaves it: the word is a preedit, underlined until it ends. XIM clients get no rules: the bridge lets the key that ends a word overtake the word (§2.1). Never a forwarded key. A wrong letter is known, from source and from B1's runs, in two places, both a GTK 4 field that completes inline, such as the location entry of an Open dialog: under the Shell when the completion follows an edit of the engine, and through the IBus module when the completed text ends with the letters just typed (§3.1, §6 point 6) |
| The verdict | the reply to `ProcessKeyEvent`; no verdict time of our own. A stalled engine holds each key for the daemon's 15 s, and GNOME Shell then drops it; the way out is switching the input source (§3.1) |
| Names and layout | component and bus name `org.freedesktop.IBus.ZTKey`, engine name `ztkey`, `<layout>us</layout>`: the desktop switches the keyboard to the US layout while ZTKey is the input source, so the rules get Latin letters whatever the user's other sources are (§3.1) |
| Key codes | route B needs two constants: `decide.zt` reads only `DELETE_CODE` 51 and `FORWARD_DELETE_CODE` 117, and the front gives BackSpace and Delete those codes. What `code` means on Linux for every `std.desktop` program is route A's question (§3.4) |
| Menu bar title and menu | IBus engine properties, shown by the desktop's input source indicator: the title and the three method rows; no `Settings...`, `Quit` or autocomplete row |
| Front application | the client name IBus gives at focus, `""` when there is none. GNOME on Wayland gives one name for all, so the mode is not remembered per application there (§6 point 4) |
| Settings | `settings.txt` in a data directory the component's command line names, read again at focus in when it changed; one Linux-only line, `form auto` or `form preedit`; no window on Linux |
| Password fields | an input purpose of password or PIN, or the private or sensitive hint, turns the rules off for that field |
| Effects of the Linux front | two programs: a starter with `env, fs, process, io` that sees no key, and the engine with `net, fs, io, env` under a policy of one socket and one directory, as B1's spike showed (§4) |
| Install | root once, for the component file; the programs and data stay in the user's home |
| Route A | not built; trigger in §3.4; its first stage is a spike that settles the keymap form (dead keys first) |
| Fcitx5 | not served: its engines are in-process libraries, and a C++ or Lua shim breaks "100% Zontan" |
| Compiler | unchanged by route B; this note changes one row of desktop-shell §3.9 |

## 1. What Linux offers

There is no system-wide event tap. Four places can see and change keys:

| # | Where | How | Verdict |
|---|---|---|---|
| A | Below the compositor | grab the keyboard's event device (`EVIOCGRAB`), read every key, type through a uinput device | works on every compositor and on X11; needs rights to `/dev/input` and `/dev/uinput`; blind to input injected inside the compositor; letters need keymap slots (§2.2). Kept as the `std.desktop` backend, on a trigger |
| B | An input method framework (IBus, Fcitx5) | an engine gets each key of the focused field before the application and answers handled or not; it commits text and deletes around the caret | chosen first, IBus only |
| C | Wayland input-method protocols (`zwp_input_method_v2`, `zwp_virtual_keyboard_v1`) | a client of the compositor | wlroots compositors only; GNOME does not offer them to clients, and the frameworks above already hold the seat's input method where they run |
| D | X11 (XRecord, XTest, a keyboard grab) | an X client | X11 sessions only, and X11 lets any client do it; not pursued |

## 2. Facts

### 2.1 Measured

Containers (Colima VM, linux-arm64 builds of the spike programs, 2026-12-08):

- **B in a container.** An IBus engine in Zontan (363 lines with 4 tests, D-Bus over `connect_unix`, EXTERNAL
  authentication, `Hello`, `RequestName`, answers `Factory.CreateEngine`, answers `ProcessKeyEvent` with a boolean,
  erases with the `DeleteSurroundingText` signal and types with `CommitText`, the IBusText value serialized by hand)
  typed `vieetj nam` as `việt nam` into a GTK3 entry under Xvfb, openbox and ibus-daemon (Ubuntu 26.04). The component
  file sat in `/usr/share/ibus/component`, and a shell wrapper read the bus address with `ibus address`.
- **A in a container.** A tap in Python (Zontan has no `ioctl`) with the rules in a Zontan program over a pipe typed
  the same into a GTK3 entry on cage (wlroots, headless plus libinput backends). Verdict wait median 0.24 ms, max
  0.43 ms, 10 keys. Letters came from a custom xkb layout with ê and ệ only.
- **The rules run on Linux.** On the Linux test machine (x86-64) a cross-built compiler ran ZTKey's 85 unit tests and
  16 `--session` cases, all passing. A real build of `ime.zt` for Linux is E0305 by design.
- **The shared part builds for Linux.** A program that imports `ShellEvent`, `KeyEvent`, `KeyKind`, `KeyStroke`,
  `MenuEntry` and `MenuItem` from `std.desktop`, builds values of them and matches on them, built for `linux-x86-64`
  without E0305 (main f694841e, 2026-12-08): the gate (`compiler/desktop_gate.zt`) fires only when a function of
  `desktop.zt` reaches the program, which types alone never do. So `decide.zt` serves both fronts unchanged.

Test machine (B1, 2026-12-10 and 2026-12-11; Ubuntu 26.04.1, GNOME Shell 50.1, IBus 1.5.34-rc2, Wayland, Fcitx5
switched off for the runs; ZTKey `linux-b1` with the engine's trace switch on, so every call in and message out was on
stderr; black box):

- **Install and start.** With the component file in `/usr/share/ibus/component/` (the installer's quoted `<exec>`)
  ZTKey showed in Settings under Vietnamese after a login, with no `ibus write-cache`: the daemon started at login
  read the directory. The starter found `ibus` on `PATH`, linked `bus` to the socket under `~/.cache/ibus`, and
  started the engine with the Shell version argument 50.
- **The daemon starts the component with stdin, stdout and stderr on `/dev/null`.** Every line the engine writes,
  demotions included, is lost on a real install; the runs used a wrapper that sent stderr to a file. B3 decides where
  the lines go (§7).
- **Focus and client names.** After `ibus restart` the first focus was a plain `FocusIn` (no name), then
  `FocusInId(..., "fake")`. Names seen: `gnome-shell` (every Wayland application under the Shell), `fake`,
  `gtk4-im:<program>` and `gtk3-im:<program>` (Wayland and Xwayland), `QIBusInputContext`, `xim`. The first focus
  after a login was not checked.
- **Capabilities and views.** Under the Shell a GTK field gave 41 (preedit, focus, surrounding text); Ptyxis gave 9
  and the terminal purpose 10 and sent no view, so its first word took the preedit form, as §3.1 says. A Qt program
  on Wayland gave 9 for its first word and 41 after the first commit, with hints 69. The IBus modules of GTK 3 and
  GTK 4 and Qt's IBus plugin gave 41 from the start; `xim` gave 9.
- **The top bar and the menu.** The top bar showed the `InputMode` symbol (`V`, `E`), and the menu held the grey
  `ZTKey` row and the three rows Telex, VNI and English, as §3.1 says.
- **Under a preedit** (Ptyxis, `vieetj` typed slowly) Shell 50 draws an underline (whether from the engine's attribute or its own default was not told apart).
- **Layout.** With the input sources ZTKey and French, keycodes 16 and 30 typed `qa` while ZTKey was the source:
  GNOME applies the component's `us` layout.
- **Inline completion, the cases of §7 row B1.** The plain GTK 4 entry was a `Gtk.EntryCompletion` with
  `inline-completion` in a PyGObject program (no stock program with one was found); the dialogs were
  `Gtk.FileChooserDialog` with `GDK_DEBUG=no-portals`. Under the Shell: `taa` where `tailieu` exists gave `taa`, the
  field moved to the preedit form at the second `a` (location entry and plain entry); `aas` where `ân.doc` exists,
  and where the only match is `ân`, gave `âấ` in both entries; in a Save dialog's name field `taa` gave `tâ`, the
  field empty at open (no prefix inserted). Through the IBus module (`GTK_IM_MODULE=ibus`) with `area1` and `area2`,
  `aa` gave `aâ` in the plain entry, as read; in the location entry it gave `aa`: the completion sent a `Reset` with
  no view after it, so the second `a` started a new word (an edit not made, not a wrong letter), and `aas` with
  `ân.doc` there gave `âs`. With `area1` only, `as` gave `as` in both entries; the engine logs only demotions, so
  whether the refusal was counted is not known.
- **Qt 6.10.2 on Wayland**: `aas aas` in one focus gave `ấ` in the preedit form for the first word (capabilities 9),
  then `âs` and the preedit form for the second, as §3.1 says. Through Qt's IBus plugin: `ấ ấ` in the erase form.
- **GTK 3** under the Shell, through the IBus module, and on Xwayland through the module: `tiếng việt`.
- **XIM** (an Xwayland GTK 3 program with `GTK_IM_MODULE=xim`, client `xim`, capabilities 9, the preedit form): `tieengs
  vieetj` then Return gave ` tiếng` in three runs of three. The space, passed after the commit of `tiếng` was sent,
  reached the field before it, and the commit sent at Return was lost (Return acted first). Pauses of 1.5 s between
  keys changed nothing. So the order of commit and passed key that §3.1 relies on does not hold through the XIM
  bridge; XIM clients take the off form since 2026-12-11.
- **Clicks, by hand in a GTK 4 entry under the Shell.** A word, a double click on it, then `sang` gave `sang` (the
  double click came as a `Reset` and a view with cursor 1 and anchor 1, no selection reported). `tieengs`, a click
  inside it, then ` vieetj` gave `ti việtếng`: the old word untouched.

### 2.2 Route A on a real desktop

The Linux test machine: Ubuntu, GNOME Shell and mutter 50.1 on Wayland, libxkbcommon 1.13.1, xkb-data 2.46, Fcitx5
5.1.19 with the `lotus` addon (inactive during the test), keyd. The user was at the machine and granted two temporary
ACLs (`/dev/uinput` read-write, keyd's virtual keyboard read); they go at reboot. 2026-12-08.

1. **Synthetic keys.** A uinput output device typed Telex `vieetj nam` as `việt nam` into a GTK4 `Gtk.Entry` running
   with `GTK_IM_MODULE=fcitx`, as the user's applications run. Verdict wait median 0.06 ms.
2. **Hand typing.** A USB keyboard → keyd → `keyd virtual keyboard` (grabbed by the tap) → the rules → uinput output
   → GNOME gave `việt nam`. 13 presses, all through the rules; verdict wait median 0.32 ms, max 0.77 ms. The tap
   grabbed only while the test entry had focus.
3. **Letters without root and without changing the layout.** A user-only xkb option: `~/.config/xkb/rules/evdev`
   holds `! include %S/evdev` plus `! option = symbols` / `ztkey:letters = +ztkey(letters)`, and
   `~/.config/xkb/symbols/ztkey` puts one-level Unicode keysyms on `<FK13>`..`<FK22>` (evdev codes 183 to 192 = X
   keycodes 191 to 200; an X keycode is the evdev code plus 8).
   Normal keys keep their meaning. Mutter's libxkbcommon reads `~/.config/xkb`: the keymap a Wayland client receives
   was dumped before typing and held the letters.
4. **A GNOME Shell 50.1 bug.** `KeyboardManager.reapply()` calls `this._doApply(this._current)` with an object, not
   an id, so a change of `xkb-options` never applies while the session runs. Work-around: change `sources` for real
   (two entries, then one); dconf drops a write of an identical value. Not reported upstream (an outward step, the
   user's call).
5. **Input injected inside the compositor is invisible.** Deskflow (how the user types on that machine from the Mac)
   injects keys through libei inside mutter: the tap grabbed the keyd device for 30 s and read 0 presses while the raw
   text reached the application. The same is expected, not tested, for GNOME Remote Desktop, other portal or libei
   injectors and on-screen keyboards. An input method framework sits after the compositor and should see them; not
   tested.
6. **Remappers and loops.** keyd grabs every keyboard except its own and `-1234:5678` (the id of fcitx5-lotus's
   `Lotus-Uinput-Server`). The probe's output used 1234:5678, so keyd skipped it; any other id would be grabbed by keyd
   and come back through its virtual keyboard, which the tap holds: a loop.
7. **Spare key codes.** Only `<FK13>`..`<FK24>` (12) are safe. `<MDSW>`, `<ALT>`, `<META>`, `<SUPR>`, `<HYPR>`
   (X keycodes 203 to 207) and `<LVL3>` (X keycode 92) are virtual modifier keys. 134 precomposed letters (67 in each
   case) do not fit; §3.4
   picks the form to try.
8. GNOME focuses a new window started from ssh at once (`focus-new-windows` is `smart`).
9. Not tested: Xwayland, Qt, Electron, Firefox, terminals; Fcitx5 active with lotus at the same time; uppercase.

### 2.3 Read, not run

Read in upstream source, nothing run. Seven passes: the first review (2026-12-08), a reading for the revision
(2026-12-09: ibus main 1f1966ab, newest tag 1.5.35; gnome-shell and mutter main at 51.1 with the 46.0 to 50.0 tags
compared; GTK main and gtk-3-24; ibus-bamboo 49e03d7; ibus-unikey ede78c3) and the second review (2026-12-09: ibus
d7b1e6c with tags 1.5.26 to 1.5.29, gnome-shell 56ae3e2, mutter fda760c, GTK b3b7e398 and gtk-3-24 11ba24a1, qtbase
91a3d8b3, chromium cb0cdbc4, firefox 79ef9b8f, vte f9e261a9, kitty, foot, alacritty, wezterm) and the third review
(2026-12-09: the same clones, plus the IBus daemon and client files at each tag from 1.5.26 to 1.5.32) and the
fourth review (2026-12-09: the same, plus GTK's `gtkentrycompletion.c` and `gtkfilechooserentry.c`) and the fifth
review (2026-12-09: the same, plus GTK's `gtkeventcontrollerkey.c`, Qt's `qwidget.cpp` and Firefox's content-side
input code) and the sixth pass (2026-12-09: the same, plus Qt's `qlineedit.cpp` and `qwidgettextcontrol.cpp`).
"Checked in" names the stage that runs it.

These readings were done in the note's own sessions and its reviews, not in a reader session of [sources](../sources.md)
§4; §4.2 there records them and the user's decision of 2026-12-10. Every row below is a hypothesis about behaviour until
a run confirms it. Code may rely on a row; the stage in its "Checked in" column confirms the row in a run before that
stage merges. A row with no stage there ("not used", "not run", and the tables without that column) stays read in
source, not confirmed: an accepted risk. No step order or structure of the code read goes into ZTKey or `zontan-dbus`,
and no name or value of it beyond those the IBus D-Bus interface puts on the wire.

**IBus and its GTK client** (`client/gtk2/ibusimcontext.c`, which also builds for GTK 4)

| Fact | Source | Checked in |
|---|---|---|
| `state` of `ProcessKeyEvent` is the modifier set before the event | mutter `meta-seat-impl.c`, the X11 rule | B1 |
| The content type is a property `ContentType (uu)` written through `Properties.Set` (since 1.5.4); `FocusInId` is sent only to an engine whose property `FocusId` reads true (since 1.5.27) | `src/ibusengine.c`, `bus/engineproxy.c` | B1 |
| `SetCursorLocation` is sent on every caret change, so after each inserted letter | `gtkentry.c` `gtk_entry_recompute`, `bus/engineproxy.c` | B1 |
| GTK 3 calls the daemon without waiting (the default); GTK 4 waits for the reply (the default since 1.5.29), and the daemon then hands the engine's signals to the client in order with the reply. GTK 4 with 1.5.27 and 1.5.28 (Debian 12) uses the client's mode 2, a nested main loop that handles the engine's signals before the reply, so the order should hold (inferred). GTK 4 with 1.5.26 waits for the reply with no such hand-over: a passed key lands before a commit sent with it (inferred) | `_process_key_event`, `bus_input_context_make_post_process_key_event` | B1 |
| GTK 3: a key answered `false` is put at the end of the GDK event queue; `CommitText` and `DeleteSurroundingText` are applied when their signal is dispatched; `ForwardKeyEvent` is queued like a passed key. Nothing orders the queue against the signals: a commit sent with a later key can be applied while an earlier passed key still waits in the queue (it rests on GLib dispatching every ready source in one turn while GDK handles one event; GLib's source was not read) | `_process_key_event_done`, `_ibus_context_commit_text_cb`, `_ibus_context_forward_key_event_cb` | B1, B2 |
| GTK 4: a forwarded key that types nothing (BackSpace) has no path to the widget | `_ibus_context_forward_key_event_cb`, GTK `gtkimcontext.c` | not used |
| The client sends `SetSurroundingText` only after the engine's `RequireSurroundingText` (cleared at enable and disable); it asks the widget before every `ProcessKeyEvent` and after every commit of the engine's (the GTK 3 client also after its own commit of a passed key). A widget that cannot answer loses the capability bit, and a delete sent to it does nothing, silently | `_request_surrounding_text`, `_ibus_warn_no_support_surrounding_text` | B1 |
| The daemon forwards a `SetSurroundingText` to the engine only when text, cursor or anchor differ from the last one it forwarded. That memory starts as empty text at 0 and is not cleared at focus changes (1.5.26 to main). The client's own test compares pointers and always sends | `bus_engine_proxy_set_surrounding_text`, `bus_engine_proxy_init` | B1 |
| The engine gets the client's keyval. The daemon replaces it with a lookup of the keycode in the engine's keymap only while its `use_sys_layout` is false, and that is set true at start and never changed (1.5.26 to 1.5.32, main). The setting `use-system-keyboard-layout` is read only by IBus's own panel: with it false (the default) and on X11, the panel switches the keyboard to the engine's `<layout>` | `bus/ibusimpl.c`, `bus_engine_proxy_process_key_event`, `ui/gtk3/panel.vala` | B1 |
| `Enable` is sent only to an engine that was disabled: with one input source, once per session | `bus_engine_proxy_enable` | B1 |
| `Destroy` is a method of `org.freedesktop.IBus.Service`. The daemon reads `FocusId` as a plain boolean, reads `ActiveSurroundingText` (since 1.5.28), and calls `GetAll` while it creates the proxy. It does not wait for `FocusId`, and it keeps the answer per engine name: from 1.5.27 to 1.5.31 the first focus of the first engine object after the daemon starts is a plain `FocusIn`; 1.5.32 sends `FocusInId` again when the read returns, and not when the read fails | `src/ibusservice.c`, `bus/engineproxy.c` at each tag | B1 |
| The component's `<exec>` is split into arguments by shell quoting rules (`g_shell_parse_argv`) and started without a shell | `bus/component.c` | B1 |
| At focus in the daemon sends `FocusInId`, `Enable`, `SetCapabilities`, `SetCursorLocation`, then the content type; `SetCapabilities` only when the value differs from the last one it sent this engine | `bus_input_context_focus_in`, `bus_engine_proxy_set_capabilities` | B1 |
| The GTK 3 client sends `Reset` at every press of mouse button 1 (that handler is not built for GTK 4), and both clients send it whenever the widget resets its input method. The client commits a preedit in commit mode itself at focus out and, in GTK 3, at a press of button 1; at any other reset only when it waits for replies (GTK 4), not in the GTK 3 default | `ibus_im_context_button_press_event_cb`, `ibus_im_context_reset`, `ibus_im_context_focus_out` | B1 |
| The client reports a selection only for a `GtkTextView`. For `GtkEntry` (GTK 3) and `GtkText` (GTK 4) the anchor it sends is the cursor, also when GTK 4 hands it one: a word selected in an entry looks like a caret at the selection's cursor end | `get_selection_anchor_point`, `ibus_im_context_set_surrounding_with_selection` | B1 |
| GTK deletes surrounding text relative to its own cursor, and a commit first replaces the selection. With the cursor at the later end of a selection, a delete before the cursor removes selected text | GTK `gtktext.c` `gtk_text_delete_surrounding_cb`, `gtk_text_enter_text` | B1 |
| GTK 4 inline completion (`GtkEntryCompletion` with `inline-completion` set) inserts the completion from an idle and selects it with the cursor at its end. In the file chooser it is on in the location entry of an Open or Select-folder dialog once the folder has loaded, and off in a Save dialog's name field (there one prefix is inserted, once, when a folder finishes loading while the entry has focus, and it is selected as a completion is). On Wayland the text is sent at every commit, the widget's own commit of a typed key included, after a delete of surrounding text, and when the widget resets its input method. A typed key leaves such a reset pending, and it runs when the completion sets its selection, before the selection is set: the compositor gets the text with the completion in it and cursor and anchor still behind the typed letters, and no view of the selection. An input-method commit clears the pending reset and no key event follows it, so a completion that follows a commit sends nothing. Through the IBus module the pending reset reaches the engine as a `Reset`, and the next view shows the cursor after the completion. When that view is asked differs. The GTK 3 client asks one right after the widget's own commit of a passed key, so before the completion, and the next before the next key. The GTK 4 client in its waiting mode (the default since 1.5.29; the modes of 1.5.27 and 1.5.28 were not read for this) asks none after that commit, only at the next key event, press or release; the completion's idle has a higher priority than that event, so the first view of a typed letter already has the cursor behind the completion (the order inferred). GTK 3's file chooser entry, GTK 3 on Wayland with completion, Nautilus's own entries and the portal's dialog were not read | GTK `gtkentrycompletion.c`, `gtkfilechooserentry.c` `update_inline_completion` and `finished_loading_cb`, `gtktext.c` `gtk_text_set_selection_bounds` and `gtk_text_enter_text`, `gtkeventcontrollerkey.c`, `gtkimcontextwayland.c` `gtk_im_context_wayland_reset`, `gtk_im_context_wayland_commit` and `text_input_delete_surrounding_text_apply`; ibus `ibusimcontext.c` `ibus_im_context_filter_keypress` and `ibus_im_context_commit_event` | B1, B2 |
| The GTK 4 client of IBus 1.5.29 drops a `HidePreeditText` that the daemon hands over with the reply; 1.5.30 reads it. `UpdatePreeditText` is read by both | `ibusinputcontext.c` at each tag | B1 |
| The input purpose terminal is 10 (since 1.5.24) | `src/ibustypes.h` | B1 |
| IBus's own Wayland client (Plasma, wlroots compositors) is named `wayland` and sets the surrounding-text bit; nothing else of it was traced | `client/wayland/ibuswaylandim.c` | not run |
| The preedit is drawn with the attributes its text holds and with no others | `_ibus_context_update_preedit_text_cb` | B1 |
| Releases always reach the engine, also of keys whose press it handled | `ibus_im_context_filter_keypress` | B1 |
| GTK 3 `GtkEntry` resets the input method after BackSpace, arrow keys, Return, Escape and a click that moves the caret; GTK 4 `GtkText` after every click too | `gtkentry.c`, `gtktext.c` | B1 |
| The daemon waits 15 s for an engine's reply (`--timeout`), the client 16 s; no back-off after a first timeout. The GTK client then passes the key to the application; GNOME Shell has already reported it handled and only logs the error, so the key is lost | `bus/global.c`, `bus/engineproxy.c`, `_process_key_event_done`, gnome-shell `inputMethod.js` `vfunc_filter_key_event` | B2 |
| `IBUS_COMPONENT_PATH` replaces the default directory, and no per-user directory is compiled in | `src/ibusregistry.c` | B1 |
| Engines announced with `RegisterComponent` are not in the list GNOME reads | `bus/ibusimpl.c`, gnome-shell `js/misc/ibusManager.js` | B1 |
| Client names: `gtk3-im:<program>`, `gtk4-im:<program>`, `xim`, `QIBusInputContext` (every Qt program the same) | `ibusimcontext.c`, `client/x11/main.c`, Qt `qibusplatforminputcontext.cpp` | B1 |
| The XIM bridge has no surrounding text, and gives the preedit bit only to clients in the on-the-spot style (`XIMPreeditCallbacks`) | `client/x11/main.c` | B2 |

**GNOME on Wayland** (gnome-shell `js/misc/inputMethod.js`, mutter)

| Fact | Source | Checked in |
|---|---|---|
| One IBus input context named `gnome-shell` serves every Wayland application; Xwayland programs and programs started with `GTK_IM_MODULE=ibus` have their own | `inputMethod.js` | B1 |
| Passed keys, forwarded keys, commits and deletes all go through one queue in mutter (since 3.38), so the Wayland client gets them in the order the shell got them from IBus | `clutter-input-method.c`, `clutter-event.c` | B2 |
| mutter sends `commit_string` and `delete_surrounding_text` at once and one `done` from an idle. Two commits handled before that idle share one `done`, and the client keeps only the last | `meta-wayland-text-input.c`, GTK `gtkimcontextwayland.c` | B2 |
| GTK applies a text-input `done` while it reads the socket and delivers key events afterwards, so a `done` can be applied before a key that preceded it in the same read | `gdkeventsource.c`, `gdkdisplay.c` | B2 |
| Shell 49 and later drop a delete when no surrounding text is known and forget the text at every reset; a commit still goes through. They work out the surrounding-text bit from whether a text is known and send their capabilities at focus in and when a text arrives; every way out of a focus resets first, so the bit is absent at focus in. A reset itself sends none, so inside one focus the bit outlives the text it stood for. Shell 46 to 48 set the capability always and pass every delete. mutter 46 to 51 measure their copy of the text without a null check; a delete outside the copy is an assert on 46 and 47 and a return from 48 | `inputMethod.js` `update`, `_updateCapabilities`, `vfunc_reset`, `_onDeleteSurroundingText`, `meta-wayland-text-input.c` | not run (GNOME 50 on the test machine) |
| mutter resets the input focus at every button press in the focused surface; the Shell then forgets the text and sends IBus `Reset`. Nothing a key does makes the Shell send one: mutter ignores the cause a client gives for a text change, so its resets are clicks, touches, a disable and focus changes. GTK sends its text again after a click in a text widget; Qt and Chromium only when it changed | `meta_wayland_text_input_handle_event`, `text_input_set_text_change_cause`, `vfunc_reset` | B2 |
| From mutter 51 (text-input-v3 version 2; mutter 50 has version 1) GTK 4 sends its text at the press, before the caret moves, and only `show_input_panel` at the release: after a click no view shows where the caret is (inferred, not run) | mutter `meta-wayland-versions.h`, GTK `gtkimcontextwayland.c`, `gtktext.c` | B2, on a GNOME 51 machine |
| GTK 3 on Wayland reports the anchor equal to the cursor, and Firefox reports only a cursor, the start of its selection: no selection is seen | GTK `imwayland.c`, Firefox `IMContextWrapper.cpp` | B2 |
| mutter (from 48) clears its copy of the text only when the focused surface changes. Inside one surface, a widget that reports no text inherits the copy of the last widget that did, and the Shell hands it to the engine with the capability bit (the second half inferred) | `meta-wayland-text-input.c`, `inputMethod.js` | B2 |
| The Shell passes the terminal purpose on. mutter has no case for PIN, so a PIN field reaches the engine as free-form | `inputMethod.js`, mutter `translate_purpose` | B2 |
| The Shell switches the keyboard to the engine's `<layout>` while the engine is the input source. `default` is no layout it knows, and the layout stays as it was (the lookup ends in gnome-desktop's `XkbInfo`, which was not read) | `js/ui/status/keyboard.js` `_getXkbId`, `js/misc/keyboardManager.js` | B1 |
| Shell 51 draws no preedit attribute except IBus's hint type (4, since IBus 1.5.33) | `inputMethod.js` `_translatePreeditAttributes` | B1 |
| The shell takes only the first non-empty `RegisterProperties` after an engine change; later changes must be `UpdateProperty`. The top bar shows the symbol of a property named `InputMode` when it is one or two graphemes, and the menu draws that property as a row too | `js/misc/ibusManager.js`, `js/ui/status/keyboard.js` | B1 |
| The shell switches away from IBus sources on a password purpose, when the user has a source that is not an IBus one | `js/ui/status/keyboard.js` `_ibusSetContentType` | B2 |
| Engines have got no focus-in or focus-out between windows in some versions | GNOME Shell issue 6518, not read | B2 |

**Who reports surrounding text**

| Client | Surrounding text | Source |
|---|---|---|
| GTK 3 and GTK 4 text widgets, Firefox | yes | GTK, Firefox `IMContextWrapper.cpp` |
| Qt (its IBus plugin and text-input-v3) | yes | qtbase |
| Chromium and Electron on Wayland (text-input-v3) | yes; the release that turned it on by default was not checked | `zwp_text_input_v3.cc` |
| Chromium and Electron on X11 (the GTK input method module) | no | `input_method_context_impl_gtk.cc` |
| VTE (GNOME Terminal, Ptyxis, Console), kitty, foot, Alacritty, WezTerm | no | `vte.cc`, each terminal's text-input code |
| XIM clients | no | ibus `client/x11/main.c` |

**Habits of single clients**

| Fact | Source | Checked in |
|---|---|---|
| Qt on Wayland (text-input-v3; read at Qt 6.7 and later, older not read): after a `done` that held a delete, the next state update sets the text but is not committed, so the compositor sees the text after an input-method edit only at the next change. While a selection exists, a `done` with a delete is dropped whole, its commit included | qtbase `qwaylandtextinputv3.cpp` | B1 |
| Qt's IBus plugin sets the surrounding-text and preedit bits, sends a view at every change after `RequireSurroundingText`, and counts the cursor in UTF-16 units where IBus counts code points. It has one context for the whole application: at a move between two of its fields it calls `FocusIn` again, which the daemon ignores on a context that has focus, so the engine gets no focus out and no focus in. It sends `Reset` from its `reset` and `commit`, with no check for a preedit: `QWidget::setFocus` calls `commit` at every move between widgets, and a line edit calls it at Return; a click inside a preedit resets; a line edit's `clear`, `undo` and `redo` slots (`undo` and `redo` from the menu, all three from the API; not Ctrl+Z) reset too, and `setText` while a preedit is shown. Letters, BackSpace, arrow keys and other clicks bring no `Reset` | qtbase `qibusplatforminputcontext.cpp` `update`, `setFocusObject`, `commit`; `qwidget.cpp` `QWidget::setFocus`; `qwidgetlinecontrol.cpp`, `qlineedit.cpp`; ibus `bus/inputcontext.c` | B2 |
| A `QTextEdit` gives its anchor counted from the start of the cursor's paragraph, so a selection that starts in an earlier paragraph gives a negative number; Qt's IBus plugin reads it as unsigned and sends a huge anchor | qtbase `qwidgettextcontrol.cpp` `inputMethodQuery`, `qibusplatforminputcontext.cpp` `update` | B2 |
| A Qt line edit that gets an input-method edit removes its selection first, which leaves the cursor at the selection's earlier end, and applies the delete from there | qtbase `qwidgetlinecontrol.cpp` `processInputMethodEvent` | B2 |
| Firefox resets the input method at a selection change when its text was asked for since the selection change before it, and not at a change that a composition caused; its IBus context so gets a `Reset` in normal typing, and an edit of the engine probably brings none (inferred by a sub-agent of the sixth pass). It resets only when the selected range changed, and it stores the new range first; every later view is built from that range's start. So the view after such a `Reset` differs from the last one forwarded whenever the start offset or the paragraph's text changed: after a passed letter and BackSpace, the view asked before the next key settles the `Reset`, and so it does after an edit of the engine when that brings one. It stays unsettled after a click that moves nothing, Shift+Right, a double click with the caret already at the word's start and select-all at offset 0 in a text of one line (in a text of several lines the text reported changes, so it is settled; the same sub-agent's reading). When a content process stores the range against the next key was read by a sub-agent of the fifth review and not read again; what Firefox's delete does around a selection was not read | `IMContextWrapper.cpp` `OnSelectionChange`; `IMEContentObserver.cpp`, `ContentCache.cpp` | B1, B2 |
| VTE, foot and kitty set the terminal purpose. Alacritty sets it on Wayland and is an XIM client on X11. WezTerm sets no purpose and reports no text. kitty on X11 has its own IBus client, named `GLFW_Application` | `vte/src/widget.cc`, each terminal's text-input code | B1 |
| zenity 4 is a GTK 4 program (libadwaita); 3.44 was the last GTK 3 release. `yad` is taken as GTK 3. Neither is in the clones: `ldd` in the image decides | zenity's build files, from memory | B1 |

**Other engines**

| Fact | Source |
|---|---|
| ibus-bamboo defaults to preedit. Its other modes erase with surrounding text, forwarded BackSpace or XTest, each with sleeps of 10 to 30 ms per step and a 50 ms wait after a commit; the mode is per window class, which it cannot read on GNOME Wayland; its README advises Xorg or Fcitx5 | `config/flags.go`, `engine_backspace.go` |
| ibus-unikey is preedit only, in commit mode; at `Reset` and at focus out it hides the preedit and commits nothing | `engine.cpp` |
| ibus-bamboo's component file holds engines with `<layout>default` and engines with `<layout>us` | `data/bamboo.xml` |
| Fcitx5 engines are addons loaded into the fcitx5 process (C++ shared libraries; Lua through fcitx5-lua). Its D-Bus interfaces are frontends for applications and a controller, not a way to host an engine in another process | Fcitx5 documentation, not source |
| fcitx5-lotus types backspaces through its own uinput device and has had ordering races between them and commits | fcitx5-lotus pull request 338, not read again |

## 3. The design

### 3.1 Route B: ZTKey's IBus front

```
ime.zt     (macOS)  std.desktop events ──┐
                                         ├── decide.handle(state, event) -> Step { state, actions }
engine.zt  (Linux)  IBus calls ──────────┘
```

Two programs (§4): `ibus.zt` is `main` of `ztkey-ibus`, the component's `<exec>`, which finds the bus and starts
the engine; `engine.zt` is `main` of `ztkey-engine`, described here. The engine connects to the IBus bus, takes the
component's name, and runs one loop: read a message, turn it into a `ShellEvent` or nothing, call `decide.handle`,
turn the actions into IBus messages, answer the call. It starts from `decide.watching(start_state(...))`: an engine
has no permission to wait for, so the title is `V` or `E`, never `!`, and the `Allow typing` row never shows.

One `State` serves every engine object IBus creates, because only the focused context gets keys and a change of focus
forgets the word. What differs per context is kept in a record per object path:

```
struct Context {
    capabilities: Int,    // SetCapabilities
    purpose: Int,         // property ContentType
    client: Str,          // FocusInId; "" after a plain FocusIn
    form: Form,           // Erase, Preedit or Off; Off from focus in until a word start chooses it ("Typing" below)
    waiting: Str,         // erase form: what a view must end with before the next edit may go out; "" = nothing in flight
    waiting_own: Bool,    // erase form: `waiting` is the engine's own edit, not a passed key
    reset_seen: Bool,     // erase form: a Reset came after the newest view
    late: Int,            // erase form: times a key came before the view it needed or a view came that no key explains, since focus in or the last pardon
    in_time: Int,         // erase form: own edits in a row that the client showed before the next key
    demoted: Bool,        // no erase form until focus out
    preedit: Str,         // preedit form: the word shown as preedit, "" when none
}
```

Written for IBus 1.5.27 and later (Debian 12 has 1.5.27, Ubuntu 24.04 has 1.5.29), but Debian 12's daemon listens
on an abstract socket, which the engine cannot reach ("Finding the bus" below), so Debian 12 is not served for
now (open for the user, §6 point 9). IBus 1.5.26 (Ubuntu 22.04) is
not served: it has no `FocusInId`, so no field would get the erase form, and its GTK 4 client lets a key that ends a
word land before the word (§2.3, §9). From 1.5.27 to 1.5.31 the first focus of the first engine object after the
daemon starts comes as a plain `FocusIn` (§2.3): that field has no client name and takes the preedit form until the
next focus in.

After start-up (`Hello`, `RequestName`) the engine never makes a blocking call of its own: the daemon calls
`Properties.GetAll` and waits for the answer while it creates its proxy for a new engine object, so the loop must be
free to answer as soon as `CreateEngine` has returned.

#### Calls from IBus

| IBus to the engine | What the engine does |
|---|---|
| `ProcessKeyEvent(keyval, keycode, state)`, a modifier keyval, press or release | `Key(kind: Modifiers)` with the modifiers held after the event; reply `false` |
| the same, another keyval, with `IBUS_RELEASE_MASK` (bit 30) | reply `false`, for every release, also of a key whose press was answered `true` (what IBus engines do; `decide` ignores `Up`) |
| the same, another keyval, a press | `Key(kind: Down)`, then "Typing" below |
| `FocusInId(path, client)`, `FocusIn` | `FrontApp(client)`, or `FrontApp("")` when the client is `gnome-shell` or empty; then a `Down` of a key that types nothing (below); `waiting`, `waiting_own`, `reset_seen`, `late`, `in_time`, `demoted` and `preedit` cleared, and `form` set to `Off`; the settings file read again when its modification time changed; signal `RequireSurroundingText`; signal `RegisterProperties`. The form is not chosen here: the capabilities and the content type arrive after this call. `form` is `Off` in a new `Context` too. From focus in to the first word start a view or a `Reset` therefore changes nothing |
| `FocusOut`, `FocusOutId(path)`, `Disable` | a `Down` of a key that types nothing; `waiting`, `waiting_own`, `reset_seen`, `late`, `in_time`, `demoted` and `preedit` cleared, and `form` set to `Off` (no commit: the client commits a preedit in mode commit itself) |
| `Enable` | the settings file read again when it changed (hand edits, `decide.with_hand_edits`); `RequireSurroundingText`; `RegisterProperties` |
| `SetSurroundingText(text, cursor, anchor)` | "Typing" below in the erase form; nothing in the preedit and off forms |
| `SetCapabilities(caps)` | stored; read when the form is chosen at the next word start |
| `Reset` | erase form: `reset_seen` becomes true, in every client; the next view or the next `Down` settles it ("Typing" below). Preedit form: the word is forgotten (`Click`), and when `preedit` is not empty it is cleared and a hidden, empty preedit is sent, so the client shows no word the engine has forgotten. Off form: nothing. The Shell, the GTK 4 client and a click in the GTK 3 client have committed the word by then; at any other reset the GTK 3 client has not, and the word is dropped (§2.3) |
| `SetCursorLocation`, `PageUp`, `PageDown`, `CursorUp`, `CursorDown`, `CandidateClicked`, `ProcessHandWritingEvent`, `CancelHandWriting`, `PanelExtensionReceived`, `PanelExtensionRegisterKeys` | nothing |
| `PropertyActivate(name, state)`, a method row with `state` checked (1) | `MenuPicked(index)`, the index read from the name |
| `PropertyActivate` of `InputMode`, or with another state | nothing |
| `org.freedesktop.DBus.Properties.Get(engine interface, "FocusId")` | a variant holding the boolean `true` (not the `(b)` struct the introspection XML shows): the daemon then sends `FocusInId` and `FocusOutId` |
| `Properties.Get(engine interface, "ActiveSurroundingText")` (asked since 1.5.28) | the boolean `true`: the daemon then asks the client for surrounding text at each focus and enable itself. An error reply here makes the daemon (1.5.32 and later) skip the `FocusInId` it sends again for the first focus, and that field has no client name |
| `Properties.GetAll(engine interface)` | `{ FocusId: true, ActiveSurroundingText: true }` as `a{sv}` |
| `Properties.Set(engine interface, "ContentType", (purpose, hints))` | stored; a purpose of password (8) or PIN (9), or hints with the private (2048) or sensitive (4096) bit, pass every key of that field without calling `decide` (the hint rule: B2, user decision 2026-12-11, because a Qt password field under GNOME Shell 50 ends on purpose 0 with hints 6144); a purpose of terminal (10) keeps the field out of the erase form |
| `Factory.CreateEngine(name)` | a new object path and its `Context` |
| `org.freedesktop.IBus.Service.Destroy` on an engine path (the Service interface, not the Engine one) | the `Context` dropped |
| any other method | an empty reply when one is expected; `org.freedesktop.DBus.Error.UnknownMethod` for an interface that is none of Engine, Service, Factory and Properties; `UnknownProperty` for an unknown property |

`SetCursorLocation` is not a click: it follows the caret after every inserted letter (§2.3), so treating it as one
forgot the word after each key. `Reset` is not a click either: GTK sends it after BackSpace, arrow keys, Return and
a click, and the first of these happens inside a word. Caret jumps are caught by the view (below). In the erase form
a `Reset` only puts the word in doubt: a view that follows settles it, and a key that comes with no view between
them starts a new word.

"A `Down` of a key that types nothing" is `Key(KeyEvent { kind: Down, code: -1, text: "", ... })`. In `decide.zt` it
forgets the word and disarms the switch chord, with no change to `decide.zt`. It is what focus changes need: a chord
whose last key never reaches the engine (the compositor took it and moved focus) must not switch the mode later.

Modifier keyvals, and the bit each one owns:

| Keyval | Bit |
|---|---|
| `Shift_L`, `Shift_R` | `shift` |
| `Control_L`, `Control_R` | `control` |
| `Alt_L`, `Alt_R`, `Meta_L`, `Meta_R` | `option` |
| `Super_L`, `Super_R`, `Hyper_L`, `Hyper_R` | `command` |
| `Caps_Lock`, `Shift_Lock`, `ISO_Lock` .. `ISO_Level5_Lock` (0xfe01 to 0xfe13, which holds `ISO_Level3_Shift`, AltGr), `Mode_switch` (0xff7e), `Num_Lock` (0xff7f) | none: a `Modifiers` event with the held set unchanged, so AltGr or Num Lock inside a word does not forget it |

`KeyEvent` fields:

- `text`: the keyval as text. Latin-1 keyvals and `0x01000000 + code point` map directly; other keyvals that type
  text use a table; keys that type nothing give `""`, and so do Return, Tab and Escape. The keyval already holds the
  effect of Shift and Caps Lock, so
  uppercase needs nothing more. The keyval is the client's (§2.3): it follows the keyboard layout in force, which
  the desktop takes from the `<layout>` of the component file while ZTKey is the input source (below).
- `shift`, `control`, `option`, `command`: `ShiftMask`, `ControlMask`, `Mod1Mask` (Alt), `IBUS_SUPER_MASK` (bit 26)
  or `Mod4Mask`. IBus gives the set held **before** the event (the X11 rule), and `decide.modifiers_changed` expects
  the set held after it. For a modifier key the engine sets the bit that key owns on a press and clears it on a
  release. With two keys of one kind held (both Shift keys) the release of one reads as none held until the next
  event; the only reader is the switch chord, and the next event corrects it.
- `caps_lock`: `LockMask`. `repeat`: false (`decide.zt` does not read it).
- `code`: 51 for BackSpace and 117 for Delete, the two constants `decide.zt` names; -1 for every other key.

One limit of the chord: a compositor shortcut made of the chord's modifiers plus a key the engine never sees (the
compositor takes it, focus stays) reads as the chord pressed and released, and switches the mode.

#### Typing

What the first design missed: a key the engine passes and text the engine commits travel on different paths, and
only some clients keep their order (§2.3). The GTK 3 client puts a passed key back at the end of its event queue but
applies a commit or a delete the moment the signal arrives; a forwarded BackSpace is queued the same way, so "forwarded
BackSpace, then commit" can arrive as "commit, then BackSpace"; on Wayland, GTK applies a text-input `done` while a
key that came before it still waits in the queue. ibus-bamboo meets this with sleeps of 20 to 30 ms per step and
defaults to preedit.

The rule that follows: **the engine erases only what the client has shown it, and never forwards a key.** Three
forms. The form of a context is chosen at every word start: a `Down` that arrives while the typer's shown word is
empty and no preedit is shown, before `decide` gets that key (in the erase form after steps 1 and 2 below, of which
the second can empty the word). It is not chosen at focus in: the daemon sends the capabilities and the content
type after `FocusInId`, and the Shell changes its capabilities when a text arrives (§2.3). When the form changes,
`waiting`, `waiting_own` and `reset_seen` are cleared, and the key is handled by the new form.

| Condition | Form |
|---|---|
| all of: the context is not demoted (below); the settings say `form auto`; the purpose is not terminal (10); the capabilities include surrounding text (`IBUS_CAP_SURROUNDING_TEXT`, 32); the client's name begins with `gtk3-im:` or `gtk4-im:`, or is `QIBusInputContext`, or is `gnome-shell` with the Shell at 49 or later | erase: no underline |
| else, the client is `xim` | off: every key passes. The XIM bridge lets a passed key overtake a commit sent before it, and loses a commit sent at Return (§2.1, test machine); the user's pick of 2026-12-11 |
| else, the capabilities include preedit (`IBUS_CAP_PREEDIT_TEXT`, 1) | preedit: the word is underlined until it ends |
| else (a client with neither bit) | off: every key passes |

Why the capability bit and not "a view has arrived": the daemon forwards a `SetSurroundingText` only when it differs
from the last one it sent to this engine, and that memory starts as empty text and outlives focus changes (§2.3). An
empty field, or a field focused again with its text unchanged, sends nothing.

Why a list of names: the bit is trusted only where the client was traced. The IBus GTK client drops it when the
widget cannot answer, Qt's IBus plugin sends a view at every change, and Shell 49 and later set it when a text
arrives. The name `gnome-shell` is not one client, though: it stands for every Wayland program that reports its
text (GTK, Qt, Chromium and Electron, Firefox). Of these GTK was traced as holding, with the one case of the limits
below; Qt ends in the preedit form through the count below; Chromium and Electron on Wayland were not traced, and the
count catches a client whose views are missing, not one that applies a delete wrongly. B2's table has a row for
each. IBus's own Wayland client (`wayland`: Plasma, wlroots) sets it and was not traced, so it takes the preedit
form until it is (§9). Shell 46 to 48 set the bit always and pass every delete to mutter, where an out-of-range delete
is an assert on 46 and 47 (§2.3): the session would end. So below Shell 49 the Shell's context takes the preedit
form. The starter runs `gnome-shell --version` (it prints `GNOME Shell <version>`) and gives the engine the major
number as an argument, 0 when the command is missing or fails.

Why the terminal purpose: under the Shell a terminal can inherit the text of another widget of its window (a
terminal's search entry, then the terminal: mutter keeps its copy inside one surface, §2.3), and the bit then
stands for text the terminal does not have. VTE, foot and kitty give that purpose. A widget without it that
reports no text beside one that does, inside one surface, is caught by the count of late views below.

**Erase form.** A plain letter stays a key. A `Down`, in both modes (in English mode `decide` gives no
`Replace`), goes through these steps in order:

1. **Outrun.** When `waiting` is not `""` and `waiting_own` is true, the key has arrived before the client showed
   the engine's last edit: `late` goes up by one and `in_time` becomes 0.
2. **Doubt.** When `reset_seen` is true, the word is forgotten (`decide.with_word_reset`) and `reset_seen` becomes
   false: a `Reset` came and no view after it, so nothing says the caret still stands behind the word.
3. **Form.** When the key is a word start, the form is chosen (above), and a context that is demoted (below) leaves
   the erase form here.
4. `decide.handle`, then:

| `decide` gives | The engine |
|---|---|
| no `Replace` | reply `false`: the key passes as a key. `waiting` becomes the typer's shown word when that is not empty, else the key's text (`""` for a key that types nothing, and for any key pressed with Control, Alt or Super); `waiting_own` false |
| `Replace(edit)` while `waiting` is `""` | signal `DeleteSurroundingText(-erase, erase)` when `erase > 0`, signal `CommitText(text)`, reply `true`. `waiting` becomes the shown word, or the edit's text when the word ended (a shortcut expanded), cut to its last 64 code points; `waiting_own` true |
| `Replace(edit)` while `waiting` is not `""`: the edit is refused | the word is forgotten (`decide.with_word_reset`, as `ime.zt` does when `replace_key` fails), reply `false`: the key passes as typed, and the keys after it start a new word. `late` goes up by one and `in_time` becomes 0. Then `waiting` becomes the key's text; `waiting_own` false |

`late` counts the times this field's views did not fit its keys: a key that outran the engine's own edit (step 1),
an edit refused (the table), and two kinds of view (the view table below): a selection that comes back while
something is in flight, and a changed view that no key and no click explains. A key that outruns the edit and is
refused counts twice. The context is **demoted** the moment `late` reaches 2, and stays so until focus out: it
fails the first row of the form table from its next word start (which is the key that brought the count to 2 when
that key starts a word), whatever `SetCapabilities` says later, so it takes the preedit form, which does not
depend on views. A demotion writes one line on stderr with the client's name, for
B2's table.

Why the two cases weigh as they do: a key that only outruns the edit leaves the text right (`aan` with `n` before
the view of `â` gives `ân`), so one of them is forgiven; a key that outruns it and needs an edit itself leaves a
word partly typed (`aas` gives `âs`), and that field should not get a second one. Qt on Wayland shows the engine's
edit only at the next change (§2.3), so there every edited word is outrun: the field is demoted at its second
edited word at the latest, with at most one word left partly typed.

`late` counts from focus in, and an edit that goes through does not set it back: a count of refusals in a row
would never reach 2 in a client that is late at every second edit. What sets it back is a run of 64 own edits that
the client each showed before the next key (`in_time`, below): then `late` and `in_time` become 0. 64 edits are a
minute or two of Vietnamese prose. Two late views an hour apart in a long document then do not cost the field its
form, and a client that is late as a habit never gets a run that long. A demoted context is not pardoned:
`demoted` is a flag of its own, set once when `late` reaches 2 and cleared only at focus out, and setting `late`
back does not touch it. A word forgotten at step 2 is not counted: no view was late.

For a `SetSurroundingText(text, cursor, anchor)`: cursor and anchor are first cut to the length of the text (a
client may count them in other units, §2.3), and `before` is the text up to the cursor. `reset_seen` becomes false
in every row. The first row that fits is taken:

| State | The engine |
|---|---|
| the cursor is after the anchor; or the client is `gnome-shell` and cursor and anchor differ | the word is forgotten, and nothing is confirmed: `waiting` and `waiting_own` stay. When `waiting` is not `""`, `late` goes up by one and `in_time` becomes 0: a key passed or an edit went out, and a selection came back |
| `waiting` is not `""`, and `before` ends with it | `waiting` becomes `""`: everything the engine let through or sent has landed. When `waiting_own` was true it becomes false and `in_time` goes up by one; at 64, `late` and `in_time` become 0 |
| `waiting` is not `""`, and `before` does not end with it | nothing: an older view |
| `waiting` is `""`, the shown word is not empty, and `before` still ends with the shown word | the word is forgotten: nothing was in flight, so other hands changed the text after the caret, the anchor or the text before the word. When `reset_seen` was false as this view arrived, `late` goes up by one and `in_time` becomes 0; when it was true, a click explains the change and nothing is counted |
| `waiting` is `""`, the shown word is not empty, and `before` does not end with the shown word | the word is forgotten: the caret moved or other hands changed the text. Not counted. This replaces the macOS `Click` |
| otherwise | nothing |

All counts are code points, as in `DeleteSurroundingText` and in the typer's `erase`. `erase` is never longer than
the shown word before the key (`typer.zt`: an edit is the difference of two shown words, or the whole shown word for
a shortcut), so a delete never reaches text the word did not type.

Why the first row: a delete is measured from the cursor, and clients differ in what a selection does to it (§2.3).
GTK deletes before its own cursor and then lets the commit replace the selection. That is right when the cursor is
the selection's earlier end: a completion selected after the caret goes, as it goes when a letter is typed over it.
It is wrong when the cursor is the later end: the delete eats selected text and the commit replaces the rest. Qt
removes the selection first and is right both ways, but behind the Shell on Wayland it drops the whole edit while a
selection exists, the key with it, and the name `gnome-shell` does not say which toolkit is behind it. So the
engine edits beside a selection only when the cursor is its earlier end and the client is not the Shell, and only
when that selection came in the view that confirmed the key: one that comes in a later view of its own takes the
fourth row.

Why the first row counts: a field that selects its completion after every letter and reports it forgets the word
at every letter. Each next letter then starts a word, `decide` gives no `Replace`, nothing is refused, and without
a count Telex would be off in that field with nothing said (`aas` stays `aas` at any speed). With the count the
field is demoted at its second letter and is a preedit from the third. The count needs something in flight: the
selection has to arrive before a view has confirmed the key. The user's own selections do not meet that in a field
that shows its text: a mouse selection brings no key, and Shift with an arrow key or Control+A leave `waiting`
empty. A field that reports the letter first and the selection in a second view is not counted by this row.
Outside the Shell, with the cursor at the selection's earlier end, the fourth row counts that view; under the
Shell, or with the cursor at the later end, nothing does (the limits below).

Why the fourth row: with nothing in flight the engine expects no view, and the daemon forwards only a view that
differs from the last one. So something changed that no key explains: text after the caret (a completion), the
anchor, or text before the word (the caret now stands behind another copy of the word). When a `Reset` came first,
a click explains it, and the word is only forgotten. With no `Reset` the field changed by itself, and that is
counted for the reason the first row counts: a field that completes after every typed key would forget every word
with nothing said.

Why this holds without a clock:

- A plain letter stays a key, so applications see the keys they see today, and no text-input event is made for it.
- An edit is sent only after the client has shown that the last thing before it has landed: the view ends with the
  shown word, which ends with the last passed letter or the last commit. Passed keys keep their order among
  themselves in every client, so what came before the last one has landed too. The delete cannot run ahead of a
  queued key.
- The next edit needs a view that ends with the new shown word, so it waits for the last edit to land. Two commits
  can then not share one `done` under mutter, which would lose the first (§2.3).
- The check is against the word, not against earlier text, so a caret moved between words, a paste, a stretch typed
  in English mode or text the application rewrote leave nothing stale behind. (The first revision compared a
  remembered tail of up to 64 characters, which a mouse click made stale: the next word that needed an edit came out
  as typed.)
- When the view is late, the cost is an edit not made, never a wrong deletion: the key passes as typed and the rest
  of the word is typed as a new word (`vieetj` with its second edit refused gives `viêtj`; `dduwowngf` with its
  first refused gives `ddường`). No letter is lost, doubled or moved. A key that comes before the view of the
  engine's own edit and needs an edit itself counts twice, so one such key sends the field to preedit; other late
  views do it at the second, when no long run of clean edits lies between.

Known limits of the erase form, each a case of B1 or a row of B2's table (§7):

- The check is by content, since IBus numbers nothing. An older view that happens to end like `waiting` passes
  (`ba`, a click after it, then `aa` in a burst: the view from before the first `a` ends with `a`). A view sent
  between the engine's delete and its commit can pass the same way, when the text before a whole-word replacement
  ends with the new word (`â`, a click on the same spot, then `aa`: the view after the delete shows the old `â`).
  It confirms the edit early; the view after the commit then comes with nothing in flight, takes the fourth row,
  forgets the word and counts once. GTK 4 under the Shell and Qt's IBus plugin send a view at both points (§2.3).
- An edit at the start of a word (`w` gives `ư`, `erase` 0) directly after a key that types nothing (Enter, Tab, a
  BackSpace that empties the word) or a key pressed with Control: `waiting` is `""`, and the commit relies on the
  client's order. The GTK 3 client does not keep it in a burst (Enter then `w` can give `ư` before the new line).
- The daemon sends no view that equals the last one it sent this engine. A field whose text and caret, after a key,
  equal the previous field's last view confirms nothing, and the edit is refused.
- A `Reset` with no new view after it makes the next key start a new word. That is a click that moves no caret (the
  same spot, a scroll bar), a double click that leaves the caret where it was, and under mutter 51 with GTK 4 every
  click (§2.3): the word under the caret is finished as typed (`viê`, a click on the same spot, `tj` gives `viêtj`).
  Three cases need it. Shell 49 and later forget the client's text at a click and would drop a delete but keep its
  commit (`â`, a click, `s` would give `âấ`). A `GtkEntry` reports no selection through the IBus module, so a word
  selected with a double click looks unchanged (`viêt`, a double click on it, `sang` would give `ếtang`). And under
  mutter 51 no view shows the caret after a click. All read in source, not run. BackSpace inside a word is not hurt
  where it brings a `Reset` (GTK through the IBus module): the view asked before the next key shows the shorter
  text, so it is forwarded and settles the doubt. A client that sends a `Reset` after the view of the key before it,
  and no view before the next key, would have its rules turned off by this, with no count and no move to preedit.
  Firefox sends a `Reset` at the selection changes of plain typing, and by source the view asked before the next key
  settles it
  in plain typing (§2.3; the timing in a content process is a sub-agent's reading). B1 runs Firefox in the
  container, B2 on the desktop, and `form preedit` is the remedy if it does not hold.
- Selections are seen only where the client reports them: a `GtkTextView` through the IBus module, GTK 4 and Qt
  under the Shell, Qt's IBus plugin. `GtkEntry` and `GtkText` through the IBus module, GTK 3 on Wayland and Firefox
  report a caret only (§2.3). A selection made with the mouse is caught by the `Reset` of its click (above), and
  a double click on another copy of the word just typed, which moves the caret behind the same letters, by the
  fourth row of the view table: the view changed, so the word is forgotten. In a `QTextEdit` through Qt's IBus
  plugin a selection whose anchor lies in an earlier paragraph reaches the engine with a huge anchor (a negative
  number read as unsigned, §2.3), which the cut turns into a cursor at the earlier end (read in source, not run).
  Made with the mouse it forgets the word at the press (fifth row) and is not counted; B2 has the row.
- **The wrong letter known from source, in two places.** Both are a GTK 4 field that completes inline: the
  location entry of an Open or Select-folder dialog (Ctrl+L), or any `GtkEntry` whose completion has
  `inline-completion` set. A Save dialog's name field does not complete, but the one prefix it inserts when a
  folder finishes loading is selected in the same way (§2.3). The completion is selected with the cursor at its
  far end.

  The first place is under the Shell, where the field never reports that selection. What the engine gets depends
  on what came before the completion:
  - After a typed key the text is sent with the completion in it and the caret still behind the typed letters. That
    is a changed view with nothing in flight: the fourth row forgets the word and counts. No edit is made beside
    the completion: `taa` in a folder that holds `tailieu` stays `taa`, the field is demoted at its second letter,
    and from the third it is a preedit.
  - After an edit of the engine nothing is sent. The engine and the Shell hold `â|` while the field holds `â` and
    a selected `n.doc` with the cursor behind it. The delete of the next edit eats the last letter of the
    completion and the commit replaces the rest: `aas` in a folder that holds `ân.doc` and no name that starts
    with `a` gives `âấ`, not `ấ`. The view of the cut selection that follows is counted (first row). When the
    field's text then no longer ends with the engine's word, the next key counts too and the field is a preedit
    after this one letter; otherwise after the second such letter in a run without 64 clean edits. That is no
    bound, though. When the completion is exactly as long as the delete (`â` completed to `ân`), the delete
    leaves no selection, the view after it equals the last one sent and is dropped, the view after the commit
    confirms, and nothing is counted (inferred): such a letter can be doubled again and again.

  The second place is the same field through the IBus module (the client `gtk4-im:`: a GTK 4 program on X11, or
  one started with `GTK_IM_MODULE=ibus`), read for IBus 1.5.29 and later. There the first view of a typed letter
  is asked only at the next key event, after the completion (§2.3; the order of the two is inferred): it shows the
  cursor behind the completion
  while `waiting` is still set, and it clears the `Reset` the completion brought.
  - When the completed text ends with the letters typed, the second row takes that view as the key confirmed, and
    the next edit lands on the completion: `aa` in a folder that holds `area1` and `area2` (the first `a` is
    completed to `area`) gives `aâ`, not `â`.
  - Otherwise the view confirms nothing (third row), and the next key that needs an edit is refused and counted:
    `as` stays `as`, and the field is a preedit after the second such key.

  In a GTK 3 program through the IBus module the client asks its view before the completion, so the key is
  confirmed, the completion's selection brings a `Reset`, the view asked before the next key shows the cursor
  after the completion, and the word is forgotten. No edit is made while the field completes and nothing is
  counted, so the rules are off there with nothing said (below). That is the client's order; GTK 3's completion
  and file chooser, GTK 3 on Wayland, Nautilus's own entries and the portal's dialog were not read. B1 runs the
  cases of both places first on the test machine, with the engine logging the views it gets, and §6 point 6 asks
  for both to be accepted.
- Qt on Wayland shows the engine's edit only at the next change (§2.3), so each edited word there counts as late:
  the field is demoted at its second edited word at the latest, and at the first when that word has two edits in a
  row (`aas` gives `âs`). At most one word per focus is left partly typed; every later word in that field is a
  preedit. Read in source, not run.
- An application that stalls after an edit, for longer than the typist's gap to the next key, counts as late at the
  speed of a hand too. Once is enough when the key that came too early needs an edit itself (`aas`, `ees`, `oos`,
  a common pattern); otherwise it takes two inside one run of 64 edits. The field is then underlined until focus
  leaves it. Under
  the Shell a key never waits for the client, so this is where it is most likely (a browser under load). The
  demotion lines of B2 show how often.
- Qt's IBus plugin counts the cursor in UTF-16 units. With a character outside the BMP before the caret and text
  after it, `before` runs past the caret, no view confirms, and the field is demoted after two refusals. At the end
  of the text the cut to its length makes the view right.
- Qt's IBus plugin has one context for a whole application (§2.3): a move between two of its fields brings no
  focus out and no focus in. It does bring a `Reset`, so the word is forgotten whatever the new field holds: by
  the new field's view, or by the next key when that view equals the last one. Demotion and the count last until
  the window loses focus. A click sends no `Reset` there, so a click that puts the caret behind another copy of
  the word counts once (fourth row), and two such clicks in a run without 64 clean edits underline every field of
  that application until the window loses focus. A selection made with the mouse is not counted: its press sends
  a view of its own (the plugin sends one at every change, §2.3), which no longer ends with the word and forgets
  it by the fifth row. B2 has the row.
- Three ways of forgetting the word are not counted: a view that no longer ends with the word, a `Reset` with no
  view after it, and a changed view after a `Reset`. Nor is a selection that comes back with nothing in flight
  and takes the first row: any selection under the Shell, and elsewhere one whose cursor is its later end. (With
  the cursor at its earlier end outside the Shell it takes the fourth row and is counted, unless a `Reset` came
  first.) A field that makes one of these happen at every letter has its rules off with nothing said and no move to
  preedit; `form preedit` is the remedy (§9). Expected from the client's source: a GTK 3 entry with inline
  completion through the IBus module (above). Possible and not read: a field behind the Shell that reports each
  letter first and its selected completion in a second view (the Chromium address bar with inline autocomplete,
  a Qt line edit with an inline completer), and Firefox's address bar while it fills in an address. A field that
  rewrites what was
  typed after first showing it would do the same. Each is a row of B2.
- The window that stays under mutter: the caret or the text changes between the engine's check and mutter's
  conversion of the delete to bytes. On Shell 49 and later mutter returns without deleting when the range is
  outside its copy; a misplaced delete inside the copy stays possible. A click that reaches the Shell while an
  edit is on its way is the same window: the Shell has forgotten its text, drops the delete and keeps the commit.
  Read in source, not run.

**Preedit form.** The word is the preedit, shown with signal `UpdatePreeditText(text, cursor, visible, mode)`:
`cursor` at the end of the text, mode 1 (commit: the client commits a preedit it has to drop). "Hidden" below is
the same signal with empty text, cursor 0 and `visible` false, never the `HidePreeditText` signal: the GTK 4 client
of IBus 1.5.29 (Ubuntu 24.04) drops a hide that comes with the reply (§2.3). The text carries one
attribute, an underline over the whole word: the GTK client draws only the attributes the text itself holds
(attribute type underline = 1, value single = 1, `src/ibusattribute.h`). Shell 51 draws only IBus's hint attribute
(§2.3) and ignores this one; Shell 50 draws the underline (B1, §2.1). In Vietnamese mode:

| Event | The engine |
|---|---|
| `Down`, a letter of the word (after `decide`, the typer's shown word is not empty) | preedit becomes the shown word; reply `true` |
| `Down`, BackSpace while the preedit is not empty | `decide` shortens the word; the preedit follows and is hidden when it becomes empty; reply `true` |
| `Down`, a key that ends the word with a `Replace` (a shortcut expanded) | preedit hidden, `CommitText(edit.text)`, reply `true` |
| `Down`, any other key that ends the word | preedit hidden, `CommitText(preedit)`, reply `false`: the key passes after the commit, the order kept at the speed of a hand by every client traced with IBus 1.5.27 and later (§2.3) except the XIM bridge, which B1 ran and which gets the off form (§2.1); in a burst, see below |
| `Down`, no preedit and no word started | reply `false` |
| the mode switched (the chord released) or a menu row picked, while the preedit is not empty | preedit hidden, `CommitText(preedit)`, then the properties change |
| `Reset` while the preedit is not empty | the word forgotten, the preedit hidden and cleared, nothing committed (the calls table) |

The order of a word's commit and the key that ends it is the client's, as it is for ibus-unikey (§2.3, read in source), which does the
same. In a burst it can break. The GTK 3 client applies a commit when its signal is dispatched and puts a passed
key at the end of its event queue, so when a whole next word and its end key are answered before that queue moves,
`một hai ` can come out as `mộthai` and two spaces; under mutter a `done` is applied before a key of the same read
(§2.3). The letters of each word stay right and in order. This is the form a field is moved to when keys come in
bursts, so B1's container cases and B2's Deskflow row record it; committing a text key together with the word it
ends is the remedy held back (§9). Inferred from source, not run.

In English mode the preedit form passes every key and sends nothing. A terminal gives the terminal purpose and never
the password one, so a
password typed at a terminal prompt in Vietnamese mode shows each word in the preedit until it ends (§4).

`settings.txt` gains one line that only the Linux front reads, `form auto` (the default) or `form preedit`, which
turns the erase form off everywhere. It is the user's remedy when the erase form misbehaves in an application, since
GNOME gives no application name to hang a per-application setting on. `settings.zt` parses and keeps the line; the
macOS front ignores it.

#### Actions

| Action | IBus from the engine |
|---|---|
| `Replace(edit)` | "Typing" above |
| `Press(stroke)` | dropped, with a line on stderr: it is the autocomplete fix, which needs a forwarded key in order with a commit (§6 point 4, §9) |
| `ShowStatus` | signal `UpdateProperty` for each property whose symbol or state changed |
| `OpenSettings`, `ToPage`, `SettingsToPage`, `Quit`, `WatchKeys` | never produced: their menu rows are not shown |
| `Save(lines)` | the settings file, written as on macOS (`.new` then rename), after the reply |

Properties (the input source indicator's menu): `RegisterProperties` once after `Enable` and after each focus in,
because GNOME Shell takes only the first non-empty list after an engine change; every later change is
`UpdateProperty`. The list is one property `InputMode`, then three radio properties: rows 0, 1 and 2 of
`decide.menu` (Telex, VNI, English). The top bar shows `InputMode`'s symbol, the title (`V`, `E`). The Shell also
draws `InputMode` as a menu row, so it gets the label `ZTKey` and is not sensitive: a grey heading above the three
rows, and activating it does nothing. A test fails when `decide.zt` moves the three rows. Not shown:
`Fix autocomplete in ...`, `Settings...` (the file is edited by hand and read again at `Enable` and at focus in),
`Quit` (IBus owns the engine's life), `Allow typing`.

#### The reply is the verdict

IBus waits for the boolean. The engine answers each `ProcessKeyEvent` before it reads the next message and saves
settings after the reply, so it has no slow step and no watchdog. What bounds a stalled engine is not ours: the
daemon waits 15 s for the reply (`--timeout`, its default) and the client 16 s, each key on its own. What happens
to the key then depends on the client. The IBus GTK client passes it to the application, late. GNOME Shell drops it:
its filter has already reported the key as handled, and on the daemon's error it only logs. So on GNOME Wayland the
keys typed while the engine stalls are lost, and so are keys in flight when an engine dies; once a dead engine's
connection is closed, keys pass at once. A stopped engine (`SIGSTOP`) holds every key of the fields it serves for
15 s, and nothing inside a stopped process can shorten that. The way out is to switch the input source (Super+Space
is the compositor's, not the engine's). B2 runs the case with the user at the machine.

#### Finding the bus, the component file, install

Bus address, in `ztkey-ibus`: the starter runs `env -u IBUS_ADDRESS ibus address` with a 2 s limit and takes what
it prints, trimmed. It ends with an `Err` when the call cannot run, times out, exits with a status other than 0, or
prints `(null)` or nothing.
Written on 2026-12-10 from black-box runs only, in a session that never saw the earlier rule, which came from
IBus's source and was taken out ([sources](../sources.md) §4.2). The runs are ZTKey's `tools/linux/bus_lookup.sh
<image>` on Ubuntu 26.04 (IBus 1.5.34-rc2), Debian 13 (1.5.32), Ubuntu 24.04 (1.5.29-rc2) and Debian 12 (1.5.27),
each in a D-Bus session with an Xvfb display; every check passed on all four. The Wayland cases set the variables a
Wayland session sets; no compositor runs.

- The daemon starts a component's `<exec>` with its own environment (the same variables as its
  `/proc/<pid>/environ`), split by shell quoting (`'one arg' two` gives two arguments). Such an `<exec>` got from
  `ibus address` the address in the daemon's bus file, on whose socket the daemon listens (`/proc/net/unix`; for
  `/tmp/a%20b` the socket is `/tmp/a b`), in six sessions: X11 (`DISPLAY=:0`), Wayland with Xwayland (`DISPLAY` and
  `WAYLAND_DISPLAY`), Wayland without Xwayland, no display variable, and a daemon started with
  `--address=unix:abstract=/tmp/ibus-x` or `--address=unix:path=/tmp/a%20b`.
- What `ibus address` reads, seen with `strace` and by changing one variable at a time: the file
  `$XDG_CONFIG_HOME/ibus/bus/<machine id>-unix-<display>` (`~/.config` by default; the machine id of
  `/var/lib/dbus/machine-id`), where `<display>` is `WAYLAND_DISPLAY` when it is set, else the number of `DISPLAY`
  (`:0.0` gives `0`), else `0`. A `DISPLAY` with a host part puts the host in place of `unix`, and an absolute
  `WAYLAND_DISPLAY` makes nested folders (the review's runs). It takes the file's `IBUS_ADDRESS=` line when
  `kill(IBUS_DAEMON_PID, 0)` finds the process. Under Wayland, the 1.5.27, 1.5.29 and 1.5.32 runs write the same
  address to both `unix-0` and `unix-wayland-0`; 1.5.34 writes only `unix-wayland-0`. Since the file name depends
  on the environment, a program that works the name out itself misses whenever its environment differs from the
  daemon's. The daemon's own child shares the daemon's environment, and `ibus address` follows IBus if the rule
  changes.
- An `IBUS_ADDRESS` variable wins over the file in `ibus address`, but the daemon does not listen on it: a daemon
  started with `IBUS_ADDRESS=unix:path=/tmp/stale` listens on its own socket, writes that to its file, and passes the
  variable to its `<exec>`, where a plain `ibus address` prints `/tmp/stale`. So the starter drops the variable.
- `ibus address` prints `(null)` with status 0 when there is no file or the file's process is gone. A daemon killed
  with `SIGKILL` leaves its file behind.
- Debian 12's daemon listens by default on an abstract socket (`@<home>/.cache/ibus/dbus-...` in `/proc/net/unix`);
  the other three listen on a path. One image per version cannot tell whether IBus or another package of the image
  decides this. The engine reaches the bus only through the link `bus`, and a link cannot point at an abstract
  socket. So on Debian 12 the starter ends with the `Err` below, and ZTKey does not run. Serving Debian 12 would take
  a relay in the starter or a Zontan policy form for abstract sockets; neither is built. Open for the user (§6
  point 9).

The address reads `unix:path=<path>,guid=<id>`: the starter takes the value of `path` of the first `unix:` address that has one (a
list is split on `;`) and undoes D-Bus `%xx` escapes. An address with no such path (`unix:abstract=`, `unix:tmpdir=`, or TCP) ends the program with an `Err` that names it. B1 runs the starter under the running daemon on the test machine. The user id for EXTERNAL authentication comes from the `Uid:` line
of `/proc/self/status`.

The component file, written by the installer:

```
<component>
  <name>org.freedesktop.IBus.ZTKey</name>
  <description>ZTKey</description>
  <exec>'<home>/.local/share/ztkey/ztkey-ibus' '<home>/.local/share/ztkey'</exec>
  <version>...</version> <author>...</author> <license>...</license> <homepage>...</homepage>
  <textdomain>ztkey</textdomain>
  <engines>
    <engine>
      <name>ztkey</name>
      <language>vi</language>
      <layout>us</layout>
      <longname>ZTKey</longname>
      <description>Vietnamese (Telex, VNI)</description>
      <symbol>V</symbol>
      <rank>0</rank>
    </engine>
  </engines>
</component>
```

- `org.freedesktop.IBus.ZTKey` is also the bus name the engine requests. `ztkey` is the engine name: desktops store
  it in the user's input sources, so it does not change later (§6 point 8).
- `<layout>us</layout>`: the desktop switches the keyboard to the US layout while ZTKey is the input source (GNOME
  Shell in both session types, IBus's own panel on X11; §2.3), for the application and the engine alike, since the
  engine gets the client's keyval. The rules then get Latin letters and digits, which Telex and VNI are defined
  on, whatever the user's other sources are. With `default` the layout stays as it was: right for a user of another
  Latin layout (AZERTY, QWERTZ), and no Vietnamese at all for a user whose other source is Russian or Thai. The
  cost of `us`: a user of another Latin layout types on US positions while ZTKey is the source. ibus-bamboo ships
  its engines under both layouts; a second ZTKey engine with `default` waits for a request (§9). B1 checks that
  GNOME applies `us` when the source is picked.
- `<exec>` is split into arguments by shell quoting rules and started without a shell: the installer quotes both
  paths and refuses a home path that holds a quote.
- The data directory (`~/.local/share/ztkey/data` by default) holds `settings.txt`, read and written by the engine
  with the rules of ZTKey's README decision 2.

Install: root once. The component file goes to `/usr/share/ibus/component/`, the way every packaged engine
installs. The two ways without root are closed, by source (§2.3): `IBUS_COMPONENT_PATH` replaces the default
directory instead of adding to it, so a mistake in it hides every other engine of the user, and no per-user directory
is compiled in; an engine announced with `RegisterComponent` is not in the list GNOME builds its input sources from.
The programs and the data directory stay in the user's home; only the XML file needs root. The daemon learns of the
component when it starts again (`ibus restart`, or the next login; B3 checks whether `ibus write-cache` is needed
first). The user then adds the input source by hand (Settings, Keyboard, Input Sources, Vietnamese, ZTKey); the
installer prints both steps and changes no setting of the user.

### 3.2 `zontan-dbus`

A library in its own repository, as `zontan-csv` and `zontan-toml` are: the D-Bus wire format and a connection over
a unix socket. ZTKey pins a copy beside its sources. Local first; publication is the user's call.

```
pub enum Value {
    Byte(Int), Boolean(Bool), Int16(Int), UInt16(Int), Int32(Int), UInt32(Int), Int64(Int), UInt64(Int),
    Double(Float), Text(Str), ObjectPath(Str), Signature(Str),
    Array(Str, List[Value]), Struct(List[Value]), Entry(Value, Value), Variant(Value),
}
pub enum Kind { Call, Return, Error, Signal }
pub struct Message {
    kind: Kind, serial: Int, reply_to: Int, wants_reply: Bool,
    path: Str, interface: Str, member: Str, error_name: Str, destination: Str, sender: Str,
    body: List[Value],
}
pub fn encode(message: Message) -> Result[Bytes, Str] {}           // writes message.serial; send sets it
pub fn decode(data: Bytes) -> Result[Option[Decoded], Str] {}      // None: more bytes needed
pub struct Decoded { message: Message, used: Int }

pub struct Bus { ... }
pub fn connect(path: Str, user_id: Int) -> Result[Bus, Str] uses net {}   // EXTERNAL, Hello
pub fn send(bus: mut Bus, message: Message) -> Result[Int, Str] uses net {}   // returns the serial
pub fn next_message(bus: mut Bus) -> Result[Message, Str] uses net {}
pub fn call(bus: mut Bus, message: Message) -> Result[Message, Str] uses net {}   // waits for the reply, queues the rest
pub fn reply(call: Message, body: List[Value]) -> Message {}
pub fn error_reply(call: Message, name: Str, text: Str) -> Message {}
pub fn signal(path: Str, interface: Str, member: Str, body: List[Value]) -> Message {}
```

- A body's signature is computed from its values; an empty `Array` carries its element signature as text.
- Reads both byte orders, writes little-endian. `UInt64` above `2^63 - 1` is a negative `Int`, as `std` does elsewhere.
- Not in it: unix fd passing (type `h` is a decode error: `std.net` has no `SCM_RIGHTS`), TCP and nonce-TCP
  transports, the other authentication mechanisms, introspection data, match-rule helpers beyond `AddMatch` as a
  plain call. Each waits for a program that needs it.
- Effects: `encode` and `decode` are pure; the connection functions need `net` only. The caller gives the user id.
- Tests: the byte examples of the D-Bus specification, plus messages captured from a real bus on Linux
  (`dbus-monitor --binary` with known calls) as external vectors, decoded and re-encoded byte for byte; a
  round-trip property over generated values; truncated and malformed input (lengths past the end, nesting past the
  specification's limits of 32 array levels and 32 struct levels, a signature longer than 255, a message longer than
  2^27 bytes, an array longer than 2^26 bytes) gives `Err`, never an abort.

### 3.3 Tests of route B

| What | How |
|---|---|
| Mapping | `zontan test engine.zt`: IBus key states to `KeyEvent` (the held-after rule, the bit each modifier keyval owns, AltGr inside a word, uppercase by Shift and by Caps Lock); the form rule (capability bits, each traced client name and one that is not, a plain `FocusIn`, the Shell version, the terminal purpose, `form preedit`, `SetCapabilities` after `FocusInId` and between two words, a form change while `waiting` is set); every row of the typing tables of §3.1 as message sequences: a view that confirms, an older view, a caret jump, a changed view with nothing in flight that still ends with the word (the word is forgotten and the view counted; after a `Reset`, forgotten and not counted), a cursor past the end of the text, a selection after the word with the cursor at its earlier end in the view that confirms the key (it confirms; in the client `gnome-shell` the word is forgotten and the view counted) and in a view after that one (the word is forgotten and the view counted; in `gnome-shell` forgotten and not counted), a selection with the cursor at its later end (the word is forgotten in every client and `waiting` stays; counted while `waiting` is not empty, not otherwise), a selection after each of two passed letters (the preedit form from the third letter), a view that brings the count to 2 (the preedit form from the next word start), a click then a new word, an English stretch then a Vietnamese word, a `Reset` then a tone key with no view between them (a new word, nothing counted) and with a view between them (the edit is made), BackSpace then a `Reset` then the view of the shorter text then a tone key (the edit is made), a `Reset` and a view before the first key of a focus (the off form: nothing changes), a key before the view of the engine's own edit that needs no edit (`aan`: counted once, the erase form kept), one that needs an edit (`aas` gives `âs`, then the preedit form), a key that brings the count to 2 and starts a word (handled by the preedit form), two refusals with an allowed edit between them then the preedit form, 64 edits shown in time then a late one (the count starts again), no pardon once demoted, demotion lasting through a `SetCapabilities` and ending at focus out, BackSpace inside a word, words with two edits in a row (`aas`, `dduwowngf`), the preedit form with a mode switch inside a word and with a `Reset` inside a word, the preedit hidden by an empty `UpdatePreeditText` and never by `HidePreeditText`, a release after a swallowed press; the password purpose; the property list against `decide.menu`; messages byte for byte against hand-built ones. `zontan test ibus.zt`: the address rule with each variable unset |
| The program's logic | unchanged: `tools/check.zt` with the `--session` cases |
| The engine end to end, no desktop | a container case like the spike (Xvfb, openbox, ibus-daemon, `xdotool`) with two entries and no Python: a GTK 3 one (`yad --entry`), which runs the client's default mode of passed keys queued again, and a GTK 4 one (`zenity --entry`, version 4), which runs the waiting mode; `ldd` in the image confirms each toolkit; Telex and VNI words, words with two edits in a row, an uppercase word under Caps Lock, words typed with 0, 5 and 20 ms between keys, BackSpace inside a word then a tone key, a click then a word, a word then a double click on it then a word that starts with a tone key (`xdotool click --repeat 2`: the second word as typed over the selection), a password entry, a switch chord; the same words in Firefox (by source its `Reset` is settled before the next key and the words come out right, §2.3; the record says so when they do not), in `sakura` (a VTE terminal: the preedit form) and in `xterm` (XIM; whichever form it gets is recorded). Every case starts the entry again, because a demoted field stays so until focus out, and records the engine's demotion lines. Pass rule for every case, bursts included: the text is one the rules give when each edit of the word is either made or refused (a refused edit passes its key, and the rest is typed as a new word), so no letter is lost, doubled or moved; `tools/linux_check.zt` builds that set for each word from `vi_input`. In the preedit form at 0 ms the rule is weaker: the letters of every word are right and in order, and a key that ends a word may land behind a later word (§3.1); such a result is recorded, not failed. Run by `tools/linux_check.zt` (a Zontan tool that drives `docker` through `std.process`) from the ZTKey repository on the Colima VM |
| mutter and GNOME Shell, no person | tried in B1: `gnome-shell --headless` in the container with keys from its own input injection. If it does not hold within the stage, the path most users take is covered by B2's hand table only, and B1's record says so |
| A real GNOME desktop | B2's hand table on the test machine (§7), with the user at the machine |

**Container cases, 2026-12-10** (ZTKey branch `linux-b1`, commit 8c72609, `tools/linux_check.zt`; linux-arm64 on the
Colima VM, image `ubuntu:26.04` with IBus 1.5.34-rc2, Xvfb and openbox; about 1.5 min a run; two reviews of the tool,
whose findings are fixed in that commit). `ldd` in the image: `yad` links GTK 3, `zenity` GTK 4, `sakura` GTK 3 and
VTE, `xterm` Xaw.

- Result: 40 cases (10 each in `yad` and `zenity`, 9 each in `sakura` and `xterm`, two password entries), 40 passed,
  0 recorded, 0 failed, in each of three runs before the review fixes, four during them and the final one. In the
  final run IBus reported `ztkey` as the current engine, the engine connected once, the engine and its starter wrote
  no line but connection and demotion lines, and the engine was alive after the last case.
- `yad`, `zenity` and `sakura`, at 20 ms between keys: every edit was made in every case: Telex (`tiếng việt`), Caps
  Lock (`VIỆT nam`), BackSpace inside a word then a tone key (`việ`), a click then a tone key (`vies`, a new word),
  the switch chord (`[chord] vieetj [chord] nams` gives `vieetj nám`), VNI (`tiếng việt đường`), two edits in a row
  (`đường`), and in `yad` and `zenity` a double click on a word then a word (`xin sang`; the terminals have no
  double-click case). The Telex words also ran at 5 and 0 ms: `tiếng việt` in all three, with one exception in every
  run: `yad` at 0 ms gives `tiêngs việt`, one edit refused, which the pass rule allows, with the engine line
  ``demoted to the preedit form: client `gtk3-im:yad` ``.
- Password entries (`yad --hide-text`, `zenity --password`): the keys pass raw.
- `xterm` never joined XIM in this container: the keys passed raw in every case. Tried without a change: `LANG`
  `C.UTF-8` and a generated `en_US.UTF-8`, `-fa 'DejaVu Sans Mono'`, `preeditType` `Root` and `OverTheSpot`,
  `inputMethod: ibus`, `ibus-x11 --locale-append`; `ibus-x11 --debug=1` logs nothing. Recorded and not dug further;
  the verdict exempts `xterm`, and B2 has a second terminal on the test machine.
- Firefox was not run: Ubuntu ships it as a snap, which the image does not hold. Its row moves to B2's hand table,
  which already has Firefox on Wayland and as an Xwayland client.
- The pass rule as built is stricter than the row above in four ways. (1) The run fails unless IBus took the engine,
  the engine connected once, the engine and its starter wrote nothing but connection and demotion lines, and the
  engine is alive after the last case. (2) At 5 and 20 ms outside `xterm`, a text with no edit made where one was
  possible fails, so a field that drops to raw keys cannot pass. (3) The chord case starts with the chord, so a
  missed first or second chord fails. (4) The row's weaker rule at 0 ms (a wrong text recorded, not failed) applies
  only to the terminals, `sakura` and `xterm`; a GTK field demoted during the case (`yad` at 0 ms) is held to the
  full rule. No text was recorded. Apart from the rule, each case writes `app on <client>` for every client into the
  settings, so the on/off a chord saves in one case does not carry into the next; a demotion ends with the entry,
  which every case opens again.
- A negative run with `ibus engine ztkey-missing` ended with status 1, the run problems and 21 failed cases: every
  case where an edit is due except the click and double-click cases, whose one allowed text is also the raw one.
  That run predates the last two run checks (engine alive, no other engine lines); it was not run again after them.

**GNOME Shell with no person, 2026-12-10** (the row "mutter and GNOME Shell, no person"; linux-arm64 on the Colima VM,
image `ubuntu:26.04` with GNOME Shell 50.1 (`gnome-shell --version`), mutter 50.1 and IBus 1.5.34-rc2 (`dpkg -l`); the
engine and starter that `tools/linux_check.zt` built at ZTKey 8c72609; first a scratch harness, since ZTKey feeb4b0
`tools/linux_check.zt <zontan> shell`, see the last point). It holds:
`gnome-shell --headless --wayland --no-x11 --virtual-monitor 1280x800` ran the engine, and keys sent through Mutter's
remote-desktop interface came out as the rules give in three Wayland programs.

- What the Shell needs in a container. With no system bus, and again with a plain `dbus-daemon --system`, the Shell
  stops at start: a JavaScript error in its login manager (no `org.freedesktop.login1`), then `free(): invalid
  pointer`. It starts in a container with systemd as process 1 (`--privileged`, the host's cgroup namespace, cgroups
  mounted read-write) and a session opened by `systemd-run -p PAMName=login -p User=typist`, which gives a logind
  session, `XDG_RUNTIME_DIR` and the user bus.
- The engine. `gsettings` set the input sources to `[('ibus', 'ztkey')]` before the Shell started; the Shell started
  `ibus-daemon --panel disable` itself and made `ztkey` the current engine with no `ibus engine` call. The component
  file was found through `IBUS_COMPONENT_PATH`, set in the Shell's environment and passed on to the daemon. A registry
  cache under `~/.cache/ibus`, written by the daemon of the first Shell start before the components directory was in
  use, hid the component:
  `ibus list-engine` did not list `ztkey`, and the keys passed raw (`tieengs vieetj`), until the cache was removed.
  That bears on B3's question whether the install needs `ibus write-cache`. Under the Shell, `ibus address` printed
  `(null)` while the daemon ran when `WAYLAND_DISPLAY` was not set in the caller; the starter, a child of the daemon,
  found the bus (the engine connected), so it has the daemon's `WAYLAND_DISPLAY` (not read from its environment).
- Keys. Mutter's `org.gnome.Mutter.RemoteDesktop` on the user bus: `CreateSession`, `Start` on the session, then
  `NotifyKeyboardKeysym` with a press and a release for each key; the methods were read from the running Shell by
  introspection. The session ends when its caller leaves the bus, so a small client (Python with Gio, in the
  container only) holds it and reads the keys to send from a pipe. In the first case typed right after the Shell
  started, `zenity` got nothing and the engine demoted the context; with one Escape first, which closes the
  overview the Shell shows at start, the case passed. The overview's search entry is the likely receiver; not
  observed.
- The programs, as Wayland clients with `GTK_IM_MODULE` unset (the Shell's path): `zenity --entry` (GTK 4),
  `yad --entry --no-buttons` (GTK 3) and `sakura` (GTK 3 and VTE). The GTK 3 programs crashed at start in this
  container while loading an icon: the image loader runs in a `bwrap` sandbox, which cannot set up its loopback
  device here (`RTM_NEWADDR: Operation not permitted`). A stand-in `bwrap` that runs the given program with no
  sandbox let them start. It was on `PATH` for the whole session, the Shell included, and drops every sandbox
  option; no other caller of `bwrap` was checked.
- Results, three runs of 24 cases (eight in each program: Telex `tieengs vieetj` at 20, 5 and 0 ms between keys,
  `dduwowngf`, VNI, Caps Lock, BackSpace inside a word then a tone key, the switch chord; each case starts the
  program again). At 20 and 5 ms every edit was made in every case of every run, with the texts of the container
  cases above. At 0 ms: `sakura` gave `tiếng việt` in all three runs; `zenity` gave `tiếng việt` twice and
  `tiếng vieetj` once; `yad` gave `tieengs việt` twice and `tieengs viêtj` once. Each of these texts has every edit
  made or refused, so each passes the rule of the row "The engine end to end". Every 0 ms case in `zenity` and
  `yad` wrote ``demoted to the preedit form: client `gnome-shell` ``: both programs reported the client
  `gnome-shell`, as the §2.3 row on the one IBus input context of every Wayland application and §6 point 4 say
  (`sakura` wrote no line). In each run the engine connected once, the engine and its starter wrote no line but
  connection and demotion lines, and the engine was alive after the last case.
- Not covered: clicks and the double click (pointer moves through this interface name a screen-cast stream; not
  tried), password entries, `GTK_IM_MODULE=ibus`, X11 programs through Xwayland (`--no-x11`), and a negative run
  other than the raw text seen while the cache hid the component. The texts were judged by hand against the rule;
  the next point replaces that.
- In the tool (ZTKey feeb4b0, two reviews of the change, findings fixed): `zontan run tools/linux_check.zt <zontan>
  shell` builds `tools/linux/shell.Dockerfile` (the harness's packages in one file), starts the systemd container,
  waits for systemd by polling, opens the session with `systemd-run`, runs `tools/linux/shell_inner.sh` and always
  removes the container. Keys come from `tools/shell_keys.zt`, written in Zontan on ZTKey's own D-Bus code and built
  with one grant, the user bus socket; it reads `type`/`key`/`down`/`up`/`sleep` lines from a pipe and acknowledges
  each on stderr (Zontan's `print` is held in a buffer until the end, so an acknowledgement on stdout came only at
  EOF), and refuses letters that need Shift (none of the cases does; whether Mutter adds Shift for such a keysym was
  not tried). The cases are the container cases of the three programs with no pointer step: 24, with the same
  verdict, after each step the same pauses as the container half (0.4 s after typing, 0.3 s after a key or chord).
  The run fails on the container half's four run checks, on a key sender that did not end with status 0, and on a
  `keys late` line (the sender fell behind for 15 s, so keys could reach a later case). Three runs, about 2 min each:
  24 passed, 0 recorded, 0 failed, every run check met; at 0 ms `zenity` and `yad` gave `tieengs vieetj` (every edit
  refused, which the rule allows at 0 ms) with the demotion line for client `gnome-shell`, and `sakura` gave
  `tiếng việt`. A negative run of feeb4b0 with the input sources set to `ztkey-missing` (the one line changed for
  the run) ended with status 1: the current engine `xkb:us::eng`, no connection, three run problems, and 21 failed
  cases (the three 0 ms cases passed with the raw text, as in the container half's rule); a run of the script
  before the last fixes gave the same. One early run ended after 6 s with no output: `systemctl is-system-running
  --wait` exits at once while systemd has no bus yet, hence the polling. Still not covered: as listed in the point
  above, except the negative run.

### 3.4 Route A: the `std.desktop` Linux backend (not built)

What it would be: the surface of [desktop-shell](desktop-shell.md) §3.2 unchanged, so `ime.zt` builds for Linux as it
is. Keys come from the keyboards' event devices, held with `EVIOCGRAB`; every key goes out again through one uinput
device, changed or not; the verdict rule of §3.3 there (50 ms, then the key passes) holds as written. `Click` comes
from pointer devices read without a grab. What `KeyEvent.code` holds on Linux (the macOS numbering through a table in
the runtime, or evdev codes with the
document saying so) is decided in the backend's own note: `lib/doc/std.desktop.md` does not define the numbering today,
and route B does not need the answer.

What it needs from the core: Linux system calls in the runtime for both ELF targets (`open`, `ioctl` with
`EVIOCGRAB`, `EVIOCGBIT`, `EVIOCGID`, `EVIOCGNAME`, `UI_SET_EVBIT`, `UI_SET_KEYBIT`, `UI_DEV_SETUP`,
`UI_DEV_CREATE`, `UI_DEV_DESTROY`, `read` and `write` of `input_event`, `poll`), device discovery through
`/proc/bus/input/devices`, and hot plug through `inotify` on `/dev/input`. The two-thread start of §3.7 there is not
needed: the runtime's own thread waits on the devices.

Open problems, each settled by its stage 0:

| Problem | Pick to try first | Why |
|---|---|---|
| Typing 134 letters with 12 spare keys (§2.2 fact 7) | dead keys: eight dead diacritics (acute, grave, hook, tilde, dot below, circumflex, breve, horn) plus `dstroke` and `Dstroke` on `<FK13>`..`<FK22>`; the output types a stacked sequence (`dead_circumflex dead_belowdot e` for `ệ`, the order libX11's `en_US.UTF-8/Compose` lists; it has no entry with the dot first, and breve is the same) and the client's Compose table makes the precomposed letter | ten slots, the same keymap for X11 and Wayland clients, precomposed text. Stage 0 checks the sequences in the locale's Compose file and in GTK, Qt, Chromium, Firefox and two terminals. Fallback: key codes above 255 for Wayland clients (Xwayland stops at 255) |
| Installing the slots | the user-only xkb option of fact 3, applied by changing `sources` (fact 4); X11 sessions need another way (an `xkbcomp` upload) | no root, the layout keeps its meaning |
| Rights | a udev rule giving the seat's user access to `/dev/uinput` and to keyboards (`TAG+="uaccess"`), installed with root once; not membership in `input` | the group is permanent for every process of the user. The rule is also wide: every process of the seat's user can then read keyboards. The capability claim must say the kernel layer is weaker for the whole session, not only for the program |
| Remappers (keyd, kanata, interception-tools) | grab the top device (the one no one else holds), give the output a ZTKey id, and stop with an `Err` naming the remapper and its ignore line when the output comes back on a held device | a borrowed id (as 1234:5678 in fact 6) is another program's |
| Keys injected inside the compositor (fact 5) | none: out of reach from evdev; the doc says so | the user's own remote keyboard (Deskflow) is one of them |
| Front application | `""` on Wayland (GNOME needs a Shell extension, which is JavaScript); X11 later through `_NET_ACTIVE_WINDOW` | |
| Menu bar item | a StatusNotifierItem over the session bus; std cannot import `zontan-dbus`, so std would need its own D-Bus encoder; GNOME shows it only with the AppIndicator extension (Ubuntu enables it) | |
| Window | none: no system webview without WebKitGTK, which brings dynamic linking, libc and GTK into a static binary | |

**Trigger.** Both of these: (1) the user wants ZTKey where route B cannot serve it (a Fcitx5-only desktop, a desktop
without IBus, or applications where neither form of §3.1 types correctly), or a second program needs the keys of every
application on Linux (a text expander in terminals); and (2) the user accepts the root-once udev rule and the
blind spot of fact 5. Then: a spike for the problems above, a note for the backend, its stages as in
[desktop-shell](desktop-shell.md) §9.

### 3.5 Fcitx5

Not served by route B. Its engines run inside the fcitx5 process (§2.3), so a Fcitx5 engine needs C++ or Lua, which
breaks "100% of the source in Zontan" (the user rejected a Swift or Rust shell on macOS for that reason,
[desktop-shell](desktop-shell.md) §2 option A). A user of Fcitx5, the test machine included, switches to IBus for ZTKey
(`im-config -n ibus`, log out and in; back with `im-config -n fcitx5`), or waits for route A.

## 4. Effects and the capability claim

The macOS front lists `desktop, keys, fs, io` and no `net`, so it cannot open a socket, and the README closes `fs`
with a run policy over the data directory (ZTKey README, "What the effect list bounds"). On Linux the program that
sees keys must hold `net`, because the IBus bus is a unix socket, and its list no longer says that it reads keys: an
IBus engine gets them by being an engine, not through `keys`. The README says both in its Linux section.

Without a policy the Linux front would list `net, fs, io, env` with nothing narrowed: `net` reaches TCP as well as the
one socket, and `fs` reads and writes wherever the user can. A policy cannot name the IBus socket directly: a unix
grant is one exact path ([capabilities](../capabilities.md) §4.1), the socket's name is chosen when the daemon starts,
and the policy is fixed before the program reads the address. So the program is split in two, with no core change:

| Program | Effects | Policy | Sees keys |
|---|---|---|---|
| `ztkey-ibus`, the component's `<exec>` | `env, fs, process, io` | none | no |
| `ztkey-engine`, started by it | `net, fs, io, env` | `--allow-net=unix:bus --allow-read=data --allow-write=data`, relative, embedded at build | yes |

`ztkey-ibus` finds the bus address (§3.1, written again in B1), reads its own user id from
`/proc/self/status`, points a symbolic link `bus` in the install directory (its one argument) at the socket
(`fs.symlink`, written as `bus.new` and renamed over the old link), reads the Shell's version
(`gnome-shell --version`), starts `./ztkey-engine bus <user id> <Shell major>` with `Command.dir` set to the install
directory (`std.process.start` with `show_output`, so no pipe of 64 KiB can fill and stall the engine), and waits
for it to exit. The policy's paths are relative to the directory the engine starts in, so one binary serves every
user, and the link's path `bus` is far below the 107 bytes of a socket address. It holds no `net` and no key ever
reaches it. `ztkey-engine` connects through the link. The link sits outside the engine's write grant, as the policy rules demand
(a unix grant beneath a write grant is a usage error), so the engine cannot point it elsewhere.

What this bounds: the program that sees keys can connect to one unix socket, the IBus bus, and can read
and write one directory. It cannot open a TCP or UDP socket or another file; both layers of the sandbox close those.
"One unix socket" is weaker: it rests on the runtime's check of the path as text, and the path is a link. The
kernel layer cannot narrow it, because Landlock has no right for `connect` on a socket path: once the seccomp filter
lets `AF_UNIX` streams through, the kernel allows any unix socket the file modes allow ([sandbox](../sandbox.md)
§1), the session bus and an ssh agent included. So the claim for unix sockets is the language's (a Zontan program
has no system call of its own), not the kernel's. And an engine can still type any text into the application in
front, as the README says of `keys` on macOS; that is what an input method is for. What the IBus daemon and the other
clients
of that bus do with what the engine sends is outside the claim, as for every allowed endpoint
([capabilities](../capabilities.md), "Out of scope"); an input method has to hold that channel. `env` in the engine is its
arguments only.

**Spike, 2026-12-10** (run again the same day after B1 wrote the bus lookup again, §3.1, with a stand-in `ibus`
on `PATH` that prints the address of the stand-in bus; same result on both targets; ZTKey branch `linux-b1`, `tools/linux/spike.sh`: Debian trixie containers with a
`dbus-daemon` in place of IBus, linux-arm64 on the Colima VM and linux-x86-64 under Docker on an Ubuntu 22.04 box,
kernel 6.8; both gave the same result; one review, which found the ending race below and a run of the x86-64 case
outside its container, both fixed and run again). §6 point 3 holds:

- `connect_unix("bus")` through the link passes the runtime's text check and the kernel layer; the engine
  authenticates and gets a unique name. The engine process runs with no_new_privs and one seccomp filter more than
  the shell that starts the spike (`/proc`); `strace` of the engine binary shows Landlock ABI 4 and `landlock_restrict_self` and the
  seccomp filter applied.
- A probe built with the engine's flags is refused, each with its `zontan: denied` line, a TCP connect to a
  listening port, a UDP send, `connect_unix` on the socket's own path, `/etc/passwd`, a text file of the install
  directory beside `data`, `data/../` that file and a link written beside `bus`, and reads and writes in `data`. The
  same probe built without a policy reaches every one of them. These refusals are the runtime's: it answers before
  the kernel sees the call. That the kernel layer also closes TCP and UDP under a `unix:` grant alone (seccomp
  refuses `AF_INET` sockets, Landlock handles TCP with no port allowed) is the runtime's rule
  ([sandbox](../sandbox.md) §3.5), checked by the core's cases for a policy with no `--allow-net` and its seccomp
  unit table (§8); no case runs a policy that holds only a `unix:` grant against the kernel, and this spike does
  not either.
- The relative policy works when the starter, run from `/`, sets `Command.dir`; the engine gets `bus`, the user id
  and the Shell's major version (from a stand-in `gnome-shell` on `PATH`).
- How the pair ends. The starter starts the engine from `main` and loops: `wait_signal_within` the stop signals for
  1 s, then `next_event_within(engine, 0)`. The engine's exit ends the starter with the engine's status (0 when the
  bus closed, 1 when the engine could not connect). A stop signal sends `Terminate` to the engine, waits for its exit
  up to 1 s, then `stop`s it (the kill after the grace was checked by the reviewer, not by a spike case), and the
  starter exits 0; a stop signal already pending when the engine is about to start ends the starter before it. 200
  rounds of `SIGTERM` at 0, 10, 20, 35 and 60 ms after launch left no engine running; the 40 rounds at 0 ms end by
  the default action (status 143, no output) before the starter runs, so 160 rounds exercise the starter. A first form with tasks (one waiting for the signals, one starting and waiting for the engine, `main`
  exiting on the first) left the engine running in 11 of 200 such rounds: `main`'s end reaps the children in the
  child table without stopping tasks first, and a child that a task has started but not yet entered in the table
  survives. That is a core gap of `std.process` beside this note, for any program that starts children in a task.
- An abstract address (`unix:abstract=`) ends the starter with an `Err` that names the address (a unit test and the
  container case). So does `(null)` from `ibus address` (no daemon); the starter then writes no link and starts no
  engine.
- Not covered: `SIGKILL` to the starter leaves the engine running until its bus closes (no child outlives the
  program's normal end; a kill is not one). Two sessions of one user share the one link, and the later starter
  points it at its own bus; an engine already connected keeps its bus, one that starts in that moment may reach the
  other; two starters at the same moment can make one fail on the fixed draft name `bus.new`. The engine is stopped
  by `SIGKILL` 1 s after `Terminate` at most, so `settings.txt` is saved by writing a draft in `data` and renaming it.

Had the spike failed, the fallback was one program with no policy: `net` and `fs` unbounded, review the only bound,
and the README saying so. A grant for a socket whose name the program learns at start would then have been a core
proposal with its own trigger (§9).

Keys: the engine gets only the keys IBus routes to it, in the focused field, while ZTKey is the active input source.
Fields with a password or PIN purpose, or the private or sensitive hint, are passed through (§3.1); a Qt field with the password echo mode and digits only reaches the engine as digits (2) with hints 69 under the Shell and with no content type through the Qt IBus plugin, so its keys go through the rules (B2); GNOME also switches away from IBus sources on a
password purpose when the user has a source that is not an IBus one (gnome-shell `js/ui/status/keyboard.js`, source
read), checked in B2. Under GNOME Wayland a PIN field reaches the engine as free-form (mutter passes no PIN purpose,
§2.3), so its digits go through the rules; B2 has the row. A terminal gives the terminal purpose, never the
password one: a password typed at a terminal prompt in Vietnamese mode is shown
in the preedit, word by word, although the terminal itself echoes nothing. Every preedit engine does this; the
README says to switch to English or another source first.

## 5. Bars

| # | Bar | Note |
|---|---|---|
| B-1 | Time the engine adds to a key, `ProcessKeyEvent` read to reply written, on the test machine: p99 <= 1 ms | absolute, like bar 2 of desktop-shell. The installed engine does not list `time`; the bar is measured with a second `main` (`engine_timed.zt`) that passes a monotonic clock to the same loop. It measures the engine only |
| B-1b | The whole round trip, the client's `ProcessKeyEvent` call to its reply, read from `dbus-monitor` timestamps on the IBus bus | reported, with ibus-bamboo or ibus-unikey beside it when installed (run as programs; their source was read in the note's sessions and reviews, §2.3, and none of their code is used); it includes two hops through the daemon, which the engine does not control |
| B-2 | No wake-up while nothing is typed | both programs block: the engine on the socket, `ztkey-ibus` on its child |
| B-3 | CPU per key and peak memory | reported, with the same engines beside them |
| B-4 | Binary size of the two programs | reported |
| B-5 | The compiler | unchanged (route B touches no compiler file) |

## 6. Expensive to reverse, approved by the user 2026-12-09

1. **Route B first; route A only on the trigger of §3.4.**
2. **Fcitx5 is not served by route B**; ZTKey on Linux means IBus.
3. **On Linux the program that sees keys holds `net`.** The claim "cannot send what is typed anywhere" holds by the
   effect list on macOS only. On Linux a run policy narrows it, through the two-program form of §4, if B1's spike
   holds: no TCP, no UDP and one directory in both layers of the sandbox, and one unix socket by the runtime's check
   only, since the Linux kernel layer cannot tell unix sockets apart. If the spike fails, review is the only bound,
   and the README says which.
4. **What the macOS program does that the Linux one does not**, most of it on GNOME Wayland:
   - the mode (Vietnamese or English) is not remembered per application on GNOME Wayland: every application is the
     one client `gnome-shell`. On X11 it is remembered per client name, and every Qt program shares one name;
   - no autocomplete fix: it needs an application's name and a forwarded key kept in order with a commit (§9);
   - no settings window: `settings.txt` is edited by hand; no `Quit` row;
   - an underline under the word being typed in terminals, in Chromium and Electron on X11, in
     clients not traced (IBus's own Wayland client, so Plasma and wlroots desktops), everywhere on GNOME Shell older
     than 49, and in Qt applications on GNOME Wayland from the second edited word of each focus at the latest; in a
     terminal that includes a password typed in Vietnamese mode (§4);
   - no rules at all in XIM clients: B1 found that the bridge lets the key that ends a word overtake the word, and
     loses a word committed at Return (§2.1). Picked by the user 2026-12-11 over a forwarded key and over committing
     the key with the word (§9). The same in a client with neither surrounding text nor preedit;
   - a word typed faster than the application reports its text is left partly as typed (`viêtj` for `việt`; no
     letter lost or moved). The field then goes to the underline until focus leaves it: at once when the key that
     came too early needed an edit itself (`aas` typed fast gives `âs`), otherwise when it happens twice without a
     minute or two of clean typing between. An application that stalls does the same to a typist at normal speed
     (§3.1);
   - a field that completes or selects by itself after every letter leaves a word as typed and then goes to the
     underline; where the engine cannot tell that from the user's own clicks (a GTK 3 entry with inline completion
     through the IBus module; possibly a browser's address bar, not read), the rules are off in that field with
     nothing said until `form preedit` is set (§3.1);
   - after a click that moves nothing, and after a double click on a word, the next key starts a new word: a tone
     key typed then is a plain letter (§3.1);
   - in the underline form a space or a punctuation mark typed in a burst can land behind the next word, as with
     ibus-unikey (§3.1; §2.3, read in source);
   - a letter can go wrong in two places, both read in source and seen in B1's runs (§2.1), both a GTK 4 field that
     completes
     inline: the location entry of an Open or Select-folder dialog (Ctrl+L) or an application's own entry with
     inline completion; in a Save dialog's name field only the one prefix inserted when a folder loads. Under
     GNOME Shell, when the completion follows an edit of the engine, the next edit lands on the completion and a
     letter is doubled (`âấ` for `ấ` where the folder holds `ân.doc`). The field mostly goes to the underline
     after one or two such letters, but no count bounds them: a completion exactly as long as the delete is
     doubled with nothing counted. Through the IBus module (a GTK 4 program on X11, or one started with
     `GTK_IM_MODULE=ibus`), when the completed text ends with the letters typed, the next edit lands on the
     completion too (`aâ` for `â` where the folder holds `area1` and `area2`; seen in an entry of the program's own,
     while the location entry gave `aa`, the edit not made); when it does not, the edit is not
     made and the field goes to the underline at the second (point 6, §3.1);
   - a stalled engine loses keys on GNOME Wayland instead of delaying them (§3.1).
5. **D-Bus is a library outside the repository**, not a std module. If route A lands, std gets its own small encoder.
6. **No underline where the client reports its text; a preedit everywhere else**, re-decided on B2's table. The
   Vietnamese engines in common use on Linux (ibus-unikey, ibus-bamboo; §2.3, read in source) default to preedit everywhere, because
   erase and commit do not keep their order in every client; the erase form here does not depend on order: it waits
   for the client to show each step, and gives the field up to preedit when the client does not. What it cannot
   wait for is a change the client never shows, or shows at the wrong moment. Two are known from source, both in
   a GTK 4 field that completes inline (§3.1). Under GNOME Shell a completion that follows an edit of the engine
   is not reported, and the next edit doubles a letter. (A completion that follows a typed key is reported, and
   the rule then makes no edit there: the fifth review's third choice, taken.) Through the IBus module the first
   view of a typed letter is asked after the completion; when the completed text ends with the letters typed, it
   reads as the key confirmed, and the next edit lands on the completion. **Picked: accept the letter that stays,
   in both places.** The first needs the location entry of an Open or Select-folder dialog, an application's
   own entry with inline completion, or a Save dialog's name field holding the prefix inserted as its folder loaded;
   no file whose name starts with the letters as typed; a file whose name
   starts with the letters an edit has just produced; and a second edit right after it (`aas` where a file starts
   with `â` and none with `a`). The second needs a GTK 4 program on X11 or one started with `GTK_IM_MODULE=ibus`;
   such an entry; a completion that ends with the letters typed; and an edit right after it (`aa` where the files
   are `area1` and `area2`). The wrong letter is in plain sight. In the first place the field mostly goes to the
   underline after one or two, but no count bounds them (§3.1). The other choices, not taken: the underline for
   the whole of the Shell's context, which is nearly everything a GNOME user types into, and it would give up the
   reason for the erase form; and for the second place a rule of its own for `gtk4-im:` clients, which needs a
   trace per client before it can be trusted and waits for B1 to show the case (§9). B1 ran the cases of both
   places on the test machine on 2026-12-10 (§2.1): `âấ` in the first place, in the location entry and in a plain
   entry; `aâ` in the second, in a plain entry, while the location entry gave `aa`, an edit not made. Looked at
   again on that: the pick stands, since each wrong letter came where and as the source said. If B2's table shows letters lost or misplaced outside the two places point 4 names, the whole front
   falls back to preedit.
7. **Install needs root once** (one XML file in `/usr/share/ibus/component/`).
8. **The names and the layout in the component file**: engine name `ztkey`, bus name `org.freedesktop.IBus.ZTKey`,
   `<layout>us</layout>`. Desktops store the engine name in the user's input sources. The layout is a free choice,
   since the engine gets the client's keyval either way: with `us` the desktop switches to the US layout while
   ZTKey is the source, so the rules always get Latin letters and a user of another Latin layout types on US
   positions; with `default` the user's layout stays, which suits AZERTY and QWERTZ and gives no Vietnamese to a
   user whose other source is not Latin. Picked: `us`; a second engine with `default` on a request (§9).
9. **Which desktops get the erase form**: IBus 1.5.27 and later, in GTK 3 and GTK 4 through the IBus module, in
   Qt's IBus plugin, and in the context of GNOME Shell 49 and later. That last one is every Wayland client that
   reports its text: GTK traced as holding, Qt moved to the underline by the count, Chromium and Electron not
   traced (B2's rows). Older Shells (Ubuntu 24.04 has 46) get the preedit form everywhere,
   because a misplaced delete ends the session on mutter 46 and 47 and the capability bit says nothing on 46 to 48.
   The test machine has Shell 50, so the preedit-only path on old Shells is tested in a container at most. IBus
   1.5.26 (Ubuntu 22.04) is not served at all (§3.1, §9). Open since 2026-12-10, for the user: Debian 12's daemon
   (1.5.27) listens on an abstract socket, which the engine cannot reach (§3.1, "Finding the bus"), so Debian 12 is
   not served unless a relay or a policy form for abstract sockets is built.

## 7. Stages

| Stage | Content | Needs | Model |
|---|---|---|---|
| B0 | `zontan-dbus`: §3.2 with its tests, in its own repository; a `Hello` and a round-trip `Introspect` call against a `dbus-daemon` in a container on the Colima VM | nothing | large high |
| B1 | First the spike of §4 (link, policy, how the pair ends) in the container. Then `engine.zt`, `ibus.zt` and their tests, and `tools/linux_check.zt` with the container cases of §3.3. Then on the test machine, after the user's yes and the switch from Fcitx5 to IBus: the starter under the desktop's own daemon (the `ibus` it finds on `PATH`, the
installer's quoted `<exec>`), the install, `FocusInId` names, the `InputMode` symbol in the top bar and its grey row in the menu, that GNOME applies the `us` layout, which clients set the surrounding-text bit and which of them send views (a terminal's first word included), the Shell version argument, whether the first focus after login carries a client name, what the Shell draws under a preedit, and a Qt program on Wayland (`aas` twice in one focus: `âs` once at most, then the preedit form). First of all there, with the engine logging every view it gets, the cases the fourth and fifth reviews read in source and nobody ran: the location entry (Ctrl+L) of a GTK 4 Open dialog (GTK's own, the portal turned off for that program) and a plain GTK 4 entry whose completion has `inline-completion` (which program has one is found in B1), each with a completion after a typed key (`taa` where `tailieu` exists: `taa` expected, then the preedit form) and after an edit (`aas` where `ân.doc` exists and no name starts with `a`: `âấ` expected; the same where the only match is a file `ân`: `âấ` and no count expected), and the same entry with `GTK_IM_MODULE=ibus` in a folder that holds `area1` and `area2` (`aa`: `aâ` expected) and in a folder that holds only `area1` (`as`: `as` and a count expected); a Save dialog's name field with a matching file (no completion expected; the prefix inserted when the folder loads is recorded); a word then a double click on it then `sang`; a click inside a word then a new word | B0; the user, for the switch | large high |
| B2 | Hand table on the test machine: GTK3, GTK4, Qt on Wayland and through its IBus plugin (`QT_IM_MODULE=ibus`, with an emoji before the word), Firefox on Wayland and as an Xwayland client (page field and address bar), Chromium or an Electron program, GNOME Terminal and one other terminal, a terminal's search entry then the terminal, an Xwayland program; plus the Shell's own search entry, LibreOffice Writer (it rewrites text as you type) and a browser's address bar; in each: a Telex word, words with two edits in a row (`aas`, `dduwowngf`), a word typed in a burst, BackSpace inside a word, a click inside a word, a click elsewhere then a new word, a click on the same spot then a tone key, the word selected with the mouse then a tone key, Enter then `w`, a BackSpace that empties the word then `w`, `ba` then a click after it then `aa`, `â` then a click on the same spot then `aa` (one count expected in GTK 4 under the Shell), a field left and focused again unchanged then a tone key, a middle click inside an underlined word, an English stretch then a Vietnamese word, a double click on the word just typed then a word that starts with a tone key, a double click on an earlier copy of that word then a tone key; a GTK 4 entry with inline completion and the location entry of an Open dialog (GTK's own and the portal's), each after a typed key and after an edit, under the Shell and with `GTK_IM_MODULE=ibus` (there, in a GTK 4 program, a refused edit and a count, or `aâ` when the completed text ends with the letters typed; in a GTK 3 program no rules while the field completes); the Chromium address bar with inline autocomplete, Firefox's address bar while it fills in an address, and a Qt line edit with an inline completer on Wayland and through the IBus plugin (from the engine's log: whether the letter and the selection come in one view or in two, and whether the field is counted into the preedit form or loses its rules with nothing said); a `QTextEdit` with a selection that starts in an earlier paragraph, made with the mouse and with Shift+Up, then a tone key; through the IBus plugin a right-to-left drag that ends behind the word just typed (no count expected: the press sends a view of its own); two fields in one Qt window (a word, a click in the other field, a tone key); typing through Deskflow (the count, the move to preedit, and where a space lands in the preedit form); the engine's demotion lines per client over the whole table; a click inside a word then a new word on a GNOME 51 machine when there is one; a second, non-US layout among the input sources; a password field, a PIN field in VNI mode, and a password prompt in a terminal; the stalled-engine case (keys while the engine is stopped with `SIGSTOP`, the user at the machine, lost keys expected, the way out tried); bars B-1 to B-4. The table decides §6 point 6 again | B1 | large high |
| B3 | `install_linux.zt` (the component file, the two programs, the data directory; whether the daemon needs `ibus write-cache` before `ibus restart`; the two steps it prints; where the engine's lines go, since the daemon starts it with stdio on `/dev/null`, §2.1), README sections for Linux, the test machine switched back to Fcitx5 if the user wants | B2 | mid medium |
| A0.. | Route A as in §3.4 | its trigger | |

B0 and the container half of B1 (the Colima VM) touch no desktop of the user. The rest of B1 and B2 run on the user's
desktop and
each needs a yes, with the warning before and after as for the macOS key runs.

## 8. Documents to change

| Document | Change | When |
|---|---|---|
| [desktop-shell](desktop-shell.md) §3.9 | the Linux row points here and takes the trigger of §3.4 | with this note |
| ZTKey README | title "for macOS and Linux", the Linux front, its effect list and what it bounds (§4), install, checks | B3 |
| `zontan-dbus` README | scope, what is left out, the test vectors | B0 |

## 9. Not built, each with its trigger

| Thing | Trigger |
|---|---|
| Preedit everywhere, as the default | B2's table showing a client where the erase form of §3.1 loses or misplaces letters outside the two places §6 point 4 names (an edit not made is not that; `form preedit` is the user's switch meanwhile) |
| Preedit for the whole of the Shell's context | the user not accepting the doubled letter under the Shell of §6 point 6, or B1 and B2 showing it outside the entries of a file dialog and the rare entry with inline completion |
| In `gtk4-im:` clients, a view that would confirm a passed text key while `reset_seen` is true forgets the word instead (the second place of §6 point 6) | B1 showing `aâ` in the `area1` and `area2` case (met 2026-12-10 in a plain entry, §2.1), and a trace of that rule of its own in every client it touches (Firefox sends a `Reset` before the view of every letter; it is `gtk3-im:`, and the rule must not reach it) |
| Committing a text key that ends a preedit word together with the word | B1's container cases or B2's Deskflow row showing a space behind a later word at a speed people type at; the cost is that the application sees no key event for that space or mark. B1 showed it in XIM at any speed, but there it would not save a word ended by Return, Tab or an arrow, so XIM got the off form |
| Holding a key until its view arrives, instead of refusing the edit | B2's table showing edits refused in normal typing, where the move to preedit is not enough |
| The erase form on GNOME Shell 46 to 48 | a way to know that mutter holds the text a delete is measured against |
| The erase form in IBus's own Wayland client (Plasma, wlroots) | a trace of `client/wayland/ibuswaylandim.c` and a desktop to test it on |
| Counting the forgets that are not counted today toward the move to preedit (a view that no longer ends with the word, a `Reset` with no view after it, a changed view after a `Reset`, a selection that takes the first view row with nothing in flight) | B2's table showing a field where they turn the rules off with nothing said: a GTK 3 entry with inline completion through the IBus module, an address bar or a Qt inline completer that reports its selection in a second view, a field that rewrites typed text, Firefox if its `Reset` is not settled before the next key. It needs a way to tell the user's own clicks and selections from the field's in every client |
| Qt's cursor read as UTF-16 units | B2's table showing Qt fields going to preedit after an emoji |
| A second engine with `<layout>default` | a request from a user of another Latin layout |
| IBus 1.5.26 (Ubuntu 22.04) | a request; then a key that ends a word is committed with the word instead of passed |
| Rules in XIM clients (off since B1, §2.1): a preedit drawn by the daemon in its panel, or the word and the key that ends it committed together, with the rules off before Return, Tab and arrows | a request for an XIM program, and an order of commit and key that holds through the bridge |
| A Fcitx5 engine | a way to host an engine out of process in Fcitx5, or the user lifting "100% Zontan" for a shim |
| A run-policy grant for a socket named at start | the spike of §4 failing, or a second program that needs one |
| The autocomplete fix on Linux (`Press` before `Replace`) | an application in B2's table where inline autocomplete breaks typing, and an order of forwarded key and commit that holds there |
| What `KeyEvent.code` means on Linux | the route A note |
| The `std.desktop` Linux backend | §3.4 |
| A settings window on Linux | a system webview reachable without C libraries, or a request for a page in the browser |
| Reporting the GNOME Shell `reapply()` bug | the user's yes (an outward step) |

## 10. Review record

First review, 2026-12-08, by a separate agent that read upstream source (ibus, gnome-shell, mutter, GTK 3.24,
ibus-bamboo, libX11 Compose, xkeyboard-config). Thirteen findings, all taken:

| Finding | Change |
|---|---|
| `SetCursorLocation` as a click forgot the word after every letter | not a click; `Reset` neither (§3.1) |
| IBus gives the modifiers held before the event | the held-after rule; focus changes disarm the chord |
| `ContentType` and `FocusId` are properties | `Properties` rows, `SetCapabilities`, a minimum IBus version |
| Passed keys, forwarded keys and commits do not keep their order | the typing model of §3.1: erase only on a fresh view, preedit without one, no forwarded key. The review proposed committing every letter instead; that puts two commits in one `done` under mutter when keys come in a burst (§2.3), so plain letters stay keys |
| `RegisterProperties` is read once | `UpdateProperty` for changes |
| The stall bound is the daemon's 15 s, and a stopped process runs no watchdog | the real bound and the way out; no watchdog |
| No policy left `fs` open too, and the list hides that the program reads keys | §4: two programs, a policy, spiked in B1 |
| Owner requirements lost on GNOME Wayland were not listed | §6 point 4 |
| The macOS code space for every platform was premature | moved to the route A note |
| "Sees keys that never pass through evdev" stated as fact | "should; not tested" |
| Compose order of the dead keys | circumflex before dot below |
| Install and address rules | root once; bus address rule (taken out 2026-12-10, §3.1) |
| Internal slips | §6 not §8, B0 in a container, numbering of key codes, B-1's clock, per-context records, uppercase cases, releases, the check tool in Zontan, D-Bus limits |

Second review, 2026-12-09, by a separate agent on the top model tier (with one sub-agent on the large tier for the other clients), which
read upstream source at the commits named in §2.3 and the ZTKey sources. It confirmed the choice above (letters stay
keys; no commit per letter) and the protocol shapes and constants of §3.1. Fifteen findings, all taken:

| Finding | Change |
|---|---|
| Blocker: the remembered tail went stale at a mouse click, a paste or an English stretch, and the next word that needed an edit came out as typed | no tail: the view is checked against the typer's shown word; `waiting` holds only what is in flight; a view that no longer shows the word forgets it |
| "A view has arrived" cannot choose the form: the daemon sends no view that equals its last one | the form follows the capability bit, the client name and the Shell version |
| GNOME 46 and 47: a misplaced delete ends the session; Ubuntu 24.04 is in the supported range | preedit form on Shell older than 49; §6 point 9 |
| Shell 49 and later forget the text at a click and drop the delete but keep the commit | `reset_seen`: no edit with a delete between a `Reset` and the next view |
| The daemon replaces the keyval through the engine's keymap; the component file was not specified | the file, its names, `<layout>us</layout>`; §6 point 8 |
| A stalled engine loses keys under GNOME Shell | §3.1, §2.3, §6 point 4, B2's case |
| No way out when views never confirm | the move to preedit after two refusals; `form preedit`; words with two edits in a row in the tests |
| The Linux kernel layer cannot narrow unix sockets; an engine can type anything | §4 and §6 point 3 say so; link length, two sessions, `show_output` |
| Protocol: `Destroy` is on Service, `ActiveSurroundingText`, `FocusId` as a plain boolean, `GetAll` at once, no `SetCursorLocationRelative`, `InputMode` drawn as a row, the underline attribute, modifier rows that overlapped, keys such as AltGr and Num Lock | the calls table, the modifier table, the properties paragraph, the preedit paragraph |
| A mode switch or a menu pick inside a preedit word; no rules in a client without preedit; passwords at a terminal prompt; when the Shell leaves IBus sources | a row of the preedit table; §6 point 4; §4 |
| Hand edits were read only at `Enable`, once per session | read again at focus in |
| GTK 3 on Wayland and Firefox report no selection | a known limit and two rows of B2 |
| Tests: the container terminal, a pass rule for bursts, no case through mutter, missing B2 rows, how the daemon learns of the component | §3.3, §7 |
| Address rule (taken out 2026-12-10, §3.1); `<exec>` as a shell line | §3.1 |
| Wording: which programs share the Shell's context, GTK 4 before 1.5.29, the chord and compositor shortcuts, `encode`'s serial | §2.3, §3.1, §3.2 |

The choices made while taking them, not the reviewer's: `waiting` as the one thing an edit waits for (the reviewer
asked for the shown word as the check and a memory of the last passed key), forgetting the word when a view arrives
that no longer shows it, the count of two refusals, `form` with two values, the grey `InputMode` row, the Shell
version as an argument from the starter. The third review read these.

Third review, 2026-12-09, by a separate agent on the top model tier (two sub-agents on the large tier for IBus constants and for the Qt,
Chromium, Firefox and terminal clients), which read the sources of the second review plus the IBus files at tags
1.5.26 to 1.5.32 and traced the typing rule key by key per client. It found the rule holding at the speed of a hand
in GTK 3 on X11, GTK 4 and GTK 4 under the Shell (the fourth review found cases it missed there: selections and
inline completion), and the constants right. One blocker, seven major and ten minor
findings:

| Finding | Change |
|---|---|
| Blocker: `refused` went back to 0 at every allowed edit, so it never reached 2 in Qt on Wayland, which shows an edit of the engine only at the next change: every word with two edits in a row came out wrong, for good | `refused` counts from focus in; a key that arrives before the view of the engine's own edit demotes the context at once; a Qt check on the test machine in B1 |
| The daemon does not replace the keyval (`use_sys_layout` is always true); the desktop applies `<layout>` | §2.3, §3.1 and §6 point 8 rewritten; `us` kept, for another reason |
| `reset_seen` held back every client, and Firefox sends `Reset` while typing | it counts in the Shell's context only |
| The capability bit of untraced clients was trusted; terminals do send a purpose; a terminal can inherit another widget's text inside one Wayland surface | the erase form for traced client names only; the terminal purpose gives preedit |
| A cursor past the text (Qt counts UTF-16 units) would abort the engine at `slice` | cursor and anchor cut to the text's length; a test; a row of B2 |
| A view that forgets the word is silent; a selection reported with the caret at its far end turned the rules off | `before` stops at the earlier of cursor and anchor. Counting forgets toward preedit was not taken: with that change no traced client needs it, and it would need a memory of clicks in every client (§9) |
| State at focus in and at form changes was implicit; capabilities arrive after `FocusInId` | the form is chosen at each word start; what a form change clears; demotion lasts until focus out |
| The container entry (`zenity`) is GTK 4, so the GTK 3 path was not run; the pass rule did not allow `viêtj` | two entries; the pass rule; "left as typed" reworded |
| Minor: the first focus is a plain `FocusIn` on 1.5.27 to 1.5.31; `<exec>` is not a shell line; which XIM styles get a preedit; GTK 4 on 1.5.26 breaks the order at a word end; `Reset` in the preedit form outside a click; Shell 51 ignores the underline; no PIN purpose under mutter; limits without a row in B2; Qt's plugin traced; missing unit cases | §2.3, §3.1, §3.3, §4, §7. Picked for 1.5.26: not served (§9). The off form stays for XIM clients without the preedit bit (§9) |

The choices made while taking them, not the reviewer's: demotion at any key that arrives before the view of the
engine's own edit (the reviewer proposed it at the refused edit, which leaves a word wrong before each move),
refusals for `reset_seen` left out of the count, `us` kept as the layout, hiding the preedit at a `Reset`.

Fourth review, 2026-12-09, by a separate agent on the top model tier (three sub-agents on the large tier for Qt, for Firefox and the
terminals, and for the constants), asked to re-read the rule the third review changed. It traced the rule per
client again, found it holding at the speed of a hand in GTK 3 on X11, GTK 4 through the IBus module, GTK 4 under
Shell 49 and 50 and Qt's IBus plugin, and confirmed nearly every fact of that revision. Not ready: one blocker,
five major and six minor findings:

| Finding | Change |
|---|---|
| Blocker: a GTK 4 field that completes inline under the Shell selects its completion with the cursor at the far end and sends no view; the next edit doubles a letter. And "the earlier of cursor and anchor" was wrong for GTK, which deletes at its cursor | `before` ends at the cursor; a view with the cursor after the anchor forgets the word; the invisible completion stays, as a named limit and a pick in §6 point 6; rows in B1 and B2 |
| `GtkEntry` and `GtkText` report no selection through the IBus module, so a word selected with a double click looked unchanged and a tone key edited around the selection | a `Reset` with no view after it makes the next key start a new word, in every client of the erase form; the gap that stays (another copy of the word) is a limit and a row |
| From mutter 51 with GTK 4 no view shows the caret after a click | the same `Reset` rule; `reset_seen` no longer holds an edit back, it forgets the word (the reviewer proposed forgetting at the `Reset` itself in the Shell only) |
| The preedit form does not keep the order of a word and its end key in a burst, and it is where burst typists are sent | stated as a limit with ibus-unikey's same behaviour (§2.3, read in source); the pass rule for preedit bursts; the remedy in §9 |
| Demotion at the first key that outruns the engine's own edit is one event with no way back; one stall of an application does it | the outrun is counted with the refusals toward 2, so one that harms nothing is forgiven |
| "The clients traced" hid that the Shell's context is every Wayland client that reports text | the decisions row, §3.1, §6 points 6 and 9 |
| Minor: hide a preedit by an empty `UpdatePreeditText` (the 1.5.29 GTK 4 client drops `HidePreeditText`); the plain `FocusIn` is the first engine object after the daemon starts, not each; the count never went back, so a long document ended underlined; fact wording (mode 2 inferred, the button handler GTK 3 only, why the bit is absent at focus in, `default`, terminals, zenity and yad); prose open to two readings (the form before the first word, the key that demotes and starts a word, the text of Enter and Tab, a fresh focus per container case); Qt's IBus plugin has one context per application | §2.3, §3.1, §3.3, §7; a pardon after 64 edits shown in time |

The choices made while taking them, not the reviewer's: one `Reset` rule for every client of the erase form
instead of one for the Shell (it rests on Firefox sending its `Reset` before the view of the next key, which the
fifth review traced); any selection under the Shell forgets the word, because Qt behind it drops the edit and the key; an
outrun and a refusal at the same key count as two, so `aas` in Qt on Wayland still demotes at once; the pardon and
its 64; accepting the doubled letter instead of the preedit form for the Shell's context; no commit of the end key
in the preedit form. A narrow re-read of these followed (below).

Fifth review, 2026-12-09, a narrow re-read by a separate agent on the top model tier (two sub-agents on the large tier, for Firefox's
order of `Reset` and view and for Qt). Asked whether the rule of the fourth revision can lose, double or move a
letter and whether §6 rests on right facts. It found no new way to lose, double or move a letter in the clients
traced, the `Reset` rule holding in every erase client (Firefox on X11 now traced), no false pardon, and the six
choices above sound or defensible, the doubled letter to be looked at again after B1's first cases. Not ready: one
blocker, one major and five minor findings, all taken:

| Finding | Change |
|---|---|
| Blocker: the facts behind §6 points 4 and 6 were wrong twice. Inline completion is off in a Save dialog's name field (it is the location entry of an Open or Select-folder dialog), and after a typed key GTK does send the text with the completion in it; only a completion that follows an input-method commit is silent | §2.3 corrected; a new view row: a changed view with nothing in flight that still ends with the word forgets it (the reviewer's candidate), which removes the typed-key half and the "other copy of the word" gap; §6 points 4 and 6, the Status and the glance row reworded; B1's first cases and B2's rows changed |
| Major: a selection reported after every letter forgot the word at every letter and nothing was counted, so the rules went off with nothing said; the sentence that said otherwise was false | the first view row counts while something is in flight (the reviewer's rule); the sentence rewritten; the cases that stay silent listed as limits, each a B2 row |
| "Twice" where the rule says once: a key that outruns the engine's edit and needs one itself counts 2 | §3.1, §6 point 4 |
| Qt's IBus plugin does call `FocusIn` at a move between fields (the daemon ignores it) and sends `Reset` at every such move and at Return | §2.3; the limit rewritten: the `Reset` rule covers the move |
| "One wrong letter" in some places, "two places" in others | one place, and an unverified `QTextEdit` case as a B2 row |
| Prose two implementers would code differently: `form` before the first word start; `demoted` against the pardon | `form` is `Off` from focus in to the first word start; `demoted` is a flag only focus out clears |
| Firefox was still "not traced" | §2.3, §3.1, §3.3, §9 |

The choices made while taking them, not the reviewer's: the count on the new view row and none after a `Reset`
(the reviewer proposed only forgetting; without a count a field that completes after every typed key would lose
its rules with nothing said); `form` set to `Off` at every focus in and focus out instead of a stale form; keeping
"accept" for the letter that stays; leaving the silent cases as limits instead of counting every forget. Found
while writing the first-row count down, not by the reviewer: it catches a selection only while a key is in flight,
so a field that reports the letter first and the selection in a second view stays silent (§3.1 limits, B2 rows; the
sixth pass narrowed this to the Shell and to a cursor at the later end).
Not read again by the reviewer: the Firefox timing in a content process and two Qt line claims, which are its
sub-agents' readings.

Sixth pass, 2026-12-09, a short check by a separate agent on the top model tier (one sub-agent on the large tier for Firefox) of the
two counting rows the fifth revision added. Nothing run. It found that both rows only forget the word and count, so
they bring no new way to lose, double or move a letter; no false count that reaches 2 in ordinary use; and the
worked examples following from the rule as written. One blocker, of the kind "a fact of §6 is wrong" and older than
the two rows, and five minor findings, all taken as text. No rule changed:

| Finding | Change |
|---|---|
| Blocker: §6 point 4 named one place for a wrong letter, and there is a second. The GTK 4 client of the IBus module asks the view of a passed letter only at the next key event, after an inline completion: when the completed text ends with the letters typed the view confirms the key and the next edit lands on the completion (`aâ` for `â`), otherwise an edit is refused and counted. "Nothing is counted" held for the GTK 3 client only | §2.3; the limit names two places; the Status, the glance row, §6 points 4 and 6; a case of B1 and B2; the rule that would remove it is a row of §9 |
| "At most twice" had a hole: a silent completion exactly as long as the delete leaves no selection and nothing is counted | the bound dropped (§3.1, §6 points 4 and 6); a case of B1 |
| B1's `aas` and `ân.doc` case fires the typed-key half first when a name starts with `a` | the folder holds no such name |
| A view between the engine's delete and its commit can confirm early; the view after the commit then counts once | a sentence at the limit of the older view; a case of B2 |
| Qt's IBus plugin sends no `Reset` at a click, so the fourth row would count two of the user's own mouse selections; two sentences said a selection in a second view is never counted | the sentences corrected. The two mouse selections did not hold (below): only a click behind another copy of the word counts; a row of B2 |
| Fact wording: GTK 4 on Wayland sends its text at every commit and after a delete too; a Save dialog's prefix is selected like a completion; when Firefox sends its `Reset`; more places where a Qt line edit resets | §2.3 |

The choices made while taking them, not the checker's: text only for the blocker (the checker also named a rule; a
rule needs its own trace per client, the case needs a completion that ends with the letters typed, and the letter
is in plain sight), and dropping the bound instead of adding a rule for the silent case. Of the places where a Qt
line edit resets, `clear`, `undo`, `redo` and `setText` were read again while applying; the checker also named a
delete of the selection, where the line control emits a signal that nothing in the line edit connects, so it is
left out. Not checked by this pass: GTK 3's widget code and completion,
whether Qt's text widgets send views at states in between, Firefox's commit path for an edit of the engine and its
timing in a content process, middle-click paste and drag and drop, and the GTK 4 client's modes in IBus 1.5.27 and
1.5.28.

A check of that revision's diff followed, by a second separate agent on the top model tier, asked only whether the diff
states the pass's findings rightly and agrees across sections. No rule was changed by accident. Two blockers and
seven minor findings, all text, all taken. The first blocker: the two mouse selections of the fifth finding are
not counted after all. Qt's line edit and `QTextEdit` send a view at the press (read: `QLineEdit::mousePressEvent`
and `QWidgetTextControlPrivate::mousePressEvent` through `updateMicroFocus`), that view forgets the word by the
fifth row, and the later views of the drag find no word; the limit, its line in §6 point 4 and B2's expectation
were taken back. The second: B1's `as` case stood in the folder with `area1` and `area2`, where the rule gives
`aá`; it now has a folder with `area1` only. Minor: where "`â`, a click, `aa`" counts (GTK 4 under the Shell),
"inferred" beside the order of completion and key event, the Save dialog's prefix in two lists, Firefox's `Reset`
in one sentence, the fifth review's record, "after every commit" in §2.3, and the Qt reset wording.

Found on the way, outside this design: `print` buffers when stdout is a pipe and `std.io` has no flush, so a line
protocol over stdout hangs (the spikes answered on stderr).

## Sources read and not opened

Read: §2.3 lists the readings with their commits ("Read in upstream source, nothing run") and §10 records the reviews;
neither is repeated here. By that account source code was read of IBus, GNOME Shell, mutter, GTK 3 and 4, qtbase,
Chromium, Firefox, VTE, kitty, foot, Alacritty, WezTerm, ibus-bamboo and ibus-unikey (§2.3, "Other engines"); §10 adds
libX11's Compose file and xkeyboard-config. §3.1 gave the bus-address steps "as `ibus_get_address` does it" and the
empty preedit at `Reset` as "what ibus-unikey does"; both were taken out on 2026-12-10. Documents: the D-Bus specification (§3.2), Fcitx5 documentation
("not source", §2.3). Run as black boxes (§2.1, §2.2): ibus-daemon, cage, keyd, Deskflow, GNOME Shell 50.1. §5 (B-1b)
said "their source not read" of ibus-bamboo and ibus-unikey while §2.3 lists both as read; corrected 2026-12-10.
fcitx5-lotus is cited through its pull request 338, "not read again". Not opened, as the note states: GLib (but a
session's scratch folder of 2026-12-09 held GLib's `gdbusserver.c` at three versions and three other GLib files, found
and deleted 2026-12-10; the phrase "which an older GLib gives", dropped from §3.1 the same day, may have come from them),
gnome-desktop's `XkbInfo` ("was not read"), GNOME Shell issue 6518 ("not read"), GTK 3 completion and file chooser code
and GTK 3 on Wayland, Qt before 6.7 ("older not read"), and the IBus 1.5.27 and 1.5.28 GTK 4 client modes (for
completion). Also not read, in the note's words: "Nautilus's own entries and the portal's dialog" (§3.1, on completion
in the file chooser); "what Firefox's delete does around a selection" (§2.3, Firefox row), and when a content process
stores the range, which was "read by a sub-agent of the fifth review and not read again"; and, in §10, "the Firefox
timing in a content process and two Qt line claims", which the reviewer did not read again and which are its
sub-agents' readings. zenity and yad: the note says neither is in the clones ("`ldd` in the image decides"), and its
only source for zenity is "zenity's build files, from memory" (§2.3); `yad` is "taken as GTK 3" with no source named.
Section added 2026-12-10 from the note's text and its commit messages. Decided by the user the same day
([sources](../sources.md) §4.2): the readings stay recorded, every row of §2.3 is a hypothesis until its stage
confirms it in a run, and the bus lookup is written again from runs. It was, the same day, by a session that never saw the
old text or code: from the `ibus` package's man pages and `--help`, the comment `ibus-daemon` writes at the top of its
bus file, `strace` of `ibus address` and `ibus-daemon`, the runs of ZTKey's `tools/linux/bus_lookup.sh` (§3.1,
"Finding the bus"), and the runs of its review (large tier, bound by the same rule); no source code was opened.

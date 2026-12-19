# SMC keys on macOS, and Zattery, a charge limiter written in Zontan

Status: APPROVED by the user 2026-12-16 (the ten points of §10 as written), on branch `smc-charge` (from main
1e686751). Stage 0's read-only part DONE 2026-12-16 on branch `smc-spike` (never merges): rows 1-3, 10-12 and 18 of
§11 measured. Its write steps DONE 2026-12-17 with the user at the keyboard (rows 2, 4, 9, 13, 14, 15): the firmware holds the band by itself, writes need root, every bound of §4.1 is taken, the system's Charge Limit is a separate mechanism; the keys were restored to 70, 80, on. Stage 0 is DONE. Stage 1 (`std.smc`) DONE 2026-12-18 on branch `smc-std`, bars 1-3 and 5 in §6; Z1 is next.

Why: the user asked on 2026-12-15 for a program that keeps a plugged-in MacBook inside a range of battery percent,
"viết bằng zontan và không được dính license của bên khác" (written in Zontan, carrying no licence of any other
party), named it Zattery, and added the same day: "có chức năng maintain như battery, không sạc trong khoảng % pin"
(no charging inside a range of battery percent). On Apple silicon the charge limit is set by writing keys of the
System Management Controller (SMC), which a process reaches through IOKit. No Zontan program can: there is no FFI,
and a library has no `std.native` ([subdir-import](subdir-import.md) §6), so only the core can give it. That is the
rule for a new std module ([direction](../direction.md) §8: std takes what code outside the repository cannot
write), and the second use of it for a macOS interface after [desktop-shell](desktop-shell.md).

What it does not do: no `extern`, no general IOKit door, no battery API in std. std gets two functions that read and
write one SMC key. What a key means (which key is the charge limit on which Mac) stays in the program, outside the
repository (§4).

Every design point was decided for agents; the reason follows the pick. §10 lists what is expensive to reverse.

## Decisions at a glance

| Question | Decision |
|---|---|
| Build it at all, when macOS 26.4 has its own Charge Limit | yes: the system's setting stops at 80% and resumes at a fixed distance; the user asked for a band with both bounds chosen (§2) |
| Where the capability lives | one std module, `std.smc`, `preview`; every IOKit call is in one runtime shim the compiler emits |
| Surface | `read_smc_key(key)` and `write_smc_key(key, data)` on four-character keys and `Bytes`; no handle, no key list, no battery function |
| Effect | one new effect, `smc` |
| Run policy | `--allow-smc[=<keys>]`: a listed key may be read and written, a bare flag means every key; with `--allow-run` it is a usage error |
| OS sandbox | one more rule, the SMC user client class, only in a binary that reaches `std.smc` and holds the grant; the kernel layer cannot filter by key |
| Root | reads need none, writes need root (read, §11); that is the system's layer, as file permissions are |
| Other targets | both functions return `Err(SmcUnavailable)`; no new diagnostic, no reference session |
| macOS boundary | libSystem, the libraries of `std.desktop`, and for this module only: IOKit, six functions |
| Programs that do not reach it | byte-identical on every target |
| Zattery | its own repository: a command line program, a root helper, a menu bar item and an installer, each a Zontan binary with its own embedded policy |
| The band | `zattery hold [<lower>] <upper>`: charging stops at the upper bound and does not start again above the lower one; the firmware holds it, the two bounds are two firmware keys |
| Asking the root helper | a one-line file the user owns in a directory root owns; the helper has no socket and no `net` |
| First backend | the firmware limit only, the one this Mac is taken to have (§11 row 3) |

## Sources read and not opened

Read, 2026-12-15:

- Apple's support article 102338 (published 2026-04-06), on the Charge Limit setting of macOS 26.4 (§2).
- Apple's developer documentation pages of `IOServiceMatching`, `IOServiceGetMatchingService`, `IOServiceOpen`,
  `IOConnectCallStructMethod`, `IOObjectRelease`, `kIOMainPortDefault` and `kIOMasterPortDefault` (§3.4; the last
  by the review of this note). The page of `IOServiceClose` did not load (404 at the address tried, twice) and was
  not read: its one-argument form is an assumption stage 0 checks.
- `man launchd.plist` on the development Mac (§4.5).
- The symbol names in the SDK's `.tbd` stubs of IOKit and libSystem (names only, §3.4).
- This repository's code and notes.

Measured as black boxes on the development Mac (Mac16,8, macOS 26.7.3): `ioreg`, `pmset -g batt`, the string table
`BatteryUI.loctable` of the system's `PowerPreferences.appex` (the strings of §2), and one line of the log that an
installed third-party charge limiter printed (§11, row 3).

Another project's code, read outside the reader session of [sources](../sources.md) §4: the analysis session of
2026-12-15 read the source of `github.com/actuallymentor/battery` (MIT), branches `main` and `v2/swift`, before the
user asked for a clean build. Kind *code* in the terms of [sources](../sources.md) §4.2. What follows that reading
is the "Read" column of §11 rows 1 to 9, the meaning of two words in row 3's log line, and nothing else: the SMC
service name, the record layout, the sub-commands, the meaning of the charge keys and that writes need root. Each
is a hypothesis until its row is measured; code may rely on a row only after that. No structure, name, command
word, help text or wording of that project enters this note, `std.smc` or Zattery: the commands, the file protocol
and the install steps of §4 were designed here. One step order is the exception, and the user decides it with the
row below: row 4 records the order in which four key writes were reported to work. It is kept as a fact about the
firmware, stage 0 measures whether the firmware refuses another order, and the helper's own order follows from a
rule stated in §4.4, not from the report. The user
named the band feature by that project's word ("maintain"); only the behaviour the user described is taken, and the
command word is `hold`. The session's scratch clone was deleted on 2026-12-15. Copies that remain on the
development Mac and are not read by any session: everything under `/usr/local/co.palokaj.battery`,
`/Applications/Battery.app`, and the saved tool results of session `81a278a4-3b52-477b-bc26-0ab0fe5cc38e`.
Proposed row for [sources](../sources.md) §4.2, decided by the user with this note (§10 point 7): "recorded; each
fact is a hypothesis until a run confirms it; no structure enters code; the write order of row 4 is kept as a
firmware fact and measured in stage 0".

Not opened: the code of any other SMC tool or library, Apple's published kernel and IOKit sources, the SDK's
header files. The SMC record layout has no vendor document that was found; it rests on the reading above and on
stage 0's probe. Whether the commands and the file protocol of §4 resemble that project's could not be checked by
the review of this note, which is bound by the same rule; they were designed from the user's description of the
behaviour.

## 1. What such a program needs

| Need | macOS interface | Zontan today |
|---|---|---|
| Read and write an SMC key | IOKit: the service matched as `AppleSMC`, one struct call | missing: IOKit is not bound, the sandbox profile allows one IOKit client only (`lib/std/sandbox.zt`) |
| Run as root from boot | a LaunchDaemon file and one `sudo` | `std.fs` writes the file, `std.process` runs `launchctl` |
| Let the user's programs ask the root helper | any local channel | `std.fs` (chosen, §4.3); `listen_unix` exists too |
| A menu bar item | `std.desktop` | stages 1 to 4 merged |
| Battery state (percent, charging or not) | the `AppleSmartBattery` registry entry, or `pmset` | not through `std.smc`; §4.7 |

The development Mac is taken to have the three firmware-limit keys and one adapter-cut key, and none of the
charge-inhibit keys: that rests on one log line of another program (§11 row 3) until stage 0 reads each key's info.
If it holds, the firmware limit is the one backend that can be verified here.

## 2. Options

| Option | Verdict |
|---|---|
| A. Write nothing: System Settings > Battery > Charge Limit (macOS 26.4, Apple silicon) | not enough for the request. Apple's article: a limit "between 80% and 100%"; charging resumes when the level "drops more than 5%"; the Mac "will occasionally charge to 100%". No bound below 80, no chosen lower bound. It stays the right answer for a user who wants 80 to 100 and no band. `zattery off` is meant to hand control back to it; whether zeroed keys do that or erase the system's own limit is row 15 |
| B. Zattery, with the SMC reached by a helper in C or Swift | refused by the user: the source is Zontan |
| C. `extern` in user code | stays rejected ([direction](../direction.md) §6.1) |
| D. A general `std.iokit` (match a service, open a client, call a method) | rejected: every driver's user client becomes reachable by one grant, and the sandbox rule could not be one class |
| E. A battery API in std (`set_charge_band`) | rejected: std would carry which key means what on which Mac, facts that change with firmware and that this project can verify on one machine |
| F. `std.smc`: read and write one key, the meaning of keys outside | chosen: the smallest thing the core alone can give, and other SMC programs (sensors, fans) need nothing more |
| G. Reaching the SMC by raw Mach messages, no IOKit | rejected: an undocumented wire format for the same reach |

## 3. The design

### 3.1 `std.smc`

```
module smc

pub enum SmcError {
    SmcUnavailable,
    NoSuchKey,
    BadKey,
    WrongSize(Int),
    TooLarge(Int),
    NotGranted,
    NeedsRoot,
    SmcRefused(Int),
    SystemRefused(Int),
}

pub fn read_smc_key(key: Str) -> Result[Bytes, SmcError] uses smc {}
pub fn write_smc_key(key: Str, data: Bytes) -> Result[Unit, SmcError] uses smc {}
```

- A key is exactly four bytes, each in `0x20..0x7E`; anything else is `BadKey` before any system call.
- The names carry `smc`: `std.io` already has a `read_key` (a key of the keyboard), and variant names are shared
  by a whole program.
- `read_smc_key` asks the key's size, then reads that many bytes: the `Bytes` returned has exactly the key's size.
- `write_smc_key` asks the key's size first: `data` of another length is `WrongSize(size)` and nothing is written.
  std never pads and never truncates. A key whose size is above 32 is `TooLarge(size)`: the record carries 32 data
  bytes.
- `SmcUnavailable`: the machine has no `AppleSMC` service (a virtual machine, as on hosted CI) or the target is not
  macOS (§3.5). `NoSuchKey`: the SMC does not know the key. `NotGranted`: the run policy does not list the key
  (§3.2); the runtime also prints the `zontan: denied` line of [capabilities](../capabilities.md) §6, which names
  `--allow-smc=<key>`. `NeedsRoot`: the system refused a write because the process is not root. `SmcRefused(code)`:
  the call went through and the SMC's result byte was another non-zero value. `SystemRefused(code)`: matching
  succeeded and IOKit refused the open or the call, with its return code; a child of a sandboxed program whose
  inherited profile lacks the rule lands here ([sandbox](../sandbox.md) §3.6: a child keeps its parent's
  profile). Which codes mean `NoSuchKey` and `NeedsRoot` is measured by stage 0 (§11 rows 9, 10), not taken from
  another project. As built (stage 1): the intrinsic answers 0 when the call went through, -1 when there is no
  service (and on every other target), -2 when the run policy refused the key; any other value is IOKit's
  `kern_return_t` of the open or the call. `0xE00002C1` on a write is `NeedsRoot`, every other non-zero answer is
  `SystemRefused(code)`. After a call that went through, result byte 132 is `NoSuchKey` and any other non-zero
  result is `SmcRefused(result)`.
- No handle. Each call opens the connection, makes its struct call and closes: three reads a minute do not need a
  kept connection, and a value that cannot leak needs no rule. The cost of a call is measured (§6 bar 3).
- Bytes in, bytes out. std does not decode a key's type: the program knows what it asked for.
- The module is `preview`. What its `stable` would wait for is in §10 point 3.

### 3.2 Effect and run policy

- SPEC §7 gains `smc`. No existing program changes meaning ([direction](../direction.md) §6.4): the name is new in
  the effect position only.
- `--allow-smc[=<keys>]`. A listed key may be read and written; a bare flag means every key. An item that is not
  four bytes in `0x20..0x7E` is a usage error; a key that contains a comma can be reached by the bare flag only.
  Read and write are one grant: no program needs them apart yet (§3.6).
- The static gate (E0302) covers `smc` without the flag, and the manifest carries one `allow-smc <key>` line per
  grant (`allow-smc *` for the bare flag), so `zontan effects ./zattery-helper` prints the three keys the root
  helper can touch.
- The key list is checked in the runtime, at the wrapper of the one intrinsic (§3.4), as every other grant is
  ([capabilities](../capabilities.md) §4.8). An unlisted key is `Err(NotGranted)` and no system call is made.
- `--allow-smc` together with `--allow-run` is a usage error: a child process keeps the sandbox profile and its
  SMC rule, and no key list binds a child. The window's rule was let through with that caveat written down
  ([sandbox](../sandbox.md) §3.6); here a root child could write any key, so the pair is refused until a program
  needs it. Zattery's binaries are split so that none does (§4.2).
- What the grant means for the reader of a manifest: with root, `smc` over every key is the power to change how the
  machine charges, cools and powers itself. `lib/doc/std.smc.md` says so in its first paragraph and tells the
  writer to list keys.

### 3.3 Sandbox

- macOS: a binary that reaches the `smc` intrinsic and whose policy holds an `smc` grant gets one rule appended to
  whichever profile it runs under: `(allow iokit-open-user-client (iokit-user-client-class "AppleSMCClient"))`.
  The class name was read from `ioreg` (§11 row 11). Whether opening needs a second rule under `(deny default)` is
  measured the way the window's rules were: from the denial log, then dropping rules one at a time (stage 0).
- Every other binary keeps today's profile, and the test that pins "nothing else of IOKit" stays as it is.
- The kernel cannot filter by key: under the rule, native code in the process could reach every key. A Zontan
  program has no native code of its own; code reached through a memory-safety hole in the runtime would have this
  reach. [sandbox](../sandbox.md) says so beside the rule.
- Linux: no rule. There is no SMC to reach.

### 3.4 Runtime

- **Imports**, for a program that reaches `std.smc` only. From IOKit
  (`/System/Library/Frameworks/IOKit.framework/Versions/A/IOKit`): `IOServiceMatching`,
  `IOServiceGetMatchingService`, `IOServiceOpen`, `IOServiceClose`, `IOConnectCallStructMethod` and
  `IOObjectRelease`. The Mach-O writer already emits one load command per library reached, and `std.desktop`
  already binds functions and data symbols of other frameworks (`compiler/desktop.zt`). Nothing new from libSystem:
  the runtime already keeps the task's port (`compiler/rt.zt`).
- **The main port** argument of `IOServiceGetMatchingService` is passed as 0: Apple's page of
  `kIOMasterPortDefault` says a null port means "use the default". So no data symbol is bound and the floor stays
  macOS 11, as for every Zontan binary. If stage 0 sees 0 refused, the fallback is binding `kIOMainPortDefault`,
  which exists from macOS 12 and would raise the floor of programs that reach `std.smc` (§11 row 12).
- **One intrinsic**, std-internal: it takes an 80-byte record and returns the 80-byte reply or the step that
  failed with the system's code. It matches the service (`IOServiceMatching("AppleSMC")`, whose dictionary
  `IOServiceGetMatchingService` consumes), opens it for the task (connection type 0), releases the service, makes
  one struct call (selector 2, 80 bytes each way), and closes. The whole shim is a critical section of the task
  (`TASK_CRITICAL`, [d1-threads](d1-threads.md)): `stop` redirects a thread anywhere outside one, and a thread
  abandoned inside IOKit would leak the connection or hold a lock of the system's allocator. A test stops a task
  that loops on `read_smc_key` (§5). Both records live on the shim's stack; the
  reply is copied into a fresh `Bytes` of exactly 80.
- **The record layout is Zontan code** in `lib/std/smc.zt`: pure functions build the key-info, read and write
  records and take replies apart, so the layout is tested on every host without an SMC (§5). `read_smc_key` is two
  intrinsic calls (key info, then read), `write_smc_key` two (key info, then write).
- **The check.** The intrinsic's wrapper reads the key from the record's first four bytes and compares it with the
  grants before the shim runs. Without a policy the wrapper costs one load and one branch.
- Everything is arm64 code emitted by `compiler/rt.zt`; there is no x86-64 macOS target.

**As built (stage 1, branch `smc-std`).**

- `lib/native.zt`: `smc_call(record: Bytes, reply: Bytes) -> Int uses smc` (std-internal, routed through the
  runtime as `archive_*` and `getenv` are), the intrinsic `sys_smc_call(record: Str, reply: Str) -> Int`, and
  `smc_reached() -> Bool`, a constant of the build.
- `compiler/ir.zt`: `smc_call` and `smc_call_result` join the routines of `fs_env_routines`; `smc_call`,
  `smc_call_result` and `checked_smc_call` join `policy_wrappers`, so a program that never reaches the call carries
  none of them.
- `lib/runtime.zt`: `Policy.smc` is a `Grant` read from the manifest's `allow-smc` lines. It is the struct's last
  field, so the other fields keep their offsets in programs that never reach `std.smc` (bar 1). `checked_smc_call` takes
  the key back from the record's bytes 3, 2, 1, 0 (the key is a little-endian word whose first character is the high
  byte), and on a miss prints `zontan: denied smc("bfE0"): not in --allow-smc=bfD0,bfF0` (or `needs
  --allow-smc=<key>` without a grant) and answers -2 with no system call. `seatbelt_rules` sets `smc` when the policy
  holds the grant and the build reaches the call.
- `lib/std/sandbox.zt`: `SeatbeltRules.smc`; `seatbelt_profile` appends the `AppleSMCClient` rule, so the desktop and
  window profiles get it too.
- `compiler/rt.zt`: the shim `_zontan_smc_call` (`darwin_smc_call`, 48 bytes of locals): matching, then
  `IOServiceGetMatchingService` with port 0 (a null service answers -1), `IOServiceOpen` type 0, the service
  released, the open's return code if non-zero, the struct call (selector 2, 80 bytes each way), the close, and the
  call's return code read as an unsigned 32-bit word. IOKit's six functions are imported only by a binary that
  reaches the call.
- `compiler/codegen.zt`: `smc_code` emits a constant -1 off `macos-arm64`; on it, `record_argument` (80) for the
  record and `written_record_argument` (80) for the reply refuse with -22 before the shim, the task port comes from
  the runtime's saved word (or `_task_self_trap` once), and in a build with tasks the call is wrapped in
  `critical_enter` and `critical_leave`. `asm.smc` is whether the user program reaches `smc_call`.
- `compiler/wasm_codegen.zt`: `sys_smc_call` is -1 and `smc_reached` is 0.
- `compiler/types.zt`: `smc` is the thirteenth effect; `compiler/web_gate.zt` gives E0303 its hint.
- `compiler/zontan.zt`: the grant kind `smc`, the key test of the flag and its usage error, the usage error with
  `--allow-run`, the E0302 hint, the usage text.
- One deviation from the design above: the shim reads and writes the caller's two 80-byte `Bytes` (length and
  writability tested before the call) instead of copies on its own stack. No system pointer becomes a value either
  way, and a reply buffer is made once per call by std.

The record, as read (§11 row 2): key at offset 0, a 32-bit integer whose most significant byte is the first
character; data size at 28, data type at 32, attributes at 36; result byte at 40 (0 is success), status at 41,
sub-command at 42, a 32-bit word at 44, 32 data bytes at 48. Sub-commands: 9 key info, 5 read, 6 write. A wrong
layout shows at the first read probe.

### 3.5 Other targets

On every target other than `macos-arm64` (Linux native, wasm) the intrinsic is a constant "no service", so
both functions return `Err(SmcUnavailable)`: the same value a Mac without the service gives. A web page
has no `smc` (E0303, as for every effect a page cannot have). `zontan check`, the gate, the flag and the manifest
behave the same on every host.

Rejected: a build error on other targets, as E0305 is for `std.desktop`. `SmcUnavailable` must exist anyway (virtual
machines), a program that handles it is portable, and the path gives a test that runs on every host. A reference
session is not built: an SMC has no events to script, and a program that wants its logic tested keeps it in pure
functions over the bytes (Zattery does, §5).

### 3.6 Not built, each with its trigger

| Thing | Trigger |
|---|---|
| A kept connection, or several keys in one open | a program whose measured SMC time matters (bar 3) |
| Read and write as two grants | a program that must read keys while running as root and must be kept from writing |
| `--allow-smc` with `--allow-run` | a program that needs both and a way to bind its children |
| Listing the SMC's keys | a program that cannot name its keys; the interface for it was not read from an allowed source |
| Battery state in std (percent, charging) | a second program that needs it; it is the registry, not the SMC, and a wider IOKit question |
| Sleep and wake events | a backend that the firmware does not hold through sleep (§4.7) |
| A reference session | a second SMC program, or an eval task |

## 4. Zattery, outside the repository

Listed so the std design can be judged against the real program. Repository `zattery`, never inside this one.

### 4.1 Behaviour

```
zattery hold 80        charging stops at 80% and starts again below 75%
zattery hold 70 80     charging stops at 80% and starts again below 70%
zattery off            no band: the system's own setting decides again
zattery status         the band the firmware holds now, and whether it is the one asked for
```

- The band is two numbers: `lower` and `upper`. One number is the upper bound, and the lower is 5 below it.
- Allowed: `upper` 50 to 100, `lower` at least 30 and at most `upper` minus 5. Every program that takes a band
  validates it the same way, the root helper too, so the worst a hostile writer of the request file can do is the
  band 30 to 50: a Mac on power that is not charged until it has fallen to 30%. Any process of the user can do the
  user more harm than that without Zattery, which is why the request needs no stronger proof of its sender (§4.3).
  The floor of 30 keeps a margin over reports that a limit under about 20% makes the firmware drain the pack (§11
  row 5); what the firmware itself accepts is measured (row 14) and the bounds narrow if it accepts less.
- The firmware holds the band: `upper` is key `bfD0`, `lower` is key `bfE0`, the switch is `bfF0` (§11 row 4).
  Zattery charges and discharges nothing by itself. So "no charging inside the band" is what the firmware does
  between the bounds, and that is the first thing measured with the user (row 13): with 70 to 80 written, a
  discharge of a few percent on battery, then power again, does the Mac stay without charging until 70? If the
  firmware charges back to the upper bound instead, the band this Mac can give is "stop at upper", the note
  returns to the user with that finding before stage 1 merges, and the charge-inhibit keys that would do more are
  keys this Mac does not have.
- A level above the band stays there while on power: Zattery does not drain. The adapter-cut key could; it is not
  built (§4.7).

### 4.2 Four binaries, four policies

| Binary | Runs as | `uses` | Embedded policy |
|---|---|---|---|
| `zattery` | the user, or root under `sudo` | `io, env, smc, fs, time` | `--allow-smc=bfD0,bfE0,bfF0`, read of the request directory, write of the request file |
| `zattery-helper` | root, a LaunchDaemon | `smc, fs, time` | `--allow-smc=bfD0,bfE0,bfF0`, read of the request directory, write of the state file |
| `zattery-menu` | the user, a launch agent | `desktop, fs` | `--allow-desktop`, read of the request directory, write of the request file |
| `zattery-setup` | root, once, under `sudo` | `io, fs, process, env` | none: it runs `launchctl`, `chown` and `zattery`, whose needs no profile of ours was measured for |

The helper also carries `--max-memory`. The root daemon has no socket, no `net`, no `process`: its manifest reads
"three SMC keys, one directory to read, one file to write", and under the OS sandbox the kernel holds it to one
IOKit client class, reads of that directory and writes of that file. The menu bar program never touches the SMC.
No binary holds `smc` and `process` together (§3.2).

### 4.3 Asking the helper: a file, not a socket

- Directory `/Library/Application Support/Zattery`, owner `root:wheel`, mode 0755. The installer sets both
  explicitly (`set_mode`, `chown`): `make_dir` alone follows the umask, and the parent directory is writable by the
  `admin` group.
- `wanted`: owned by the installing user, mode 0644, one line: `hold <lower> <upper>` or `off`. The user's
  programs write it in place (`write_file` truncates and writes, so the owner stays); the helper reads it.
- `applied`: owned by root, one line the helper writes when it changes: what it last applied, or why it could not.
  Once a minute the helper also sets the file's time (`set_modified`). The menu and `zattery status` call the
  helper not running when `applied` is older than three minutes.
- The directory is root's, so the user cannot replace `wanted` by a link or a pipe. The helper still trusts
  nothing: `lstat` must say a regular file, then `open` and `read_at(file, 0, 65)`, never `read_file`, which reads
  to the end of any file; more than 64 bytes, an empty file (a writer caught between truncating and writing), a
  line that does not parse or a band that does not validate all leave the firmware's band untouched and put the
  reason in `applied`. `std.fs` reports no owner, so the helper checks kind and size, not who wrote the file.
- What stands in for caller authentication is the file's owner: whoever may write `wanted` may ask. That is every
  process of the installing user, which is the population the request is for. Another user of the Mac uses
  `sudo zattery`.

Rejected for the first version: a Unix socket (`listen_unix`). It needs a second task (`accept` has no timeout and
the helper also re-applies on a clock), a stale socket after a crash cannot be removed under the policy (a unix
grant beneath a write grant is a usage error, [capabilities](../capabilities.md) §4.1), `std.net` has no peer
identity, and a root daemon would hold `net`. The file has none of the four problems and costs a delay of at most
5 seconds. Trigger for a socket: a command whose answer the caller must wait for, or whose harm validation cannot
bound.

### 4.4 The helper's loop

Every 5 seconds: `stat` of `wanted`. When its time changed, and once a minute in any case: read it, validate, read
the three keys, and write the keys only if they differ from the wanted band (the system or a firmware update can
clear the limit, §11 row 6). The helper's rule for a change: the firmware must never be switched on with a bound of
the old band beside a bound of the new one. So `hold` is switch off, both bounds, switch on, and `off` is switch
off, then both bounds zero. That agrees with the order row 4 reports; stage 0 measures whether the firmware
refuses another. The firmware is taken to hold the band through sleep (row 17, measured in Z1), so there is no
sleep or wake handling; the once-a-minute pass covers a band lost while asleep within a minute of waking. The
decision "given this line and these three key values, which writes" is one pure function, tested on every host.

`zattery hold` and `zattery off`: when `wanted` exists, write it and read the keys once a second for up to 10
seconds until they match, then print what holds; a helper that does not answer gets a message that names
`sudo zattery-setup install`. When `wanted` does not exist (no helper installed), write the keys directly:
`Err(NeedsRoot)` becomes "run it with sudo, or install the helper". The file wins whenever it exists, because a
helper would undo a direct write within a minute.

### 4.5 Install

`sudo zattery-setup install`: stop if another writer of the keys is installed (§4.6); copy `zattery-helper` to
`/Library/PrivilegedHelperTools` as a new file and rename it into place (a helper overwritten in place is killed
by the system, known from the native backend work); make the directory and `wanted` with the owners and modes of
§4.3 (the user from `SUDO_USER`, through `/usr/sbin/chown`: `std.fs` has no owner change); write
`/Library/LaunchDaemons/zattery.helper.plist` (`RunAtLoad`, `KeepAlive`, a background `ProcessType`; keys from
`man launchd.plist`); `launchctl bootstrap system`. From stage Z3 it also copies `zattery-menu` beside the helper
and writes `/Library/LaunchAgents/zattery.menu.plist`: a root-owned place, so root never writes along a path under
a user's home. `sudo zattery-setup remove`: `launchctl bootout` of both, delete `wanted`, run `zattery off` as a
child (with no `wanted` it writes the keys directly, as root), then delete the helper, the menu program, the two
plist files and the directory. It waits for no answer from the helper, so a dead helper cannot block it, and no
band stays in the firmware. No `SMAppService`, no bundle, no installer package. The label `zattery.helper` is cheap to change
until the first install on another person's Mac. Publishing for other people: [zattery-publish](zattery-publish.md).

### 4.6 Other writers of the same keys

- **The third-party limiter installed on the development Mac** owns the keys today. Any Zattery run that writes a
  key starts with the user's yes to stop it; no session stops, reconfigures or reads it otherwise. Stage 0 reads
  the three keys before its first write and writes those values back as its last step; the user then decides
  whether that limiter runs again until Z1, or System Settings holds the limit meanwhile.
- **The system's own Charge Limit.** Whether it writes the same keys was not measured when this was written; stage
  0 found it writes none of them (row 15, one slider move on 26.7.3). While a band is
  held, the helper re-applies it once a minute, so Zattery wins. `off` is meant to hand control back; if row 15
  shows that zeroed keys erase the system's own limit, `off` says so in its output and the user sets it again in
  System Settings. Whether the system's
  occasional charge to 100% still happens under a band is not known and is reported when seen.

### 4.7 Not built, each with its trigger

| Thing | Trigger |
|---|---|
| Battery percent in `status` and in the menu | a request; the system's own menu bar item shows it. The route would be `pmset` as a child of the menu program, which holds no `smc` |
| Draining to the band while on power (adapter cut) | a request, and the lid-closed behaviour measured first (row 7) |
| Charge inhibit keys, the MagSafe light | a Mac that has those keys to verify on (rows 7, 8) |
| A custom band typed into the menu | a request; the first menu offers a short list and whatever band is held, the command line takes any band |
| A top-up to 100% once | a request; today `zattery off`, then `zattery hold` again |
| A helper that the request file cannot wake at once, or whose asker needs proof of who asks | the socket of §4.3 |
| Other Macs | a second Mac to measure: every key here was seen on one model |

## 5. Tests

| What | How |
|---|---|
| Gate, flag, manifest | `tests/capabilities`, every host: `smc` without the flag is E0302; a malformed key in the flag and the pair with `--allow-run` are usage errors; `zontan effects` on a built binary prints the keys |
| The key list | every host: a program granted `bfD0` asks for `bfE0`, gets `NotGranted` and the `zontan: denied` line; on Linux the granted key gives `SmcUnavailable` |
| Record layout | unit tests in `lib/std/smc.zt` on the pure functions, every host: the bytes of a key-info, read and write record, and replies taken apart, sizes 1, 4 and 32, a size above 32 |
| Profile text | every host: the rule is present with reach and grant, absent with either missing |
| Real reads | `verify.sh --mac`, read-only: `read_smc_key` of the three band keys, plain and under `--sandbox`. On the development Mac each is `Ok` with the size of §11; elsewhere `SmcUnavailable` or `NoSuchKey` passes with a printed skip. A key that does not exist is `NoSuchKey` |
| Stop | `verify.sh --mac`: a task that loops on `read_smc_key` is stopped a few hundred times; the process's count of Mach ports does not grow and no later call hangs |
| The kernel layer | new: a C probe under a profile without the rule cannot open the client, under the rule it can. Today only the profile's text is tested (`lib/std/sandbox.zt`) |
| Writes | never in verify. Every write is a hand step with the user's yes (§9, §11) |
| Unchanged programs | every golden binary equal byte for byte before and after each stage |
| Zattery | parsing, validation, the helper's decision function and its refusals of a bad `wanted` (a link, 65 bytes, empty) as ordinary tests on every host; the real band is the hand list of stage Z1 |

As built (stage 1):

- `lib/std/smc.zt`, nine unit tests: the key test, the key-info, read and write records (sizes 1, 4, 32), sizes from
  key info and `TooLarge` above 32, a read reply cut to the key's size, result bytes 0, 132 and another, the call
  codes -1, -2, `0xE00002C1` on a write and on a read, any other code, and `BadKey` before any call. `lib/std/sandbox.zt`: "the SMC client rule is present only with smc set".
  `compiler/types.zt`: "smc is the thirteenth effect".
- `tests/capabilities`, every host: `smc_gated` (E0302), `usage_smc_key` and `usage_smc_key_short` (a key of five
  and of three characters), `usage_smc_with_run`, `smc_manifest` (`effects` and `effects --json` of builds with
  three keys and with the bare flag), `smc_not_granted` (`bfE0` and `zzzz` denied with their lines, `bfD` `BadKey`);
  Linux only: `kernel_linux_smc_unavailable` (a granted key is `SmcUnavailable`).
- `tests/smc_real/run.sh`, run by `verify.sh --mac` after `desktop_real`: eight reads (`bfD0`, `bfE0`, `bfF0`,
  `CHIE`, `zzzz`, plain and under `--sandbox --allow-smc`), a skip line where the Mac has no SMC; the stop case
  (`smc_stop.zt`: 350 tasks stopped inside `read_smc_key`, the process's Mach port count read with `top` before and
  after, then one more read must answer); the kernel layer (`open_probe.c` under `sandbox-exec`: without the rule
  the open fails with `0xe00002e2`, with it it succeeds). Negative control of the stop case: with the critical
  section taken out the port count went from 66 to 361 and the case failed.
- Not built: a test that a write lands. Writes stay hand steps (§9).

## 6. Bars

| # | Bar | Note |
|---|---|---|
| 1 | Programs that do not reach `std.smc`: byte-identical, all targets | checked per stage |
| 2 | Self-build time <= 1.01x, compiler suites unchanged | |
| 3 | One `read_smc_key` <= 1.0x a C program that makes the same calls in the same order (open, key info, close, open, read, close) | the C program is written here from Apple's documentation; the cost of opening per call is reported beside a C program that opens once, and decides the first row of §3.6 |
| 4 | The helper, idle: CPU time and wake-ups per day | reported. Expected under 2 seconds of CPU a day; above that the 5-second period grows |
| 5 | SPEC grows by one effect name; the module is taught by `lib/doc/std.smc.md` | |
| 6 | Binary size of the four programs | reported |

Stage 1 results (2026-12-18, branch `smc-std` against main b76f24f4, Mac16,8, load 3.5-5):

- **Bar 1, met with one recorded cause.** Every golden, perf, capability, probe and 200 fuzz program built by both
  compilers, opt, `--no-opt` and `--parallel-always`, on macos-arm64, linux-arm64 and linux-x86-64, plus wasm, web
  and the engine (5919 builds): 4121 byte-identical, 18 refused by main (the new sources), 1717 different. Of
  those, 1699 differ only in abort-site strings `runtime.zt:<line>:<column>`, because `lib/runtime.zt` grew by 31
  lines (on macOS also LC_UUID and the code signature, which follow from them); 249 of them also in the length word
  before such a string, whose line went from 4 to 5 digits. The 18 others are the three programs that extract
  archives (`s42-archives`, `perf-archive`, `capabilities-archive_paths`, opt and `--no-opt`, three targets):
  `extraction_policy` builds a whole `Policy` and now fills one more field, which moves the code after it; on two
  builds the text crosses a page (`s42-archives` macOS 818547 -> 835059 bytes, `perf-archive` linux-arm64 796000
  -> 861536). Accepted: avoiding it would need `Policy` without the field. A first run had `smc` in the middle of
  `Policy`, which moved field offsets in 265 net and archive builds; the field is now last.
  Not in that corpus: a macOS build that applies the Seatbelt layer (a policy given at build time) now also holds
  the rule's text (74 bytes) and `smc_rule`, whether or not it reaches `std.smc`; the rule enters the profile only
  when it does. The compiler's own test that a desktop program without a window holds no `iokit-open-user-client`
  text now looks for the surface client's name instead.
- **Bar 2, met.** The compiler's own source built by main's and the branch's compiler, alternately, 17 rounds:
  wall best 9.79 / 9.80 s (1.001x), median 1.005x; user best 9.77 / 9.79 s (1.002x), median 1.005x.
- **Bar 3, met within noise.** 5000 reads of `bfD0`, 17 alternating pairs: `read_smc_key` 444.6 us best, 451.5 us
  median; the C program opening per call 445.0 / 448.65 us: 0.999x best, 1.006x median. The time is the kernel's.
  The C program with the connection kept: 254.0 / 258.65 us, so opening per call costs ~190 us a read. At the
  helper's period of 5 s and three keys that is ~0.6 ms a period, which does not trigger the first row of §3.6.
- **Bar 5, met.** SPEC §7 gains `smc`; `lib/doc/std.smc.md` teaches the module (preview).

Stage Z1 results (2026-12-18, repository `/Volumes/Dev_Hub/Project/zattery` bee4cf8, compiler local main 141abc3a):

- **Bar 6, `zattery`: 377,523 bytes** (macos-arm64, built with its policy). `zontan effects ./zattery`: `main uses
  io, env, smc, fs`, `policy --allow-read=/Library/Application Support/Zattery --allow-smc=bfD0,bfE0,bfF0`. The other
  three binaries come with Z2 and Z3.
- As built, against §4.4: `NeedsRoot` prints "run it with sudo" only; "or install the helper" joins it when Z2
  builds the helper. `uses` has no `time` yet: the wait of up to 10 seconds for the helper is Z2's.

Stage Z2 results (2026-12-18, repository `zattery` 9001a85, review fixes 7929486 and 6db4bf2, compiler local main
141abc3a; installed by the user with `sudo ./zattery-setup install` at 20:47):

- **Bar 6**: `zattery` 446,035 bytes (it now also reads the request file), `zattery-helper` 446,083 bytes
  (`main uses smc, fs, time`, policy `--allow-read=/Library/Application Support/Zattery`
  `--allow-write=/Library/Application Support/Zattery/applied` `--allow-smc=bfD0,bfE0,bfF0`, `--max-memory=16m`),
  `zattery-setup` 292,467 bytes (`io, env, fs, process, time`, policy none).
- **Through the helper, no sudo**: `zattery hold 75 85` and `zattery hold 70 80` each returned holding the band
  within the 10-second wait; `status` printed "asked: hold 70 80, and the firmware holds it" and the helper's note.
  Left in the firmware: 70 to 80.
- **Bar 4, first sample, not settled**: 0.08 s of CPU in 15 minutes idle (`ps` time 0:00.05 at 1 minute, 0:00.13 at
  16 minutes), so about 7.7 s a day if it holds: above the 2 s expected. `ps` counts in 0.01 s, so the sample is
  too short to act on; a sample over hours decides whether the 5-second period grows. The night sample is no answer: helper pid 3570 had 0.62 s of CPU after 9 h 29 min, but the Mac slept almost all of it, so it counts awake time only; bar 4 still needs an awake stretch ("bar4 sáng" and "bar4 tối"). Resident 9.3 MB, 19 ports.
- As built, against §4.3 to §4.6: the parent `/Library/Application Support` is `root:admin` 0755 on this Mac, not
  admin-writable; `install` still refuses a request directory holding names other than `wanted` and `applied` and
  replaces `applied` (a file grant follows a final link, so a planted `applied` would be written through); `off` is
  written once when asked, never by the once-a-minute pass, so it cannot erase the system's own Charge Limit every
  minute; `remove` runs every step and `zattery off` last; `wanted` starts empty, so the install changes no key;
  install refuses while another limiter's launch agent file exists or its label is loaded. macOS `chown` takes no
  `--` before the path. `/Users/<user>` and the group `staff` are written in; the label stays `zattery.helper`.
- Review: one agent (top tier) before the install; 10 findings, 9 fixed, the hard-coded home and group left for other
  Macs.

## 7. Capability and memory-safety claims

- **Capability.** A program whose manifest lists `allow-smc bfD0`, `bfE0`, `bfF0` reads and writes no other key
  through its own code: the runtime check is the layer, and the claim is the runtime's (closed world, no FFI). The
  kernel layer bounds which IOKit client the process may open, not which key (§3.3). Root is the system's layer and
  outside the claim. What `smc` alone does not bound: a key the program may write is a place any local process can
  read, so a root program with `smc` can pass data to other processes of the machine without `net` or `fs`.
- **Memory safety.** The shim is native code the compiler emits, in the class of the libSystem shims: inside the
  trusted base, listed by the native audit, which is re-run at stage 1. Records are fixed at 80 bytes on the shim's
  stack and copied at the boundary; no pointer from the system becomes a Zontan value.

## 8. Documents to change

| Document | Change | When |
|---|---|---|
| [direction](../direction.md) §6.1 | the boundary grows by IOKit for `std.smc`; the approval | with this note |
| [sources](../sources.md) §4.2 | the row of the reading recorded above | with this note |
| SPEC §7, `lib/doc/std.smc.md`, `lib/doc/topics`, the README module table | the effect, the module (`preview`) | stage 1 |
| [capabilities](../capabilities.md) §4.1, §4.2, §4.8, §5, §6; [sandbox](../sandbox.md) | the flag, the usage error, the denial line, the rule and what it cannot filter | stage 1 |
| [native-audit](native-audit.md), [memory-safety](memory-safety.md) | the new shim | stage 1 |
| [shapes](../shapes.md) | a row "a utility that reads or sets a hardware control of the machine (charge limit, sensors)" | stage 1 |

## 9. Stages

Each compiler stage: tests first, `zt-ubuntu-verify` and `verify.sh --mac`, the bars of §6 that apply. Every step
marked **write** changes or may change an SMC key: it needs the user's yes when it is reached, and the user at the
keyboard for `sudo`. None of these stages is on the closed list of 0.3 ([direction](../direction.md) §9): stage 1
is one compiler branch and runs when the user says, as the desktop stages did.

| Stage | Content | Needs |
|---|---|---|
| 0 | Spike on a branch that never merges: IOKit in the writer, the main port passed as 0; a read-only probe (key info and read of the three band keys, the adapter key, a key that does not exist); the layout; the cost of a call; the profile rule under `(deny default)`. Then with the user, the installed limiter stopped: **write** of a key's current value without root (how the refusal looks) and with root; **write** of a band of 70 to 80 and the discharge-and-replug question of §4.1; the bounds the firmware accepts; by hand, System Settings' Charge Limit against the keys, and what zeroed keys do to it. Last step, **write**: the three keys back to the values read before the first write. The answers are written into §11 | approval of this note |
| 1 | **DONE 2026-12-18** (branch `smc-std`). `std.smc`: the module, the intrinsic and its shim as a critical section, the effect, the flag, the usage error, the denial line, the manifest line, the profile rule, the other-target path, docs, the native audit. No write | stage 0's answers |
| Z1 | **Code and writes DONE 2026-12-18** (repository `zattery` bee4cf8; hand steps over days pending, §11 rows 6 and 17). `zattery` alone: `status`, `sudo zattery hold`, `sudo zattery off`. Already a complete limiter on this Mac. **Write**, with the installed limiter stopped for good by the user. Hand steps: the band over a day, a night asleep on power, a shutdown and start on power | 1 |
| Z2 | **DONE 2026-12-18** (repository `zattery` 6db4bf2, helper installed by the user; bar 4 needs a longer sample). `zattery-helper` and `zattery-setup`; `zattery` through the request file; bar 4. **Write**: installing a root daemon that writes the keys by itself is asked once, at the install | Z1 |
| Z3 | `zattery-menu`, its launch agent file, the installer's part for both. **Write** through the helper | Z2 |

Stage 0 ends the design for this Mac if a binary from our writer cannot open the client, or if the layout read is
wrong and no allowed source gives the right one: the note then returns to the user.

Models: stage 0 large xhigh (unknowns measured, a spike); stages 1, Z1 and Z2 large high (runtime, a root path);
Z3 mid medium.

## 10. Expensive to reverse: for the user's approval

1. **Build Zattery although macOS has a Charge Limit** (§2, option A). My reading of the band requirement is that
   it settles this; the approval confirms it.
2. **The macOS boundary grows by IOKit**: six functions, imported by one runtime shim for `std.smc` only. User code still has no `extern`.
3. **`std.smc` is a std module, two functions on raw keys.** It is `preview`, and a hardware module has no agent
   eval that the Linux harness can run for real. What its `stable` waits for is the user's to name at 1.0
   ([direction](../direction.md) §9); this note proposes "an eval task on the `SmcUnavailable` path plus a second
   SMC program".
4. **One effect `smc`, one flag `--allow-smc[=<keys>]`**, read and write together; with `--allow-run` a usage
   error.
5. **The sandbox rule for the SMC client class**, only with reach and grant; the key list is a runtime layer.
6. **Other targets return `Err(SmcUnavailable)`**; no diagnostic, no reference session.
7. **The reading outside the clean room is recorded** as in "Sources", with the proposed decision text and its one
   exception (the write order of §11 row 4, kept as a firmware fact).
8. **Zattery's shape**: the band and its bounds (§4.1), the firmware as the only backend, the request file to a
   root helper with no socket (§4.3), four binaries (§4.2), install by one `sudo` and a LaunchDaemon (§4.5).
9. **Writes are asked each time** (§9), and the installed limiter is stopped by the user before the first one.
10. **When**: outside the closed list of 0.3; stage 0 and the Zattery stages touch no compiler branch that merges,
    stage 1 takes the one compiler slot when the user gives it.

## 11. Facts: read, then measured

"Read" for rows 1 to 9 is the code reading recorded under "Sources": hypotheses. "Measured" is the development Mac
(Mac16,8, macOS 26.7.3), 2026-12-15, read-only, unless the row says stage 0. "Stage 0" in a measured cell is the
read-only probe of 2026-12-16 (branch `smc-spike`, `spike/smc/`): a binary that our Mach-O writer assembled by hand
from `compiler/arm64.zt`, which reads one 80-byte record on stdin, makes the calls of §3.4 and prints each step's
return code with the reply; nothing was written to the SMC.

| # | Fact | Read (not run) | Measured |
|---|---|---|---|
| 1 | Reaching the SMC | IOKit service `AppleSMC`, connection type 0, one struct call, selector 2, the same 80-byte record in and out | `ioreg -c AppleSMC`: the entry is `AppleSMCKeysEndpoint`, matched as class `AppleSMC`. Stage 0: matching `AppleSMC` returns a service, `IOServiceOpen` with type 0 returns 0, the struct call with selector 2 and 80 bytes each way returns 0 with an output size of 80 |
| 2 | The record | the layout of §3.4; reads and writes need the size from key info first | stage 0, the read path as read: the key as a 32-bit word at 0 (first character in the high byte); a key-info reply holds the size at 28, the type as four big-endian characters at 32 (`ui32`, `ui8 `, `hex_`), the attributes at 36; the result byte at 40; read data at 48. The size field of a read record decides the outcome: the key's size gives the value, a smaller one result 135, 0 gives result 137, a larger one (8 for a 4-byte key) is accepted. So std passes exactly the size key info gave. The write path, stage 0 2026-12-17: command 6 at 42, the key's size at 28, the data at 48; the reply of a write is all zero with result 0 (row 9) |
| 3 | Keys on this Mac | | one line of the installed limiter's log (2026-12-11): `tahoe=false legacy=false firmware_limit=true CHIE=true CH0I=false CH0J=false`. Taken as: the three firmware-limit keys and `CHIE` present, `CH0I` and `CH0J` absent, and (the first two words, whose meaning comes from the code reading) `CHTE` and `CH0B` absent. Stage 0, key info: `bfD0` and `bfE0` size 4 type `ui32`, `bfF0` size 1 type `ui8 `, `CHIE` size 1 type `hex_`, all with attributes `d4`; `CHTE`, `CH0B`, `CH0C`, `CH0I` result 132 (absent, row 10); `CH0J`: the call itself is refused without root, `0xE00002C1`, both times. Values on 2026-12-16 with the installed limiter running: `bfD0` `50 00 00 00` (80), `bfE0` `46 00 00 00` (70), `bfF0` `02`, `CHIE` `00`: the values stage 0's last step writes back |
| 4 | The firmware limit | `bfD0` upper bound and `bfE0` lower bound, 4 bytes little-endian each (80 is `50 00 00 00`); `bfF0` 1 byte, `00` off, `02` on. Order reported to work: switch off, upper, lower, switch on. Off: switch off, both bounds 0. Lower must be below upper | stage 0, 2026-12-17, as root (`spike/smc` script run by the user under `sudo`): every write returned call 0 and result byte 0 and read back as written. With the switch on, `bfD0` 85 and then `bfE0` 65 were both taken: the firmware does not refuse a bound written while the switch is on, so the order off, upper, lower, on is not needed for the write to land; Zattery keeps it anyway, so no moment holds a new upper bound with the old lower one under the switch. Switch off then on again read back `00` then `02`. Restored in the order off, `bfD0` 80, `bfE0` 70, on, and re-read: `50000000`, `46000000`, `02`, `CHIE` `00`. Whether the firmware acts on a bound written with the switch on, as it does on one written with it off, was not observed (the Mac sat at 80% within every band of the run) |
| 5 | A low limit | reports: a limit under about 20% makes the firmware drain the pack | not run, and not to be run: the floor of §4.1 is 30 |
| 6 | The limit over time | reports: the system or a firmware update can clear it | Z1, 2026-12-18, as root by the user in Terminal, the installed limiter stopped: `hold 70 80` with the keys at 80/70/`02` printed "already held, nothing written"; `hold 75 85`, `off` and `hold 70 80` each read back as written (85/75/`02`, 0/0/`00`, 80/70/`02`), `status` agreed after each. Without root `hold 80` and `off` fail on the first write (`NeedsRoot`, "run it with sudo") and the keys stay. Left in the firmware: 70 to 80, switch on. The restart, 2026-12-19 on power at 83%, not charging: with `zattery-helper` switched off in Login Items and the Mac shut down and started, `status` 76 s after boot read `off` (bfD0 0, bfE0 0, bfF0 0) and the battery was charging at 81%, so a shutdown clears the band; switching the helper on put 80/70/`02` back within a minute (82%, not charging, a new helper pid). The night, 2026-12-19, on power: asleep from 00:27:05 to 09:51:53 (9 h 25 min, 33 sleep/wake entries of `pmset -g log` since boot, maintenance and sleep-service dark wakes about every 16 minutes, none by the user), `Charge:82%` in every entry, 82% not charging at both ends, `status` read holding 80/70/`02` before and after, same helper pid 3570. The firmware kept the band through sleep. The day (awake, bar 4): pending |
| 7 | Adapter cut | `CHIE`: `08` cut, `00` normal; reports: with the lid closed it drops external displays or sleeps the Mac | not built |
| 8 | Charge inhibit, MagSafe light | `CHTE` (4 bytes), or `CH0B` and `CH0C` (1 byte each); `ACLC` | absent here (row 3); not built |
| 9 | Root | reads work without root, writes need it | stage 0, 2026-12-17: `bfF0` written with its current value `02` without root: matching, open and close return 0, the struct call returns `0xE00002C1`, the reply is all zero, the four keys unchanged. `0xE00002C1` becomes `NeedsRoot`; it is also what key info of `CH0J` gave without root (row 10). With root (the user ran the probe under `sudo`, 2026-12-17 20:32): open, call and close 0, result byte 0, `bfF0` still `02`, the Mac still at 80% and not charging a minute later: a write of the same value disturbs nothing, and the write path of §3.4 (selector 2, command 6, the key's size, the data at 48) is right |
| 10 | A key that does not exist | | stage 0: the call returns 0 and the result byte is 132, for key info and for read (`zzzz`, `CHTE`): result 132 becomes `NoSuchKey`. A key IOKit refuses to describe (`CH0J` without root) fails the call with `0xE00002C1` and is `SystemRefused` |
| 11 | The sandbox class | | `ioreg -c AppleSMC -r -d 2`: `"IOUserClientClass" = "AppleSMCClient"`. Stage 0, the profile applied by `sandbox_init` at the start of the probe as the runtime does: under the base profile of `lib/std/sandbox.zt` (no grant) matching still returns a service and `IOServiceOpen` returns `0xE00002E2`; with the one rule of §3.3 added, open and call return 0. No second rule is needed. The denial did not show in `log show` |
| 12 | IOKit from our writer | Apple's pages: `IOServiceMatching(const char *name)` returns a dictionary; `IOServiceGetMatchingService(mach_port_t mainPort, CFDictionaryRef matching)` consumes one reference to it and returns a service the caller releases; `IOServiceOpen(io_service_t service, task_port_t owningTask, uint32_t type, io_connect_t *connect)`; `IOConnectCallStructMethod(mach_port_t connection, uint32_t selector, const void *inputStruct, size_t inputStructCnt, void *outputStruct, size_t *outputStructCnt)`; `IOObjectRelease(io_object_t object)`; `const mach_port_t kIOMainPortDefault`, macOS 12; the page of `kIOMasterPortDefault`: a null port means the default. `IOServiceClose`: page not read | the SDK stubs export all six functions, `kIOMainPortDefault` and the older `kIOMasterPortDefault`. Stage 0: a binary of our writer with one `LC_LOAD_DYLIB` of IOKit binds all six; 0 as the main port is accepted, so no data symbol and the floor stays macOS 11 (run on 26.7.3 only); `IOServiceClose(connection)` with one argument returns 0, and 20,000 open and close pairs in one process (row 18) ran without a failure. The task port is the one `task_self_trap` returns, called once |
| 13 | Inside the band | | stage 0, 2026-12-17, no write: the user stopped the installed limiter (its launch agent unloaded) and the keys kept 70, 80 and `02`. At 80% the Mac was unplugged, fell to 75%, was plugged in again: not charging for the five minutes observed, `NotChargingReason` 36028797018963968. Unplugged again to 68% and plugged in: charging within about a minute, and still charging as it passed 70% (71% at the end of the ten minutes). So the firmware alone holds the band: no charging between the bounds when it comes from above, charging from under the lower bound up through it. Charging went on to 80% (20:29) and stopped there by itself within a minute, `NotChargingReason` back to 36028797018963968. The exact percent at which charging starts (70 or 69) was not separated |
| 14 | Bounds the firmware accepts | | stage 0, 2026-12-17, as root: upper 100 with lower 30, and upper 50 with lower 45 (a gap of 5), each written off, upper, lower, on: call 0, result 0, read back as written. So the firmware takes the whole range of §4.1 (upper 50 to 100, lower from 30, a gap of 5) as keys; nothing narrows the bounds. Effect: at 80% on power, 30 s with 100 as upper did not start charging, and 30 s with 50 as upper did not discharge; 30 s is shorter than the minute the firmware took to start charging in row 13, so the first says nothing about whether 100 is honoured. A lower bound under 30 was not written (row 5) |
| 15 | The system's Charge Limit and the keys | Apple's article: 80 to 100%, resume more than 5% below, an occasional charge to 100% | the setting's strings are on this Mac (`MAC_CHARGE_LIMIT_DESCRIPTION` and others). Stage 0, 2026-12-17, by hand: System Settings > Battery shows "Charge Limit" as a slider of 80 to 100% in steps of 5, set to 100% ("Your Mac will charge to 100% limit."), Optimized Battery Charging off, while the keys held 70 to 80 with the switch on and the Mac stood at 80%: the setting does not show the firmware band, and a band in the keys does not move it. The user moved the slider to 90%: the keys read 80, 70, `02` right after and 20 s later, the Mac stayed at 80% not charging. The setting writes none of the three keys, so it neither undoes nor reports Zattery's band. Then, the slider left at 90%, the keys were zeroed as `zattery off` does (switch `00`, then both bounds 0, as root): the slider stayed at 90% ("Your Mac will charge to 90% limit."), so zeroed keys do not erase the setting; the Mac began charging within 30 s, went 80 to 90% in 18 minutes and stopped at 90% by itself. So the system's limit is its own mechanism, outside these keys, and still works when Zattery is off: `zattery off` hands the Mac back to it, as §4.1 says. With both set, the lower of the two wins as far as seen (the band at 80 held with the setting at 90 and at 100). `NotChargingReason` tells the two apart: 36028797018963968 (bit 55) when the firmware band stops charging, 16777216 (bit 24) when the system's limit does, 128 (bit 7) on battery, 0 while charging; the meaning of the bits is read off this run, nothing documents it |
| 16 | Battery state without the SMC | | `ioreg -rn AppleSmartBattery`: `CurrentCapacity` 80, `ExternalConnected` Yes, `IsCharging` No, a non-zero `NotChargingReason`; `pmset -g batt`: `80%; AC attached; not charging`. Used by stage 0 to observe, not by any program |
| 17 | The band through sleep and shutdown | assumed: the firmware holds it with the system asleep | Z1's hand steps (**write**): a night asleep on power, a shutdown and start on power. The shutdown and start on power, 2026-12-19: **the firmware does not hold the band through a shutdown** (all keys 0 after boot, charging resumed), so only the helper restores it, which it did within a minute of being switched on. The night asleep on power, 2026-12-18 to 19: **the firmware holds the band through sleep** (82% from 00:27 to 09:51, no charging, keys unchanged, helper not restarted). Row closed |
| 18 | The cost of a call | | stage 0, a C program written from Apple's pages (`spike/smc/cost.c`, prototypes declared by hand, no header), 10,000 rounds, three runs: one `read_smc_key` made as §3.4 says (open, key info, close, open, read, close) 449 to 457 µs; with the connection kept, 272 to 279 µs. CPU time is about 21% of the wall time (`time -p`: 0.79 s of 3.74 s). The helper's three reads a minute cost about 1.4 ms of wall time a minute, so §3.6's kept connection is not triggered |

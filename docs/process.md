# std.process: running programs

Agent-written programs call other programs: `git` for the state of a repository, a compiler or a test runner over
each file, `sort`, `jq`, a shell one-liner. Zontan cannot do that today ([goals](goals.md), capability checklist:
"Subprocess: missing"). This document settles the surface, its semantics and how the runtime does it on Linux arm64,
Linux x86-64 and macOS arm64. Goal 2's policy is unchanged: the standard library itself never runs an external
program; `std.process` is how a program chooses to.

## Decisions at a glance

| Question | Decision |
|---|---|
| Surface | `run(program, args)` for the common case; `command(program, args)` returns a `Command` whose optional fields the program assigns, then `run(cmd)` |
| Result | `Result[Output, Str]` with `struct Output { status, stdout, stderr, timed_out }` |
| Non-zero exit | `Ok`, like `HttpResponse.status`: `Err` means the program did not start |
| Error type | `Str`: every `Err` is "did not start", written for a person; `run(...)?` works in `main` without `map_err` |
| Finding the program | a name without `/` is searched in the child's `PATH` (absolute entries only); a name with `/` is a path, relative to `dir` |
| Shell | none: arguments pass unchanged; `run("sh", ["-c", script, ...])` for pipes and globs |
| Standard input | the `stdin` field's text, empty by default; never this program's own input |
| Output text | `Str`, invalid UTF-8 decoded to U+FFFD; binary output goes through a file |
| Killed by a signal | `status` is 128 + the signal number, as a shell's `$?` |
| Timeout | `timeout_millis`: the child is killed and `run` returns `Ok` with `timed_out: true` and the output read so far |
| Live output | `show_output: true`: the child writes to this program's stdout and stderr |
| Output size | held in memory without a limit, as in Python, Go and Rust; streaming a child is later (§8) |
| Deadlock | one poll loop writes stdin and reads stdout and stderr together |
| Effect | new effect `process` |
| Descriptors | every descriptor the runtime opens becomes close-on-exec, so a child sees only 0, 1 and 2 |
| wasm | build error, like `std.net` and `std.task` |
| Not now | a child as a handle (streams, interaction), `exec`, merged stderr, process groups (§8) |

## 1. Surface

```
import std.process (run, command)

pub struct Command {
    program: Str,
    args: List[Str],
    dir: Str,
    env: List[Str],
    stdin: Str,
    timeout_millis: Int,
    show_output: Bool,
}

pub struct Output {
    status: Int,
    stdout: Str,
    stderr: Str,
    timed_out: Bool,
}

pub fn command(program: Str, args: List[Str]) -> Command
pub fn run(program: Str, args: List[Str]) -> Result[Output, Str] uses process
pub fn run(cmd: Command) -> Result[Output, Str] uses process
```

| Field | Default from `command` | Meaning |
|---|---|---|
| `program` | given | the program to start (§2 lookup) |
| `args` | given | its arguments, without the program name (like `args()` of std.env) |
| `dir` | `""` | the child's working directory; `""` keeps this program's |
| `env` | `[]` | `"NAME=value"` entries added to this program's environment |
| `stdin` | `""` | the child's whole standard input |
| `timeout_millis` | `0` | kill the child after this many milliseconds; `0` is no limit |
| `show_output` | `false` | the child writes straight to this program's stdout and stderr |
| `status` | | exit code `0..=255`, or 128 + signal number |
| `stdout`, `stderr` | | everything the child wrote (`""` with `show_output`) |
| `timed_out` | | the timeout ended the run |

- `command` is pure and fills the defaults; a struct literal must name every field (SPEC §5), so the program
  writes `let mut cmd = command(...)` and assigns what it needs: `cmd.dir = repo`. `Command { .. }` with all seven
  fields also works, but the docs never show it (a later field would break it, §8).
- `run(program, args)` is `run(command(program, args))`. The two `run`s are picked by the type of the first argument
  (the std overload rule of [bytes](bytes.md) §5).
- `import std.process (run, command)` is what most programs need; `Command` and `Output` are imported only when a
  signature names them. (`lib/doc/patterns.md` teaches an `enum Command` of its own; such a program keeps it unless it
  imports this one.)

## 2. Semantics

### Starting the child

- **Lookup.** A `program` without `/` is looked up in the `PATH` of the child's environment (after `env` is applied;
  `/usr/bin:/bin` when there is none): the first entry where `<entry>/<program>` is an executable file that is not a
  directory wins. Empty and relative entries (`""`, `.`, `bin`) are skipped, as in Go since 1.19, so a program is
  never picked up from the working directory by accident. A `program` with a `/` is a path; a relative one is
  relative to `dir`, because the child changes directory first, as `(cd dir && ./build.sh)` does.
- **Arguments** reach the child unchanged, without a shell: no globbing, no `$VAR`, no quoting, no pipes. The child's
  `argv[0]` is `program` as written. For shell features run `sh -c` and pass values as positional parameters instead of
  pasting them into the script: `run("sh", ["-c", "grep -c \"$1\" \"$2\"", "sh", pattern, path])`.
- **`dir`** is relative to this program's working directory.
- **`env`**: the child gets this program's environment, with each entry added or replacing the variable of the same
  name (a later entry wins); `"OPTS=a=b"` sets `OPTS` to `a=b`. Removing a variable or starting from an empty
  environment is not possible yet (§8). Adding rather than replacing is the safe default: the common mistake with
  Python's and Go's replace-everything `env` is a child without `PATH` or `HOME`.
- **`stdin`**: the child reads exactly this text, then end of input. With the default `""` it sees end of input at
  once, so a child that reads standard input never waits on a terminal and never splits this program's input with it.
- **Order.** `run` flushes this program's standard output and every open `File` before starting the child, as `spawn`
  does: text printed before `run` comes before the child's, and a file written but not yet closed is complete when the
  child reads it.
- **Descriptors.** The child has standard input, output and error and nothing else (§5, close-on-exec).

### When it does not start

`run` returns `Err(message)` only when the program did not start. Every message names the program as given:

| Cause | Message |
|---|---|
| no `/`, not in `PATH` | `git: not found in PATH` |
| same, and the name holds a space | `ls -la: not found in PATH; arguments go in the list: run("ls", ["-la"])` |
| same, and a file of that name is in the start directory | `build.sh: not found in PATH; write ./build.sh to run the file in the working directory` (or `in <dir>`) |
| a path that does not exist | `./build.sh: no such file` |
| not executable, or a directory | `./build.sh: permission denied` (also when `PATH` only has non-executable matches) |
| not a binary and no `#!` line | `./build.sh: not an executable file (a script needs a #! line)` |
| `dir` unusable | `git: dir /nope does not exist`, `git: dir notes.txt is not a directory`, `git: dir /root: permission denied` |
| empty `program` | `run: empty program name` |
| NUL byte | `git: args[1] contains a NUL byte` (also `env[0]`, `dir`; `run: program name contains a NUL byte`) |
| bad `env` entry | `git: env[0] "LC_ALL" is not NAME=value` (no `=`, or nothing before it) |
| negative timeout | `git: timeout_millis is negative` |
| the OS refuses a process or a pipe | `git: cannot start: Resource temporarily unavailable (os error 11)` |
| any other exec failure | `git: ` + the OS reason, e.g. `Argument list too long (os error 7)` |

Under a run policy ([capabilities](capabilities.md) §4.6) the child and everything it starts are also bound by the OS
layer of [sandbox](sandbox.md) to the read and write grants, the system set and the network. Where that layer is
unavailable, a granted program is not started: `Err("git: not started: no OS sandbox here to bind --allow-run programs
(landlock_create_ruleset: ENOSYS)")` ([sandbox](sandbox.md) §5).

Run limits ([capabilities](capabilities.md) §4.9, [run-limits](notes/run-limits.md) §7) bind the Zontan program only.
A child gets no memory bound, and its memory is not counted in the parent's `--max-memory`; it inherits `RLIMIT_CPU`, so
each child process has its own budget of at least `--max-cpu-time` seconds. What the child starts has its own budget
again, so a tree has no total: bound it with a cgroup.

A failed start is never an abort: a program that starts many children under a process limit can back off. (`spawn`
aborts in that case because a task is part of the program; a child is not.)

### How it ended

- **`status`** is the exit code when the child exited, `128 + n` when signal `n` ended it (`137` for `SIGKILL`, `139`
  for a segmentation fault): the number a shell shows in `$?`. `status == 0` is success, and `exit(out.status)` passes
  the outcome on.
- **`stdout` and `stderr`** hold everything the child wrote, decoded lossily: each maximal invalid UTF-8 sequence
  becomes U+FFFD, as in a line stream. This is the one exception to the rule of [bytes](bytes.md) §1 ("text in a
  `Result` reports bad bytes as its error"), because a child cannot be asked twice: it has run, and failing on one bad
  byte in `stderr` would lose the status and output of something that may not be repeatable (`git commit`). Binary
  output goes through a file (most tools take `-o path`; `read_bytes` reads it), until the handle of §8.
- **`timed_out`.** With `timeout_millis > 0`, when the child has not exited and closed its output within that many
  milliseconds of the start, `run` kills it with `SIGKILL`, stops reading, reaps it and returns `Ok` with
  `timed_out: true`, the output read until then and the status (`137` unless the child exited by itself just before).
  `status != 0` then holds too, so code that checks only the status treats a hung child as failed. Only the child is
  killed: programs it started in the background survive, as with Python and Go.
- **`show_output`.** The child's stdout and stderr are this program's, so its output appears live (a build, a long
  test run); `stdout` and `stderr` come back `""`. Standard input is still `stdin`.
- **Waiting.** Without a timeout `run` returns when the child has exited and its stdout and stderr are closed. A
  background program that keeps them open (`sh -c "server &"`) keeps `run` waiting, as `$(...)` does in a shell; give
  it a timeout or redirect its output (`server > log 2>&1 &`).
- **Size.** The output is held in memory whatever its size; a child that prints 2 GB costs 2 GB.
- **Tasks.** `run` waits for its child. To run several programs at once, call `run` inside tasks:
  `spawn(fn() { run(cmd) })`; `Command` and `Output` can be captured and returned like any value.
- **Effect.** `run` needs `process`, a new effect: a child can do anything, so no existing effect covers it.
  `command` is pure: a function that builds commands is tested without running anything.
- **wasm.** Building a program that calls `run` for wasm is a build error, like `std.net` and `std.task`. `command`
  is pure and builds there.

## 3. What an agent writes

```
let head = run("git", ["rev-parse", "HEAD"])?
if head.status != 0 {
    return Err("git rev-parse: ${head.stderr.trim()}")
}
print(head.stdout.trim())
```

```
let mut test = command("zontan", ["test", path])
test.timeout_millis = 10_000
let out = run(test)?
let verdict = if out.timed_out { "timeout" } else if out.status == 0 { "pass" } else { "fail" }
```

```
let mut sort = command("sort", ["-u"])
sort.stdin = names.join("\n") + "\n"
let sorted = run(sort)?.stdout
```

```
let mut make = command("make", ["-j8"])
make.dir = project
make.show_output = true
let built = run(make)?
if built.status != 0 {
    return Err("make failed with status ${built.status}")
}
```

Go writes `out, err := exec.Command("git", "rev-parse", "HEAD").Output()`, whose error for a non-zero exit reads
`exit status 128` (stderr hides in `err.(*exec.ExitError).Stderr`); Python writes
`subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True)`.

## 4. Approaches considered

Shape of the call:

1. **`run(program, args)` plus a `Command` with public fields (chosen).** The short form is the name a model guesses
   first (Python's `subprocess.run`); options are field assignments, the shape Go's `exec.Cmd` taught every model
   (`cmd.Dir = repo`), with nothing more to import. `command` exists because a literal must name every field.
2. **Only `run(cmd)`.** One form, but every simple call pays `command(...)`, and the first guess fails.
3. **A positional full form** (`run_with(program, args, stdin, dir, env)`). Two `Str` parameters side by side swap
   silently, and every call spells the unused ones.
4. **Setter functions** (`with_dir(cmd, d)`). One more name to import per option, for what a field says already.
5. **Option strings** (`["dir=/x"]`). Unchecked, and `stdin` text cannot travel that way.

A user function named `run` collides with the import (E0203); 5-12% of agent programs in the eval define one
(`bench/results`, tasks 019-023). Renaming theirs is one fix the diagnostic names; a longer std name would cost every
program the first guess.

Non-zero exit:

1. **`Ok` with `status` (chosen).** `HttpResponse`'s rule: an answer is a value, `Err` is "could not talk to it".
   Also Python's `run`, Rust's `output`, Deno and Zig. Test runners, `grep`, `diff` and compilers report through the
   status.
2. **`Err`** (Go's `Output`). The must-succeed call loses its `if`, but every caller that reads the status needs a
   three-arm `match`, and the error text drops stderr unless the program digs it out.

Error type:

1. **`Str` (chosen).** Every `Err` means "did not start"; a program reacts to all of them alike (fix the command, or
   try another program), and `?` works in `main` and in `Result[_, Str]` helpers without the `map_err` that
   [bytes](bytes.md) §9 counts as a token cost. `wait` and `parse_json` chose `Str` for the same reason.
2. **An enum.** Matchable, but its variants would need prefixes to live beside `FsError`'s `NotFound` (variants share
   a module's namespace, as `NetOther` shows), and every use pays a `map_err`. The one outcome worth matching, a
   timeout, is in `Output`.

Timeout:

1. **`timed_out` in `Ok` (chosen).** The output read so far says where a test hung, and `status` is non-zero anyway.
2. **`Err("timed out")`.** Telling it from "not found" needs string matching, and the partial output is lost.
3. **None** (Rust). A hung child hangs the program; test runners need a bound.

Output text:

1. **Lossy `Str` (chosen)**, for the reason in §2.
2. **Strict** (`Err` on invalid UTF-8): loses the outcome of a run that already happened.
3. **`Bytes` fields**: every text use becomes `to_text(out.stdout).unwrap_or("")`.
4. **Both**: doubles what `Output` holds and prints.

Status of a killed child:

1. **128 + n (chosen)**: one `Int`, `== 0` still means success, what shells print, valid for `exit`.
2. **Negative** (Python's `-9`): `exit(out.status)` would abort.
3. **A `signal` field**: two numbers to check, and `status` still needs a non-zero value for "not success".

Writing stdin without dying. A write to a pipe whose reader has gone raises `SIGPIPE`, whose default action kills
this program (`yes`-style children and `head -1` stop reading early):

1. **Hold `SIGPIPE` away from the writing thread while `run` writes stdin (chosen).** The child is already started
   with the default disposition, the write gets `EPIPE`, and writing stops quietly. Linux blocks `SIGPIPE` in the
   writing thread only (`rt_sigprocmask`), then drains the one the write made pending (`rt_sigtimedwait` with a zero
   timeout) and unblocks it; macOS sets `F_SETNOSIGPIPE` on the parent's stdin end, so its writes never raise the
   signal. A process-wide ignore (the first version) let one task restore the default while another task still wrote,
   and the program died with 141.
2. **Ignore it for the whole program** (Rust, Python): `zontan-program | head` would get `EPIPE` on stdout, which the
   runtime would have to turn back into a quiet exit, and every child would need the default restored.
3. **A socket pair as stdin** (`MSG_NOSIGNAL`): children see a socket instead of a pipe.
4. **stdin from a memfd or temporary file**: no signal and no pipe, but the input is held twice (1 GB more for a 1 GB
   input).
5. **A helper process that writes stdin**: one more fork per run, and its own cleanup.

Code between fork and exec:

1. **Zontan lines in the child that call thin intrinsics on values built before the fork (chosen).** Tasks already run
   Zontan code after `fork`; the child only issues `dup2`, `chdir`, `execve`, `write` and `exit`.
2. **One asm routine for fork, child and exec** (like `rt_emit_exec`). Needed only for `vfork`-style starts or
   `posix_spawn` (§8).

Live output and streaming:

1. **A `show_output` flag now, a handle later (chosen).**
2. **A handle in this design** (`start`, `read_lines(child)`, `wait(child)`): covers streaming and interaction, but
   costs an opaque type, four overloads and buffering on every write, for a need no agent task has shown yet.

## 5. Implementation

### Wiring (as std.net and std.task)

- `lib/std/process.zt`: the declarations of §1 with empty bodies (`command` too: a pure builtin like `target`).
- Effect `process`: `compiler/types.zt` `effect_names()` and `EFFECT_COUNT` (8); SPEC §7. Check that `check --fix`
  offers the missing effect as it does for the others.
- Module lists: the E0204 message in `compiler/check.zt`, SPEC §1, wherever `std.task` is registered as a standard
  module.
- Lowering: `builtin_version` in `compiler/lower.zt` gives `run(cmd)` its own name (e.g. `run_command`), as it names
  `file_write`.
- Codegen and roots: a name map like `net_runtime` (`run` → `run_program_result`, `run_command` →
  `run_command_result`, `command` → `command_value`), `optional_roots` in `compiler/zontan.zt`.
- wasm: refuse `run` (both versions) in `wasm_binary` like `file_builtins()`: "wasm backend does not support
  std.process (`run`)"; `command_value` is plain Zontan and compiles for wasm. Fixture
  `tests/wasm_build/process_refused.zt`.
- `lib/runtime.zt` imports `Command` and `Output` from std.process, as it imports the std.net types.
- After editing `lib/`, `SPEC.md` or `lib/doc`: `bin/zontan run tools/embed.zt`.

### Runtime (`lib/runtime.zt`)

`run_command_result(cmd: Command) -> Result[Output, Str]`:

1. **Check** the command: empty program, NUL bytes, `env` entries, negative timeout (messages of §2).
2. **Environment.** With `env` empty the child inherits this program's `envp` as is (the intrinsic takes a count of
   `-1`). Otherwise build the merged list from the startup entries (`arg_text(arg_count() + 1 + i)` until `""`, as
   `getenv_result` scans) with each `env` entry replacing or appended, into a NUL-separated blob like
   `argument_blob`.
3. **Resolve** the program (§2): candidates `<entry>/<program>` with `sys_access(candidate, X_OK)` and the `is_dir`
   test (`access(p + "/.")`); remember whether some candidate exists without being executable (permission message).
   The hints test `<dir or .>/<program>` with `access(F_OK)` and look for a space in the name.
4. **Pipes**, all close-on-exec: an error pipe, stdin, and stdout and stderr unless `show_output`.
5. **`sys_spawn`** (§8 "Faster starts"; its codegen flushes stdout and the open files first). The parent moves the
   child's pipe ends above 2 (`fcntl(fd, F_DUPFD_CLOEXEC, 3)`, command 1030 on Linux, 67 on macOS, closing the low
   copy), because a program whose descriptors 0-2 were closed gets pipes with those numbers. The child `dup2`s the
   stdin read end to 0 and, unless `show_output`, the stdout and stderr write ends to 1 and 2, changes to `dir` when
   set and executes the program; on Linux a failure writes one word `step * 4096 + errno` (step: start, dir or exec)
   to the error pipe and exits 127 without flushing anything. A negative result is a start the OS refused (Linux) or
   the `posix_spawn` error (macOS, §8).
   - Parent: close the child's ends, then read the error pipe to its end. A word means the start failed: reap the child
     and return the §2 message. End of file means `execve` succeeded (the close-on-exec write end closed).
6. **I/O loop.** The deadline is `monotonic_nanos()` at the start plus the timeout (the runtime function declares
   `uses time`, as `http_request_result` does). Make the stdin write end non-blocking. If `stdin` is not empty, hold
   `SIGPIPE` (above). Poll the stdin
   end for `POLLOUT` and stdout and stderr for `POLLIN`, with the time left until the deadline (or forever):
   write up to 64 KiB of `stdin` when writable; on `EPIPE` or `POLLERR`/`POLLHUP`, or once all is written, close it.
   Read 64 KiB at a time into each output's growing buffer when `POLLIN`, `POLLHUP` or `POLLERR` is set; a read of 0
   ends that output. Release `SIGPIPE` when the loop ends.
7. **Exit.** Without a deadline `wait4(pid, 0)`. With one, `wait4` with `WNOHANG` and `sys_poll` on no descriptors as
   a sleep (1 ms, doubling to 50 ms) until it exits or the deadline passes. With `show_output` and an empty `stdin`
   this is the whole wait.
8. **Deadline passed** in 6 or 7: `sys_kill(pid, SIGKILL)`, close the remaining pipes, `wait4(pid, 0)`,
   `timed_out = true`.
9. **Result.** Status as `task_outcome` decodes it (signal `0`: the code; otherwise `128 + signal`). Each buffer
   becomes the `Str` in place (`set_byte_len`, no copy); when it is not valid UTF-8 (ASCII fast path first),
   `lossy_text` replaces the bad sequences.

`run_program_result(program, args)` is `run_command_result(command_value(program, args))`. `os_reason` gains the
start errors it lacks: 7 `Argument list too long`, 26 `Text file busy`.

### Intrinsics (`std.native`)

| Intrinsic | Linux arm64 | x86-64 | macOS (libSystem) |
|---|---|---|---|
| `sys_spawn(blob, argc, envc, input, output, errors, report)` | `clone` 220 with `CLONE_VM \| CLONE_VFORK \| SIGCHLD`, then in the child `dup3` 24, `chdir` 49, `execve` 221, `write` 64, `exit_group` 94; the blob holds `dir` (empty: stay), the path, then `argc` arguments, then `envc` environment entries, each NUL-terminated; `argv` and `envp` are built on the stack from it as `rt_emit_exec` builds `argv`; `envc == -1` passes the startup `envp` (`argv_base + (argc + 2) * 8`) | the same code; the translator gives the child its own register area (`CLONE_SETTLS`), so a vfork too | `_posix_spawn` with file actions (shim `_posix_spawn_with_actions`) |
| `sys_sigpipe(hold: Bool)` | `true`: `rt_sigprocmask` 135 `SIG_BLOCK` of `{1 << 12}`, old NULL, sigsetsize 8; `false`: `rt_sigtimedwait` 137 of the same set with a zero `{sec, nsec}`, then `rt_sigprocmask` `SIG_UNBLOCK`; this thread only | 14 and 128 | `_signal(13, 1 or 0)`, process-wide; `std.process` does not call it on macOS (`F_SETNOSIGPIPE` 73 on the pipe instead, the one `sys_fcntl` command allowed on macOS only) |
| `sys_poll(fds, count, millis)` | gains `millis`, `-1` = forever: `ppoll` 73 with a `{sec, nsec}` on the stack, or NULL | 271 | `_poll(fds, count, millis)` |
| `sys_pipe(buffer)` | `pipe2` with `O_CLOEXEC` (0x80000) | 293 | `_pipe`, then `fcntl(F_SETFD, FD_CLOEXEC)` on both ends |
| `sys_open(path, flags)` | adds `O_CLOEXEC` | | the open shim maps it to Darwin's `0x1000000` |

`sys_wait4` (`WNOHANG` is 1 on both systems), `sys_kill`, `sys_access`, `sys_fcntl`, `sys_read`, `sys_write` and
`sys_close` exist. The `serve` worker loop passes `-1` to the new `sys_poll`. The x86-64 translator's table and
[x86_64](x86_64.md) gain chdir 49 → 80 and rt_sigaction 134 → 13. Constants are the same on both systems: `SIGPIPE`
13, `SIGKILL` 9, `F_SETFD` 2, `FD_CLOEXEC` 1, `POLLIN` 1, `POLLOUT` 4, `POLLERR` 8, `POLLHUP` 16, `EPIPE` 32;
`EAGAIN` already maps 35 → 11 in the Darwin shim.

### Close-on-exec everywhere

Every descriptor the runtime opens gets close-on-exec, so a child inherits nothing but 0-2: a leaked pipe end would
keep a child's input open forever (`sort` never sees the end), a leaked listening socket would hold the port after
this program closed it. Places: `sys_open` (every std.fs open and the line streams), `sys_pipe` (tasks, `serve`'s
death pipe, `run`), sockets on macOS (`close_on_exec_flag()` is `0` there: add `fcntl(F_SETFD, FD_CLOEXEC)` after
`socket` and `accept`; Linux already passes `SOCK_CLOEXEC`), the memfd of `exec` (already). Close-on-exec changes
nothing without `exec`: tasks and the test runner fork without exec, and `rt_emit_spawn_test` keeps its own `pipe2`.
The flags are added in native codegen and the macOS shims, not in `lib/runtime.zt`, so the wasm host's `open`
(`flags === 0 ? "r" : "w"` in `lib/host.mjs`) sees the same values as today.

## 6. Tests

`tests/net/` runs on Linux and macOS (not wasm) and `zt-x64-golden` includes it; every program used exists in
alpine's busybox and on macOS (`sh`, `true`, `false`, `cat`, `sort`, `head`, `tr`, `sleep`, `pwd`). Output must not
depend on the system: print values, not the tools' own messages.

- `tests/net/process.zt`:
  - capture: `sh -c "printf out; printf err >&2"`; an empty output; 5,000,000 bytes from `head -c 5000000 /dev/zero
    | tr '\0' a`.
  - status: `true` 0, `false` 1, `sh -c "exit 7"` 7, `sh -c 'kill -9 $$'` 137.
  - not started: a missing name; a name with a space; a name that exists only in the working directory; `./missing`;
    a non-executable file (`write_file`); an executable without `#!` (`write_executable`); a directory; empty name;
    a NUL in `args`, `env` and `dir` (`to_text(b"a\0b")`); `env` entry without `=`; negative timeout; a `dir` that
    is missing and one that is a file.
  - `dir`: `pwd` in a fresh directory; `./hello.sh` relative to `dir`.
  - `env`: two entries (one value with `=`), an override of an inherited variable, `PATH=/nonexistent` making `sh`
    not found.
  - `stdin`: `cat` of 1 MB; `sort`; `true` and `head -c 5` with 1 MB they do not read (no `SIGPIPE` death);
    `sh -c 'cat; head -c 300000 /dev/zero | tr "\0" e >&2'` with 1 MB in (both pipes full at once).
  - invalid UTF-8: `printf 'a\377b'` gives `a`, U+FFFD, `b`.
  - timeout: `sleep 5` with 200 ms (`timed_out`, 137, under 3 s by `monotonic_nanos`); `sh -c "printf partial; sleep
    5"` keeps `partial`; `sh -c "sleep 5 & echo started"` with 500 ms returns `started` in under 3 s; a fast child
    with a timeout is not `timed_out`.
  - descriptors: with a `File` and a `Listener` open, `sh -c 'for fd in 3 4 5 6 7 8 9; do (: >&$fd) 2>/dev/null &&
    echo $fd; done; true'` prints nothing; `list_dir("/dev/fd").len()` is the same before and after 50 runs.
  - flush: `create` + `write` without `close`, then `cat` of that file shows the text.
  - tasks: `run` inside `spawn`, `Output` back through `wait`.
- `tests/net/process_show.zt`: `print("before")`, a `show_output` child printing to stdout and stderr, `print("after")`:
  the golden stdout is `before`, the child's line, `after`, in order, and `Output.stdout` is `""`.
- `tests/errors/`: calling `run` from a function without `uses process`.
- `tests/wasm_build/process_refused.zt`.
- `tests/test`: `command` is pure, so a `test` block checks its defaults without effects.

The fuzzer is unchanged (it generates pure programs).

## 7. Benchmarks and the agent eval

Goal 3 asks for numbers. Two programs in `bench/perf`, each in Zontan, Go (`os/exec`) and Rust (`std::process`):

| Bench | What | Target |
|---|---|---|
| `run_loop` | `run("true", [])` N times, capturing | per run <= 1.2x Go and <= 1.2x Rust, Linux container and macOS |
| `run_capture` | capture `cat` of a 100 MB file, print its length | time <= 1.2x Go, peak <= 1.2x Go |

Also record `run_loop` with a 200 MB heap in the parent (as `spawn_heap` does for tasks): `fork` copies page tables,
`vfork`-style starts do not. No target; it decides whether §8's faster start is needed.

Goal 1 asks that new surface be measured with agents. After the merge, add a program-shaped eval task
(`bench/tasks/024-batch-run`: read a jobs file, run each job with a timeout, print one verdict line per job and a
summary, exit 1 if any failed; hidden tests use `sh`, `true`, `false`, `sleep`, `cat` and a missing program) and run
`python3 bench/harness.py --tasks 024 --languages zontan go python --runs 8`. Targets: pass and first-attempt rates
>= Go, output tokens per passed task <= 1.6x Go (today's overall ratio is 1.57x). If it misses, read the transcripts
for the friction (an import, the `command` fields, the error type) and fix the docs before the surface.

### Documentation

- SPEC.md (core, 27 KB budget, now 27,002 bytes; re-measure tokens per [agent-docs](agent-docs.md), at most 11.5k):
  `std.process` in the §1 module list; §7: "`task` (starting and stopping tasks) and `process` (running programs)";
  one §9 row:
  `| std.process | run(program, args) -> Result[Output, Str] (Err only when it did not start), command(program, args)
  then set dir, env, stdin, timeout_millis, show_output and run(cmd); struct Output { status, stdout, stderr,
  timed_out } | process |` (with the usual backticks).
- `lib/doc/std.process.md`: import line, the field table of §1, the §2 rules in short bullets (lookup, no shell and
  the `sh -c` positional idiom, `env` adds, `stdin`, flush order, `Err` only when not started, `status`, lossy text,
  timeout, `show_output`, waiting, memory, tasks), one whole program (a batch runner over a list of commands with a
  timeout, not the eval task's shape). `lib/doc/topics`: `std.process  Running programs: run, command (dir, env,
  stdin, timeout, live output), Output`.
- [goals](goals.md) capability checklist: Subprocess done; [performance-goals](performance-goals.md): the two
  benches.

## 8. Later

- **A child as a handle**, when a task needs streaming, binary data or interaction: `start(cmd) -> Result[Child, Str]`;
  `read_lines(child)` and `read_chunks(child)` over its stdout (the stream rule of [bytes](bytes.md) §1 applies);
  `write(child, text)` and `write_bytes(child, data)` to its stdin, buffering the child's output while the pipe is
  full so neither side blocks; `wait(child) -> Result[Output, Str]` and `stop(child)` as overloads of std.task's names.
  `Child` is an ordinary value like `File`. `Command` and `Output` carry over unchanged.
- **`exec(cmd)`**, replacing this process (wrappers). Today `show_output` plus `exit(out.status)` does it with one
  more process.
- **More `Command` fields**: merged stderr (Go's `CombinedOutput`), an empty or reduced environment, inheriting this
  program's stdin for interactive children. Adding a field breaks `Command { .. }` literals, one more reason the docs
  build commands with `command`.
- **Faster starts** (goal 4 gap 7 step 1, done; numbers in §9). One intrinsic replaces `sys_dup2`, `sys_chdir`, `sys_execve` and
  `sys_exit`: `sys_spawn(blob, argc, envc, input, output, errors, report) -> Int` returns the child's pid or `-errno`.
  The blob is `dir` (empty: stay), the path, then `argc` arguments and the environment, each NUL-terminated; `output`
  is `-1` with `show_output`. The parent moves the child's pipe ends above 2 first (`F_DUPFD_CLOEXEC`, closing the low
  copy), so every `dup2` has `from != to`. The intrinsic flushes stdout and the open files, then builds `argv` and
  `envp` on the stack as `sys_execve` did.
  - **Linux arm64**: `clone(CLONE_VM | CLONE_VFORK | SIGCHLD, 0)`. The child runs on the parent's stack pointer and
    shares its memory, so its path is straight-line asm on registers x0-x15: `dup3` the three ends, `chdir` when the
    dir is not empty, `execve`; on a failure it stores the word `step * 4096 + errno` in the 16 bytes below the stack
    pointer (memory the suspended parent does not use), writes it to the close-on-exec `report` pipe and calls
    `exit_group(127)`. The parent resumes only after `execve` or `exit_group`, so its read of the report pipe never
    waits. A default or ignored signal in the child touches no parent memory (a signal frame would land below the
    stack pointer). A program that claimed a signal with `wait_signal` has a handler that writes the parent's
    pending word, so then the parent blocks every signal around the clone, and the child sets `SIG_DFL` for each
    claimed signal and restores the old mask before `execve` ([os-primitives](notes/os-primitives.md) §1.3). A
    program that claims nothing has no mask code.
  - **x86-64**: the same vfork. The translator keeps its register slots in a per-thread area addressed through `fs`
    and, for a `clone` with `CLONE_VM`, copies the area into a second one that the child gets through
    `CLONE_SETTLS`, so the child never writes the suspended parent's slots ([x86_64](x86_64.md) "`clone`"; D1 stage 2;
    until then the translator cleared `CLONE_VM | CLONE_VFORK` and the start was a fork).
  - **macOS**: `posix_spawn` with file actions `adddup2` (input, output, errors) and `addchdir_np` (macOS 10.15, the
    binaries target 11), no attributes. Every runtime descriptor is already close-on-exec (§5), so
    `POSIX_SPAWN_CLOEXEC_DEFAULT` is not needed. `posix_spawn` reports failures itself (the report pipe stays and reads end of
    file at once); the runtime tells a `dir` failure from an exec failure by `access(dir + "/.", X_OK)` (its errno is the dir
    message's), and `EAGAIN` is the `cannot start` message.
- **Killing a timed-out child's whole tree** (its own process group): a child in another group no longer gets the
  terminal's Ctrl-C, so it waits for a design of signals.

## 9. Stage

One stage on branch `process` (worktree `../zontan-process`), in this order: (1) close-on-exec and the `sys_poll`
timeout, which change no surface and must pass a full verify on their own; (2) the module, intrinsics, runtime and
tests; (3) SPEC, the topic and the checklist; (4) the benches; (5) verify (`tools/verify.sh` full on Linux, `verify.sh
--mac`, `zt-x64-golden --fuzz 100`), merge into `main`; (6) the eval task. No seed refresh: the compiler does not use
`std.process`.

Status 2026-11-20: stages 1 to 5 done on branch `process` (5d98c3b, 37ea3a7, 388cc2c, 75d082d). Verified: Linux full
(golden 289 + no-opt, fuzz 1..5 x 200), Mac `--mac` (285 native, 255 wasm), x86-64 golden 466 + fuzz 100, all clean.
Benches: `run_loop` 197 us per run (Go 219, Rust 169), `run_capture` 0.11 s / 128 MB (Go 0.13 s / 259 MB); with a
200 MB parent heap 1035 us per run against 206 (Go) and 158 (Rust), so the faster start of section 8 is the next
option if that case matters. Eval (stage 6, task 024-batch-run, 8 runs): 8/8 first attempt, 0.60x Go output tokens (docs/goals.md).

Status 2026-11-23 (goal 4 gap 7 step 1, branch gap7): the start is `sys_spawn` (§8 "Faster starts"): vfork on Linux
arm64, `posix_spawn` on macOS, a fork on x86-64. `run_loop` per run, best of 3 (container) and 5 (macOS):

| | 0 MB heap | 200 MB heap |
|---|---|---|
| Zontan, Linux container | 170 us (was 197) | 165 us (was 1035) |
| Rust / Go, Linux container | 172 / 215 us | 151 / 198 us |
| Zontan, macOS | 767 us (was 1017) | 781 us (was 1427) |
| Rust / Go, macOS | 1013 / 1163 us | 947 / 1256 us |

The 200 MB case is 1.09x Rust and 0.83x Go in the container, 0.82x Rust on macOS: the targets (<= 1.2x Go and Rust)
hold on both systems. `run_capture` is unchanged (0.11 s / 129 MB).

Status 2026-11-24 (D1 stage 2): x86-64 starts with the vfork too. Measured only under Rosetta, which itself turns
`CLONE_VM | CLONE_VFORK` into a fork (so did qemu-user), so the numbers show no vfork gain there: `run_loop` with a
200 MB heap 6123 us per run (main 6251, Rust 5974: 1.02x Rust), 0 MB 3625 us (main 3645, Rust 3976); each run is
dominated by Rosetta starting `true`. The shared-memory child is checked with a thread instead
(`zt-x64-clone-probe`, [x86_64](x86_64.md) "`clone`").

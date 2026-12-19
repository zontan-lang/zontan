# Failed stdout writes; Float order of `min` and `max`

Status: APPROVED 2026-12-01 by the user (whole note), on main e9dc888. Items 4 and 8 of the
2026-12-01 core probe review, both picked by the user for release 0.1. Both state a rule the SPEC is silent on today,
so they land before the freeze ([direction](../direction.md) §6.4).

## Decisions at a glance

Each point was decided for agents; the reason is in the section named.

| Question | Decision |
|---|---|
| A stdout write fails | The program ends: `error: stdout: <reason>` on stderr, exit code `1` (§2) |
| The reader of a pipe has gone (`EPIPE`) | The program ends with no message and code `141`, what the signal gives (§2) |
| Type of `print` | Unchanged, `Unit`. No source file changes (§3) |
| `EINTR`, `EAGAIN` | Not failures: retry, and wait until the descriptor is writable (§4) |
| stderr write fails | Unchanged, dropped: there is nowhere left to report it (§2) |
| Where the rule lives | `rt.write` reports, one new routine ends the program; x86-64 and macOS inherit it (§5) |
| `min`, `max` on `Float` | Today's behaviour becomes the rule: IEEE total order, the order `sort` has. No code change (§8) |

## 1. What happens today (stdout)

Measured on macOS arm64, main e9dc888, a program that prints 200,000 lines and then `eprint("reached the end")`:

| Run | Today |
|---|---|
| `prog >&-` | runs to the end, exit 0 |
| `prog \| head -1` | killed by `SIGPIPE`, status 141 (correct, stays) |
| `prog \| head -1` with `SIGPIPE` ignored by the parent | runs to the end, exit 0 |
| stdout is a pipe whose write end is non-blocking, slow reader | 6,664 of 200,000 lines arrive, exit 0 |

The last row was not in the review. It is the same hole and the worst form of it: a caller that reads the output gets
3% of it and a success code.

Cause: stdout does not go through `flush_buffer` in `lib/runtime.zt` (that is the `File` path, which does report).
It goes through machine code in `compiler/rt.zt`: `emit_out` buffers per context, `emit_flush` and the large-write
path of `emit_out` call `rt.write`, and `emit_write` (line 4802) leaves its loop on any result `<= 0` and returns
nothing. The buffer length is then set to zero, so the bytes are gone.

## 2. The rule

SPEC §9, after "`print` writes the text and a newline":

> A write to standard output that fails ends the program: it prints `error: stdout: <reason>` to stderr and exits
> with code `1`. When the reader of a pipe has gone, the program ends without a message, with code `141`.

- The reason is the text file errors use (`os_reason`): `Bad file descriptor`, `No space left on device`.
- No location and no call sites. stdout is buffered, so the write that fails is a later `print`, an `eprint`, a
  spawn or the end of the program; naming that line would point at the wrong statement. The form is the one `main`
  returning `Err` has.
- Code `141` is `128 + SIGPIPE`, the status a shell and `std.process` show for the default death. With the signal
  ignored the program now ends the same way, one line earlier or later.
- The failure wins over the program's own outcome: `exit(0)`, `exit(3)` and a returned `Ok` all end with `1` or
  `141` when the last flush fails. One rule, no table.
- Text still in the buffer of any task when the write fails is dropped. Open files are flushed as on `exit`.
- A failure in a task ends the whole program, as `exit` in a task does, not only the task.
- stderr is not covered. `eprint` and abort reports keep ignoring a failed write.

## 3. Approaches

1. **End the program at the failed write (chosen).** Rust (`println!` panics), Python (exception). The caller sees
   a non-zero code, the program stops doing work nobody will read, and no source changes.
2. **Remember the failure, report it at exit.** The program still finishes its other effects. It also still burns
   the whole run for `head -1`, and a server that prints a log line per request never reaches its exit.
3. **`print` returns `Result`.** Every program in the repo, the docs and the 500 agent programs gains `?` on every
   `print`; the eval measures output tokens against Go.
4. **Document today's behaviour.** A full disk gives a truncated file and exit 0. Rejected.

For a closed pipe:

1. **Quiet, code 141 (chosen).** `prog | head` must be silent whatever the parent did with `SIGPIPE`. Go does this
   for descriptors 1 and 2 by raising the signal on itself; exiting with 141 needs no signal call and reads the same
   in a shell and in `Output.status`.
2. **Message and code 1.** Python and Rust do; both have long-standing complaints about the noise.
3. **Ignore `SIGPIPE` for the whole program.** Already rejected in [process](../process.md) (stdin of `run`).

## 4. What is not a failure

Making failures fatal makes transient results fatal too, so `rt.write` handles them first:

- `EINTR` (a signal arrived): call `write` again.
- `EAGAIN` (non-blocking descriptor, pipe full): wait for `POLLOUT` on that descriptor with `SYS_PPOLL` (already
  wrapped, `_poll` on macOS), then call `write` again. A blocking write would have held the thread the same way.
- A result of `0` for a non-empty write: `EIO`. Today's loop stops on it; a retry loop could spin.

`rt.write` also serves stderr through `rt.write_str`, so `eprint` to a full non-blocking pipe stops losing text too.

## 5. Mechanism (native)

- `rt.write(fd, pointer, length)` returns `0` or a negative errno in `x0`. Callers: `emit_flush`, the large-write
  path of `emit_out`, and `rt.write_str` (stderr, result unused).
- New `rt.stdout_failed(errno)`, reached from the two stdout callers when the result is negative:
  1. set a process-wide flag `stdout_dead` (bss) and the context's `out_len` to zero;
  2. unless the errno is `EPIPE`, write `stdout_problem(errno)` to stderr, a new root in `lib/runtime.zt` beside
     `flush_open_files` that returns `"error: stdout: " + os_reason(errno)`;
  3. load `1` or `141` and branch to `rt.exit`.
- `emit_out` and `emit_flush` test `stdout_dead` first and drop the text when it is set. This is what stops the
  second entry: `rt.exit`, `report_abort`, `emit_task_finish`, task start and spawn all call `rt.flush`, and every
  other task holds a buffer of its own.
- `rt.exit` already does the rest: flush files, hand the code to the main thread when called in a task, stop tasks,
  `exit_group`. An abort that happens while stdout is dead still prints its report and exits 1.
- x86-64 is translated from this code. macOS reaches `_write` through `call_with_errno`, which already returns
  negative errnos (the `File` path depends on it).
- The compiler is a Zontan program, so `zontan check big.zt | head` gets the rule with the next self-build. No seed
  refresh: old seeds still compile `compiler/`.
- Cost to watch: `stdout_problem` pulls `os_reason` into programs that never touched a file. Report the size of
  hello-world before and after; above 2 KiB, print `errno <n>` from machine code instead and say so in the SPEC line.

## 6. wasm

The `env.write(fd, pointer, length)` import has no result, so the rule lives in the host. The repo's engine
(`compiler/wasm_native.zt`, host list at `compiler/zontan.zt:1358`) is native code: its `write` ends the program by
the same rule. The web target prints to the page and cannot fail. Not read in detail for this note; the builder
confirms the engine's `write` path before stage 3.

## 7. Tests

A new shell-driven suite `tests/stdout/run.sh`, hooked into `tests/golden.sh` the way `tests/tls/run.sh` is, run for
the optimized and `--no-opt` builds. Each row checks exit code, stderr and how far the program got:

| Case | Expect |
|---|---|
| `>&-`, 200,000 lines | code 1, `error: stdout: Bad file descriptor`, end marker absent |
| `>&-`, one short line (fails only in the last flush) | same |
| `\| head -1`, default `SIGPIPE` | killed by signal 13, as today |
| `\| head -1`, `SIGPIPE` ignored | code 141, stderr empty, end marker absent |
| `> /dev/full` (Linux only) | code 1, `error: stdout: No space left on device` |
| non-blocking pipe, reader sleeps 1 s | all 200,000 lines, code 0 |
| claimed signal delivered during a large print to a slow pipe | all lines, code 0 |
| `print_bytes` of 1 MiB (large-write path), `>&-` | code 1 |
| the failing print is in a task | code 1, one message |
| `exit(3)` and an abort with stdout closed | code 1; the abort report appears once |
| `eprint` with stderr closed | code 0, unchanged |

The non-blocking row needs `O_NONBLOCK` on the write end, which no Zontan API sets; a 15-line `python3` driver does
it (as `tools/tls_vectors.py`), listed as a tool to port.

## 8. `min` and `max` on `Float` (item 8)

The review said the argument order decides. It does not. `min_max` in `compiler/codegen.zt:7166` and
`compiler/wasm_codegen.zt:1964` compare `total_order_key` of both operands, the key `sort` uses. Measured with
operands known only at run time, optimized and `--no-opt`, macOS arm64 and Linux x86-64, identical output:

```
min(nan, 1.0) = 1.0    min(1.0, nan) = 1.0    max(nan, 1.0) = NaN    max(1.0, nan) = NaN
min(-nan, 1.0) = NaN   max(1.0, -nan) = 1.0   min(0.0, -0.0) = -0.0  max(-0.0, 0.0) = 0.0
```

`0.0 / 0.0`, `inf - inf`, `inf * 0.0`, `sqrt(-1.0)` and `log(-1.0)` all give a NaN with the sign bit clear on both
targets, so a NaN made by arithmetic is always the greatest value. Only unary minus makes the other one.

Approaches:

1. **Total order, as today (chosen).** One rule for `min`, `max` and `sort`: `min(a, b)` is the first of
   `[a, b].sort()`. Same on every target, no code change, nothing in `bounds.zt`, `min_chain.zt` or the vector
   passes moves.
2. **NaN if either operand is NaN** (Go, Java, JavaScript; `fmin`/`fmax` on arm64, `f64.min` in wasm). A NaN is
   never hidden. It splits `min` from `sort`, changes three backends and the passes above, and changes results of
   programs that run today.
3. **Ignore NaN** (C `fmin`, Rust `f64::min`). Hides NaN in both directions.

The cost of 1 is stated in the doc, not removed: `min` hides a NaN that `max` shows, so `min(max(x, low), high)` of
a NaN is `high`. After 0.1 this cannot move to 2 without changing meaning silently; choosing 1 now is final.

Changes:

- `lib/doc/prelude.md` (and its copy in `compiler/stdlib.zt` through `tools/embed.zt`), replacing "`min` and `max`
  return `a` when the two are equal": "`min` and `max` on `Float` use the order of `sort` (IEEE total order: `-0.0`
  below `0.0`, a NaN above `inf`, a negated NaN below `-inf`), so `max(x, NaN)` is NaN and `min(x, NaN)` is `x`;
  test `x != x` to find a NaN. For the other types they return `a` when the two are equal."
- SPEC §8 Math row: `min`, `max` (`Float` by total order, as `sort`).
- One golden case `tests/native/float_min_max_order.zt` with the eight lines above and the five NaN sources, operands
  read from `args` so nothing folds; it runs on every backend golden runs on, wasm included. A wasm difference is a
  bug in the wasm backend, not a reason to reopen the rule.

## 9. Stages

1. `min`/`max`: doc, SPEC row, golden case. Docs and one fixture (mid medium).
2. stdout, native: §4 and §5, SPEC §9, `lib/doc/std.io.md`, `tests/stdout`. Core runtime (large high). Verify on
   Ubuntu, then `--mac`; x86-64 golden only.
3. stdout, wasm engine: §6, the rows of §7 that the engine can run.

## 10. Not covered

- `File` writes: `flush_buffer` reports errors already; it does not retry `EINTR` or wait on `EAGAIN` (a `File` on
  a FIFO). Not probed.
- Reading stdin on a non-blocking descriptor.
- Whether the wasm engine's NaN sign matches the native targets (the golden case of §8 answers it).

## 11. As built (stage 2, native)

Where the build differs from §2 and §5, or settles what they left open:

- **Message.** `os_reason` already ends with the number: `error: stdout: Bad file descriptor (os error 9)`.
- **Tasks.** `exit` in a task ends only that task (`wait` returns `task exited with code <n>`), so routing through
  `rt.exit` would have let `main` go on and end with `0`. A task that hits the failure flushes its own open files
  and calls `exit_group` with `1` or `141`; on the main thread the failure goes through `rt.exit` as planned.
- **State word.** `stdout_state` (bss) is `0`, a pending errno, or `-1` once a context has claimed the report with
  an exclusive swap, so a failure seen by several tasks prints one line.
- **Quiet flush.** `rt.flush_quietly` writes the buffer and only records a failure. `report_abort` uses it, so an
  abort prints its own report and exits `1` without the stdout line, and so does `task_spawn`, which flushes inside
  a critical section. The next `rt.flush` or `rt.out` reports what was recorded.
- **Size.** Hello world on macOS arm64: 104,035 -> 104,147 bytes (+112); `os_reason` was already linked.
- **Driver.** `tests/stdout/run.sh` builds each program optimized and `--no-opt` itself (verify's `--no-opt`
  wrapper only changes `run` and `test`) and runs `rows.zt`, a Zontan driver (sh scripts through std.process; the non-blocking pipe row is not covered, std.process cannot set O_NONBLOCK).
- **Signal row.** On macOS the claimed-signal row passes with the old compiler too (the handler restarts `write`);
  it guards the retry path, not a known failure.

## 12. As built (stage 3, wasm engine)

- `env_write` in `lib/wasm_host.zt` retries `EINTR`, waits on `EAGAIN` with `sys_poll` (`POLLOUT`, 1 s slices),
  turns a zero-length write into `EIO`, and on a failed write to fd 1 prints the same line and exits `1`, or exits
  `141` quietly on `EPIPE`. Its reason table covers `EIO`, `EBADF`, `EINVAL` and `ENOSPC` with the text `os_reason`
  gives; other errnos read `Unknown error <n> (os error <n>)`, which differs from native for errnos native names.
- Difference left: the guest's abort flushes stdout before it writes its report, and the host cannot tell that
  flush from a `print`'s, so under the engine an abort with stdout closed prints the stdout line instead of the
  report (code `1` either way). Fixing it needs a new import or a flag in the guest's flush; not worth it for 0.1.
- `tests/stdout/run.sh` runs the rows on a third set on arm64 hosts: every program the wasm backend takes, wrapped
  in the engine (`many_lines`, `exit_three`, `aborts`, `eprint_only`; tasks, signals and `Bytes` are not in wasm).
- The web target prints to the page and is unchanged.

## Sources read and not opened

Read: this repository (SPEC §9, `compiler/rt.zt`, `lib/runtime.zt`, `compiler/codegen.zt`, `compiler/wasm_codegen.zt`,
`lib/wasm_host.zt`, the process note); the results of §1 and §8 are measurements made here on macOS arm64 and Linux
x86-64. Named as prior art with no record of what was read of each: Rust (`println!` panics, `f64::min`), Python (an
exception on a failed write), Go (raises the signal on itself for descriptors 1 and 2; NaN from `min` and `max`), Java
and JavaScript (NaN if either operand is NaN), C `fmin` and `fmax`, `fmin`/`fmax` on arm64 and `f64.min` in wasm (§3,
§8). Named by name only: the IEEE total order, `write`, `EINTR`, `EAGAIN`, `EPIPE`, `SIGPIPE`, `ppoll`. No record of
any implementation code of another project opened. No record of what was not opened. Section added 2026-12-10 from the
note's text and its commit messages; the sessions that wrote the note kept no reading list.

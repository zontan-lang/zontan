# Session state of a library handle: `Shared` kept, no task-local cell

Status: approved 2026-12-05, all of §9 as recommended (option B, `made_here` joins `std.task`, under that name).
Stage 1 done 2026-12-05 (§8 stage 1 result); stage 2 done 2026-12-05 (§8 stage 2 result, bar met); stage 3 waits for
the user's yes.
Proposed 2026-12-05 (local main, from 7075db92). Design only: no compiler, runtime, std
or library change is made here; the work lands in the stages of §8. It answers the point left open by the P0 probe of
[std-boundary](std-boundary.md) §4.3 and replaces the recommendation of its §6 point 6 (a task-local cell).

What was checked for this note, all on 2026-12-05:

- A scratch patch on 7075db92 (58 lines, not in the repository, not the implementation: §4.2) builds; a program that
  calls `share` and neither `spawn` nor `serve` runs in the optimized and the `--no-opt` build on macOS; the tests/net
  programs `shared`, `shared_captures`, `queue`, `hub`, `votes` and `cache` print their expected output.
- `bench/perf/postgres` twice with that compiler, the P0 library against `std.postgres` (§5).
- `zontan check --json` on a function that calls `change` without `uses` reports E0300 with the fix
  `"replacement":" uses task"`.
- The resident cost of a `Shared` per handle and the time of an uncontended step (§5).

`made_here` was not built. The site list of §4.2 was read on 7075db92, not built. Everything else is read from the
code and the notes it cites.

## Decisions at a glance

| Question | Decision |
|---|---|
| A task-local cell | Not added. It needs an effect or breaks "no `uses` is pure", it is a reference, and it cannot be kept in one task at compile time (§3). |
| What a library handle uses | What P0 used: `Postgres { conn: Conn, state: Shared[Held] }`, the session's plain part in a `Shared`, the `Conn` beside it. |
| What is added | One function in `std.task`: `made_here(shared) -> Bool uses task`, true in the task that called `share` (§4.1). No type, no syntax, no effect. |
| What changes in the compiler | `share` alone no longer turns on the shared-object test of reference counts. Only `spawn` and `serve` let an object be seen by two threads, so only they turn it on (§4.2). Nothing a program prints changes. |
| The scan bar | Scratch patch: scan 1.03x and 1.01x of `std.postgres` (P0: 1.05-1.06x, bar 1.05x). |
| Another task | The library checks `made_here` at the entry of every call: "08003: used from another task" comes back, and no other task's statement can land inside the owner's transaction. |
| Callers | `uses net, task` stays (`rand` too where they connect). Accepted: E0300 carries a mechanical fix and `task` is always allowed under a run policy. |
| Rejected | The cell; `mut` function-type parameters; the P0 library as it is. Keeping `std.postgres` in std stays the user's other branch (std-boundary §6 point 3). |
| Not covered | State that holds a handle or a function (replace a `Conn` on reconnect, a pool of `Conn`); more than 4,096 handles in one task; about 99 KB resident per handle. |
| Stages | 1: the compiler split and `made_here`, after gate 3 merges. 2: the library, the P0 bars again, SPEC row and documents. Then P1 with the user's yes. |

## 1. What P0 left open

P0 (std-boundary §4.3, "P0 result") moved the session of `std.postgres` from `std.native` slots into a `Shared[Held]`.
The shape `transaction(db, fn() { query(db, ...) })` held, the oracle found 0 mismatches, and three things were left:

1. **The bar.** Scan 1.05-1.06x of `std.postgres`, bar 1.05x. Cause, measured there: a program that calls `share` is
   compiled with `threads` (compiler/tasks.zt:72), and every count change then tests for a shared object.
   `std.postgres` plus one `share(0)` in `main` gives the same 1.08x.
2. **Effects.** `change` needs `task`, so every caller up to `main` adds `task`.
3. **Another task.** `std.postgres` refuses a handle used from a task that did not open it (`task_identity`, a
   `std.native` call). The library cannot ask which task it runs in: a task the owner started may use the handle
   between the owner's calls, and its statement can land inside the owner's open transaction.

P0 named one missing piece for all three: a mutable cell that a value can name, that a lambda's copy shares, that
never crosses a task and knows its task.

## 2. Options

| | A. P0 as it is | B. `Shared` and two small changes (proposed) | C. Task-local cell | D. `mut` function-type parameters | E. Keep in std |
|---|---|---|---|---|---|
| Core change | none | compiler: `share` alone leaves the shared test off; `std.task`: one function | a new handle type, 3 to 5 functions, a move-out primitive, an owner check per access | SPEC §4: a lambda may take and capture `mut` values | none |
| Scan against `std.postgres` | 1.05-1.06x, bar missed | 1.01-1.03x (scratch patch) | 1.00x expected, not built | 1.00x expected, not built | the baseline |
| Used from another task | serialized, not refused; transaction can be entered | refused, 08003 | refused, by a run-time check | cannot happen: a `mut` value is not captured by `spawn` | refused |
| `uses` of every caller | `net, task` | `net, task` | `net` and the cell's effect: `task` again, or a new effect | `net` | `net` |
| New rule for the writer | none | none | a second way to keep state: get and set through a name | `mut db` at every call and in every signature | none |
| Shape `transaction(db, fn() { ... })` | kept | kept | kept | lost unless lambdas capture `mut` | kept |
| Lines out of the trusted base | 2,268 | 2,268 | 2,268 | 2,268 | 0 |
| Fits direction §6.4 | yes | yes | no: a reference with mutable memory behind it | a SPEC change that makes more programs compile | yes |

Reading:

- **A against B.** B is A with its two real gaps closed, for one compiler change with no visible behaviour and one
  function.
- **C buys back less than it looks.** The caller cost stays (§3 item 1) and the owner check is a run-time check as in
  B (§3 item 3). What only C gives is state that holds handles and no context per handle (§7).
- **D** removes the other-task problem at compile time and breaks the call shape: with `mut db` in every signature
  the lambda of `transaction` must capture a `mut` parameter, which SPEC §4 forbids because a copy of a `mut` handle
  would diverge from the original over the same socket with no diagnostic.
- **E** is not a design: it is the other branch of std-boundary §6 point 3, open to the user at any time.

## 3. Why not a cell

1. **It needs an effect, so callers pay anyway.** A cell operation without an effect breaks SPEC §7, "a `pub`
   function without `uses` is pure": `next_id(cell)` would return a new value on each call. D2 proves purity from
   empty effect sets ([d2-parallel](d2-parallel.md) §2.1 rule 2) and would run such a callback on worker threads.
   With an effect, that effect is `task` (then every caller lists `task` as in B) or a new one, which
   [shared-state](shared-state.md) §3.3 rejected for `Shared` itself: a word in SPEC §7 and in every policy table for
   a distinction no runner acts on.
2. **It is a reference.** [direction](../direction.md) §6.4 rejects "references or shared mutable memory". `Shared`
   passed because the state is reached only through pure steps. A cell with get and set is the closure-mutation
   idiom of Python and JavaScript: a second way to write every accumulation, which is what §6.4 calls "a rule agents
   would plan around".
3. **It cannot be kept in one task at compile time.** Function types do not record what a function value captured,
   so `spawn(f)` with `f` a value that captured the cell passes the checker. Every access needs a run-time owner
   check, the same check B makes once per library call.
4. **Updating in place needs one more primitive.** `get` leaves two owners of the value, so the next write copies
   it. `std.postgres` avoids that with `take_object` and `keep_object`; a cell for user code would need the same pair
   in a safe form.

## 4. The design

### 4.1 `made_here`

```
import std.task (Shared, made_here)

pub fn made_here[S](shared: Shared[S]) -> Bool uses task
```

1. **Meaning.** True when the calling task is the task that called `share` for this `Shared`; false in every task
   that task started, and in theirs.
2. **Effect `task`.** The answer depends on who asks, so the function is not pure. A step cannot call it
   (shared-state rule 2), and D2 never moves a call to a worker thread, where the answer would differ from the
   inline run (d2-parallel §2.1 rule 2).
3. **No identity leaves.** The result is a `Bool`. A task number could be reused after its task ended and then
   compare equal for the wrong task; a `Shared` cannot outlive its owner (shared-state rule 7), so `made_here` has no
   such case.
4. **No lock, no abort, no wait.** The owner is written once by `share`, before any other task can hold the handle.
5. **Runtime.** The record of a state already stores its owner's context (`SHARED_OWNER`, written by
   `emit_shared_make` in compiler/threads.zt). `made_here` loads it and compares it with the caller's context base:
   a load and a compare, the form `owned_here_code` (compiler/codegen.zt) has for `std.native` handles.
6. **Targets.** Native only, as the rest of `std.task`.
7. **The name** is provisional until the SPEC row lands. It avoids `owned`, which reads as an ownership rule the
   language does not have, and `is_owner`, a name agents give their own functions.

Rejected forms of the same check:

- **A task number** (`this_task() -> Int`): item 3.
- **A `Shared` that aborts when another task uses it**: an abort is a bug report, and a library must answer with an
  `Err` ("08003: ...") the caller can handle.

### 4.2 `share` alone does not turn on the shared-object test

Today `program.threads = spawned || shares || serve` (compiler/tasks.zt:72), and `threads` sets `shared_test`
(compiler/codegen.zt:572, 577): every change of a reference count first tests the object's SHARED bit. The one flag
answers two questions:

- **Do task contexts exist besides `main`'s?** A state is one: its own stack mapping, context block and heap
  (shared-state §6.1). The allocator's forms for several heaps, descriptor ownership, the exit, abort and stop paths
  and the thread routines depend on this.
- **Can an object be reached from two threads?** Only then does the SHARED bit mean anything.

A program that calls `share` and neither `spawn` nor `serve` answers yes and no. It has one thread; a step runs on
the caller's thread; the objects of a state are never marked SHARED, and captures and replies are copied
(shared-state §6.1). D2's worker threads have their own switch (`arena`, with the clearing walk at the join) and are
not touched.

The change: a second flag, `crossing = spawned || serve`, beside `threads = crossing || shares`. Each site that reads
`threads` reads the one it means. There are 32 such reads (codegen.zt 12, rt.zt 15, regions.zt 5).

Sites that must read `crossing`:

| Site | Why |
|---|---|
| codegen.zt:572, 577 (`shared_test`) | the change itself |
| codegen.zt:6524 (`share_object_code`) | marks the run-policy object SHARED (lib/runtime.zt:7273) for the tasks that will read it. With the test off, no object may carry the bit. |
| regions.zt:514 (`gather_and_clear_level_b`) | skips the clearing walk of a level-B region under `threads`, on the ground that every function tests. In a share-only program the functions outside the region stop testing, so the marks must be cleared as in a program without tasks. |
| rt.zt:1832 (shared count routines) | emitted under `shared_test`, called by the spawn path (threads.zt:511, :650), which is emitted under `threads`. Emit both under `crossing`; with one moved and not the other the build stops with "every used label is bound". |

Expected to keep `threads`, each to be confirmed when built: the allocator (rt.zt:2918, 2941, 4658, 4897, 4905, 4935,
4986, 8551), descriptor ownership (codegen.zt:1606, 6172; rt.zt:7019, 7029), exit, abort and stop (rt.zt:6846, 6923,
6956, 8312, 8324), the pool's view of tasks (regions.zt:124, 192, 205, 712), the builtins (codegen.zt:6473, 6485)
and the thread routines (codegen.zt:637). Open: the share slot of a closure (codegen.zt:1817, 1826, 3672), whose
layout must be one per build.

**This audit is the main risk.** A site left on the wrong flag is an object with the SHARED bit in code that does
not test it, or the reverse: a count changed without the shared path. The scratch patch moved only the first row
(and emitted the routines of the last under `threads`), so it does not cover a share-only program under a run policy
or one with a level-B region (read from the code, not run); the bench has neither (no policy, `ZONTAN_CPUS=1`).
Stage 1 therefore carries three checks:

1. **Identical builds.** Every program of the golden corpus that calls `spawn` or `serve`, and every program without
   `share`, builds to the same bytes before and after. That confines the change to share-only programs.
2. **Share-only fixtures**, each in the optimized and the `--no-opt` build on Linux arm64, x86-64 and macOS: under a
   run policy, with a level-B region under `--parallel-always`, with a large object, with `wait_within`, and under
   `--guard-heap`.
3. **A trap for the invariant.** In a `--guard-heap` build, code compiled without the test stops on an object whose
   SHARED bit is set. The fuzzer gets share-only shapes and runs them guarded.

### 4.3 The library

- `Postgres { conn: Conn, state: Shared[Held] }` stays; `Held` stays the plain part of the session.
- `opened`, `transaction` and `close_postgres` begin with `if !made_here(db.state)` and return "08003: the Postgres
  connection was opened by another task; connect in the task that uses it" (`close_postgres` returns without
  closing, as std does). Every public call goes through one of the three.
- The module test that P0 changed to show a started task using the handle goes back to std's: the started task gets
  08003.
- The busy mark stays. With the owner check it can only be met by a call made while another call of the same task
  is open, and it stays the answer there.
- Signatures do not change: `uses net, task`, `connect_postgres` with `rand`.

With one task the behaviour was std's already; with the check it is std's with several.

### 4.4 The same recipe for other libraries

A client library that keeps a session (another database, a cache server, a mail server) has the same three needs:
state a lambda's copy shares, one task at a time, a refusal for the others. The recipe is the handle of §4.3: plain
state in a `Shared`, the `Conn` beside it, `made_here` at the entry of each call. Stage 2 writes it once in
`zontan doc std.task`.

## 5. Measured

`bench/perf/postgres`, the P0 library against `std.postgres`, both built by the scratch-patched compiler, linux-arm64
in Colima, `ZONTAN_CPUS=1`, checks agree, medians of 15 runs:

| shape | P0 on main | patched, run 1 | patched, run 2 |
|---|---|---|---|
| point | 1.01-1.05x | 1.01x | 1.00x |
| scan | 1.05-1.06x | 1.03x | 1.01x |
| insert | 1.00-1.02x | 1.02x | 1.00x |
| connect | 1.00-1.03x | 1.02x | 1.02x |

- Client CPU 761 against 734 ms and 763 against 741 ms (P0: 773 against 739). Peak resident 126.0 against 124.5 MB.
- Run 1 had another session's container beside it; run 2 did not.
- A `Shared` per handle, macOS, a program with N states of `Held { open, peer, buffer }`: peak resident 1.5 MB at
  N = 1, 11.4 MB at N = 101, 100 MB at N = 1,001: about 99 KB per state.
- 200,000 uncontended `change` steps with a `Str` reply and no capture: under 10 ms in all.

Not measured: the library against `std.postgres` in a program that also calls `spawn` or `serve`. Both sides are
then compiled with the test on, so the gap P0 found has no cause there; stage 2 measures it.

## 6. Weak points

1. **About 99 KB resident per handle**, against a short list of slots in `std.postgres`: a state has its own
   context and heap. A server with one connection per handler (`serve` caps handlers at 1,024) pays about 100 MB.
2. **At most 4,096 handles per task** (shared-state rule 7).
3. **The state is plain data.** The `Conn` stays outside it, so a handle cannot replace its connection: a reconnect
   is a new handle.
4. **`task` in every caller's `uses`**, `rand` where it connects. A reader of `main` sees `task` in a program that
   starts no task.
5. **Two locked steps per call**, take out and put back: under 100 ns together when uncontended, against a network
   round trip.
6. **The owner check is at run time.** A handle passed to another task compiles and fails at its first call with
   08003, as with `std.postgres` today.
7. **A program that also starts tasks keeps the test on**, as today. The change removes a cost the library added to
   programs that had none; it does not make task programs faster.

## 7. Not now, and what would change that

- **A task-local cell.** Trigger: a library that needs state holding a handle or a function (replace a `Conn` on
  reconnect, a pool `Map[Str, Conn]` shared with a lambda), shown by a request or an eval task that the handle of
  §4.3 cannot express.
- **A lighter `Shared`** without its own stack mapping. Trigger: a measured program bound by item 1 or 2 of §6.
- **`mut` function-type parameters.** Trigger: none known; it changes SPEC §4.
- **A compile-time proof that a handle stays in one task.** Needs captures in function types; not planned.

## 8. Stages

| Stage | Content | Bar | Model |
|---|---|---|---|
| 1. Compiler | After gate 3 merges (one compiler branch at a time, direction §7 item 5). `IrProgram.crossing`; the audit of the 32 sites; `made_here` in lib/std/task.zt, compiler/tasks.zt and codegen; arm64, x86-64, macOS | the three checks of §4.2; `made_here` true in the owner, false in a spawned task and in a `serve` handler, on the three targets; verify on Ubuntu, Docker and `--mac` | large high |
| 2. Library and documents | the probe gets §4.3; its module tests and `tests/postgres_oracle`; `bench/perf/postgres` again, also in a program that calls `spawn`; SPEC §9 (`std.task` row); `zontan doc std.task` with the recipe of §4.4; concurrency.md; std-boundary §4.3 with the result | oracle 0 mismatches; every shape within 1.05x of `std.postgres` in both program kinds; a miss becomes a row of Missed bars for the user | mid medium |
| 3. P1 and P2 of std-boundary §4.3 | the repository `zontan-lang/zontan-postgres` (outward: the user's yes), then the core removal | as std-boundary §4.3 | as there |

**Stage 1 result (2026-12-05).** `IrProgram.crossing = spawned || serve`, `threads = crossing || shares`. Moved to
`crossing`: `shared_test`, the closure share slot, `share_object_code`, the clearing walk of `gather_and_clear_level_b`
and the spawn path's shared count routines; every other `threads` read stayed (the list of §4.2 held). `made_here`
reads the state record's owner and compares it with the running context.

1. Identical builds: every program of bench/perf, bench/shapes and tests/{ir,native,net,parallel,capabilities,leak},
   built by the compiler before and after for linux-arm64, linux-x86-64 and macos-arm64: 1,413 of 1,434 byte-identical.
   The rest: `shared_alone` and `shared_state_leak`, the two share-only programs (smaller: shared_alone x86-64
   352,960 -> 286,680 B without `made_here`), and five files that build on neither side (no `main`, or a library
   that is not next to them).
2. Share-only fixtures: tests/net/shared_alone (large object, `wait_within`, captures), tests/capabilities/shared_policy
   (run policy; optimized, `--no-opt`, `--guard-heap`), tests/parallel/level_b_shared_alone (regions in change steps
   and in `main`; golden adds `--parallel-always` and `--guard-heap`), tests/net/made_here (true in the owner and in a
   task for its own state, false in a spawned task and in a `serve` handler).
3. Trap: with `share_object_code` put back on `threads`, shared_policy under `--guard-heap` stops with SIGTRAP on
   macOS (exit 133) and SIGILL on x86-64 (exit 132); unguarded, the same mutant runs and prints the right output.
   The fuzzer makes 25% of native cases share-only (before, every native case contained `spawn`); fuzz seeds 1-5 run
   guarded with 0 mismatches.
4. Verify on 0829d42b: Ubuntu x86-64 (golden 695 + 695 `--no-opt` + wasm 438, fuzz 1,000 cases), Docker arm64 (golden 996 + 987 `--no-opt`, fuzz 1,000 cases) and `--mac`
   (golden 996 + 987 + wasm 438): all ok.

Not covered by a check: the clearing walk. Level B is off under `--guard-heap` (compiler/parallel.zt
`settle_parallel_sites`), so the trap cannot see marks left on region results, and with the walk put back on
`threads` level_b_shared_alone prints the same output and a share-only copy of tests/leak/parallel_regions_leak does
not grow. Why the marks leave no trace was not found; the site rests on reading.

**Stage 2 result (2026-12-05).** The probe library (`../zontan-lib-postgres` a48dc0b) has the design of §4.3. Its
module tests pass 27/27, the changed one now showing that a spawned task gets 08003 from `query` and `transaction`
and that its `close_postgres` leaves the connection open. `oracle.sh`: PostgreSQL 14.25 and 19.0, 148,639 value
checks, 100,000 parameters, 46 live and auth checks, 0 mismatches. `bench/perf/postgres`, library against
`std.postgres`, linux-arm64 in Colima, `ZONTAN_CPUS=1`, checks agree, medians of 15 runs; "spawning" is both programs
with one `spawn` and `wait` added before the connect:

| shape | no `spawn` | spawning |
|---|---|---|
| point | 1.01x | 1.01x |
| scan | 1.02x | 1.00x |
| insert | 1.02x | 1.02x |
| connect | 0.97x | 1.00x |

Client CPU 789 against 768 ms and 780 against 757 ms; peak resident 126.0 against 124.5 MB in both. Every shape is
within 1.05x.

## 9. For the user to decide

1. **The outcome of std-boundary §6 point 6.** Recommended: this note (option B), which replaces the cell
   recommended there. The other branches stay as they were: accept the P0 library as it is and go to P1, or keep
   `std.postgres` in std and make it `stable` by eval 036.
2. **`made_here` joins `std.task`.** Expensive to reverse once SPEC §9 names it: from then on only additions
   (shared-state §11 item 1). The compiler split of §4.2 is invisible and can change after measurement.
3. **The name `made_here`**: cheap to change until stage 2 writes it into SPEC.

## Sources read and not opened

Read: this repository for the design (its compiler, runtime, std.postgres and the notes std-boundary, shared-state,
d2-parallel, concurrency, direction §6.4; the site list of §4.2 was read on 7075db92). Outside material named:
PostgreSQL servers 14.25 and 19.0, run as the oracle of the stage 2 result (§8) and measured through
`bench/perf/postgres` (§5), which is a black-box use; the SQLSTATE code 08003 appears in the library's refusal text
(§4.3) with no record that a document was read for it. The closure-mutation idiom of Python and JavaScript is named in
§3 item 2 as the pattern a cell would repeat, with no record of what was read. The note is dated "Proposed 2026-12-05".
No record of any implementation code of another project opened.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.

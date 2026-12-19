# The std boundary: gate 4 of release 0.2

Status: APPROVED by the user 2026-12-05, each point of §6 as proposed, the agent runs of 032, 034, 035, 042 and 043
included. Task 043 is built and the runs are done (2026-12-05, [goals](../goals.md), std boundary eval):
`rand`, `unicode`, `text`, `csv`, `compress`, `archive` are `stable` in the README. `std.flags` meets §3 as written
(its task ran) but no agent run imported it; it stays `preview` until the user decides. No module moved yet. Every count below was read on main 22071ce6 the same day.

Why: [direction](../direction.md) §9, gate 4 of 0.2. Nine std modules are `preview` in the README table (the rule of
2026-12-03: a module is `stable` only when an agent eval has run against it). The gate is done when each one is
`stable`, has moved to a library repository with an import error that names where it went, or stays `preview` by a
recorded decision of the user that names what it waits for. §8 of direction says `std.web`, `std.postgres` and
`std.archive` would be libraries by the rule of 2026-12-01, and that which modules leave is not decided. This note
proposes one outcome per module; §6 lists what the user decides.

## Decisions at a glance

| Module | Outcome | Through |
|---|---|---|
| `std.flags` | `stable` | eval 032, built, agent runs pending |
| `std.csv` | `stable` | eval 034, built, agent runs pending |
| `std.compress` | `stable` | eval 035, built, agent runs pending |
| `std.archive` | `stable` | eval 042, built, agent runs pending |
| `std.rand`, `std.unicode`, `std.text` | `stable` | one new eval task, 043 (§4.2) |
| `std.postgres` | moves to `zontan-lang/zontan-postgres` | stages P0 to P2 (§4.3) |
| `std.web` | stays `preview` | waits for web stage 8, its agent eval (§4.4) |

## 1. Facts per module

"Native for" is what the module takes from `std.native`, which code outside std cannot import
([subdir-import](subdir-import.md) §6). "Go std" is the counterpart in Go's standard library, the baseline of every bar.

| Module | Lines | Native for | Imported by std | Tests / bench+tools | Eval task | Go std |
|---|---|---|---|---|---|---|
| `std.rand` | 5 | the whole module: three runtime bodies of the `rand` effect | none | 6 / 2 | none | `math/rand` |
| `std.unicode` | 186 | speed (`raw_byte_slice`, `str_from_bytes`) | `std.regex` | 7 / 2 | none | `unicode/utf8` |
| `std.text` | 394 | the byte scan itself (`scan_byte`, `str_word`): it is the search library code gets ([pilot-library](pilot-library.md) G1, G2) | `std.tls_cert` | 9 / 0 | none | `bytes`, `strings` |
| `std.flags` | 663 | nothing but `fail` | none | 7 / 1 | 032-todo-cli | `flag` |
| `std.csv` | 441 | speed | none | 1 / 3 | 034-csv-rollup | `encoding/csv` |
| `std.compress` | 2,821 | CRC-32 kernels (`crypto_kernels`, `crc32_word`), the object table | `std.archive` | 5 / 3 | 035-gz-log-summary | `compress/*`, `hash/crc32` |
| `std.archive` | 2,321 | extraction beneath the destination on the runtime's walk (`archive_root`, `archive_dir`, `archive_file`, `archive_link`, ...) | none | 4 / 3 | 042-repack | `archive/zip`, `archive/tar` |
| `std.postgres` | 2,268 | a handle with hidden mutable slots (`poke`, `keep_object`, `take_object`), the owner task (`task_identity`), the SCRAM nonce (`sys_getrandom`) | none | 4 / 2 | 036-restock | none (drivers such as `pgx` are modules) |
| `std.web` + `web_dom` | 2,764 | `--target web`, the host's `web_*` calls, the object table | none | 14 / 3 | none | none |

The nine are 11,863 lines. For each of the five built tasks the Zontan, Go and Python references pass the hidden
cases and the agent runs wait for the user ([goals](../goals.md#general-purpose-coverage) rows `flags`, `csv`,
`gzip`, `database`, `archives`). No eval task imports `std.rand`, `std.unicode`, `std.text` or `std.web`. One record
comes close: Small agents imported `std.unicode` unprompted in 4 passing runs of task 015
(`bench/results/run-str-index-3-small-low.jsonl`); a task not written for the module is not proposed as enough.

## 2. Which modules leave

The rule of 2026-12-01 (direction §8) is for new modules: std takes one only when code outside the repository cannot
write it (a system call, a kernel, security code that is unsafe by hand). Applied as is to the nine, `std.flags`,
`std.csv` and `std.postgres` leave: pure code, with `std.native` only for speed or, in postgres, for its handle.
The std headline of [shapes](../shapes.md) falls with each, since a `lib` row never counts in it (shapes rule 6):

| Moved out | Coverage from std, weighted (bar >= 75%, [goals](../goals.md)) |
|---|---|
| none | 78.5% (84 of 107) |
| `std.postgres` (S24, weight 3) | 75.7% (81 of 107) |
| and `std.csv` (S10, 3) | 72.9% (78 of 107) |
| and `std.flags` (S37, 3) | 70.1% (75 of 107) |

"Writable" (93.5%) does not move, since a `lib` row counts there.

Proposed reading for the nine (the rule for new modules stays as it is): a module stays in std when code outside
cannot write it, or when Go's standard library carries it, because every bar is against Go (shapes rule 3) and a
library is "a separate repository an agent must be told about" (shapes rule 6). Module by module:

- **`std.rand`, `std.text`**: cannot be written outside (runtime bodies; the byte scan that closed pilot gaps G1 and G2
  for library code).
- **`std.unicode`**: `std.regex`, which is `stable`, imports it; Go std carries it.
- **`std.flags`, `std.csv`**: Go std carries both; each is a weight-3 shape (S37, S10), and with both out the headline
  misses its bar. The csv library stays the subject of gate 3, measured against `std.csv`.
- **`std.compress`**: CRC-32 hardware kernels (the kernel exception); `std.archive` imports it.
- **`std.archive`**: every create of `extract_archive` runs beneath the destination on the runtime's walk
  ([archives](archives.md) §6, [capabilities](../capabilities.md) §4.3), with or without a run policy. `std.fs` has no
  call that opens a name beneath a held directory, so a library would lose that guarantee without a policy: the
  security exception. The `zip`/`tar` codecs on `Bytes` alone could be a library, but that cuts shape S42 in two and
  the codecs use `std.compress`'s kernels. This is where the note departs from direction §8's sentence.
- **`std.web`**: cannot be written outside (`--target web`, the host, `lib/web_host.js`).
- **`std.postgres`**: leaves. The wire protocol runs over `std.net` and `std.crypto`; Go keeps drivers outside its
  std; the nonce has `std.crypto.random_bytes`. It would be the first published library that does I/O under the run
  policy (`uses net`, `--allow-net`), a shape neither pilot covered. It takes 2,268 lines of std bodies on the object
  table out of the trusted base, one module less for memory-safety stage 3 (typed slots replace `object_at`,
  `keep_object` and `take_object`, [memory-safety](memory-safety.md) §5.1 and §7).

## 3. What `stable` takes

A module is `stable` when an eval task whose reference imports it has run with agents: Large high and Mid low,
Zontan and Go, 3 runs each, results in `bench/results/`, the numbers in [goals](../goals.md). A missed tokens bar
does not hold the module back: it becomes a row of [Missed bars](../goals.md#missed-bars) decided by the user, as
gate 5 of 0.1 treated every bar. From `stable` on, the 0.1 promise holds for the module: additions only.

No open stage changes an interface proposed for `stable`: archives A5 (resumable inflate) is internal and
conditional; the additions named in the flags and csv notes are additive; gate 3's K1 is compiler work and leaves
`std.text` as it is; character classes stay out of `std.unicode` by decision (2026-11-27).

## 4. Work and cost per outcome

### 4.1 Evals of the built tasks: flags, csv, compress, archive

Run 032, 034, 035 and 042 as §3 says. No source change except `bench/results/`, the goals rows and the README table.
Per run so far (tasks 025-037, Large high): Zontan 3.6k to 11.1k output tokens, Go 3.6k to 16.4k, 30 to 110
seconds. A task's 12 runs are about 0.1 M output tokens and 15 minutes, so four tasks about 0.4 M. Task 042 needs no
server; 034 and 035 read local files. The runs cost the user, so each waits for the user's yes.

### 4.2 Task 043 for rand, unicode and text

None of the three had a task, so one task whose reference needs all three, `bench/tasks/043-excerpt`:
`excerpt <file> <word> [--count K] [--seed N]` prints every occurrence of `<word>` as `line:column: context`, the
column and up to 20 characters of context on each side counted in code points, found by a search from a position
(`std.text.byte_index_of`); each character outside ASCII is written as `<U+XXXX>` (`std.unicode.code_point`: the
prelude counts characters without `std.unicode`, so the count alone would not have needed it); with `--count K` below
the number of occurrences it prints K of them picked at random (`std.rand`), in file order. The cases without a pick
compare exactly; the pick is checked by the task's own `check`: K lines of the full output in file order, the same
seed twice the same, not every seed and not every unseeded run the same. `bench/blackbox.py` is unchanged. The
Zontan, Go and Python references pass; a program that takes the first K, or ignores the seed, fails. Runs: §4.1.

### 4.3 `std.postgres` to a library

- **P0, a probe outside the repository.** The module as user code without `std.native`: the session held in
  `std.task`'s `Shared[S]` or a `mut` handle, the nonce from `random_bytes`. `close` gets another name: the merge of
  `close` from `std.fs`, `std.net` and `std.postgres` ([database](../database.md) §13) holds only for std bodies, and
  there is no import alias (pilot G5). Done when it passes `tests/postgres_oracle` and `bench/perf/postgres` within
  1.05x of `std.postgres`. If the handle cannot keep the shape `transaction(db, fn() { ... })`, the probe names the
  missing piece and the outcome goes back to the user: stays `preview`, waiting for that piece.
- **P1, the repository** `zontan-lang/zontan-postgres` from a root commit, as csv and toml. An outward step: the
  user's yes.
- **P2, the core**, after gate 3 merges (one compiler branch at a time, direction §7 item 5): delete
  `lib/std/postgres.zt` and `lib/doc/std.postgres.md`; `import std.postgres` gets an E0204 that names the repository
  and how to copy it in (the hint path of `compiler/check.zt`, as for `std.sql`), `STD_MODULE_LIST` loses it,
  `compiler/stdlib.zt` is regenerated by `tools/embed.zt`; `tests/postgres_oracle`, the capability case,
  `bench/perf/postgres` and eval 036 use the copied library (036 in the form of 039); `tests/errors` and
  `tests/modules` expected text; shape S24 goes to `lib` with a `lib-postgres` probe that serves its own replies on a
  listener, as std's tests do; SPEC §9, README table, [database](../database.md) status, goals gap row 9 and the
  Missed bars scan row move to the library. `compiler/` does not import the module, so the seeds stay.
- A 0.1 program that imports `std.postgres` stops compiling with that error: loud, as direction §6.4 asks, and
  allowed for a `preview` module.
- Cost: P0 one session (large high), P2 one session (large high, compiler), P1 the user.

#### P0 result (2026-12-05): the shape holds, the bar is missed, the outcome goes back to the user

The probe is `../zontan-lib-postgres` (local, no remote): `postgres/postgres.zt` is `lib/std/postgres.zt` with the
session moved from `std.native` into `std.task`:

- `Postgres { conn: Conn, state: Shared[Held] }`. `Held` is the plain part of the session (open, busy, in
  transaction, peer, read buffer, status, transaction error); the `Conn` stays in the handle, since a `Shared` holds
  no `Conn` (E0224). A call takes the session out with one `change` (marks it busy) and puts it back with another.
  `transaction(db, fn() { query(db, ...) })` keeps its shape: the lambda captures a copy of the handle, and the copy
  names the same `Shared`. A `mut` handle cannot: a lambda cannot capture a `mut` parameter and gets a copy of what
  it captures (SPEC §4).
- The nonce is `random_bytes(18)`; `close` is `close_postgres`; the error texts are unchanged.
- Module tests 27/27 (the 26 of std, one changed, one added for the state steps), macOS. `tests/postgres_oracle` on
  the library (`oracle_postgres.zt`, `oracle.sh`): PostgreSQL 14.25 and 19.0, 148,639 value checks, 100,000
  parameters, 46 live and auth checks, 0 mismatches.
- `bench/perf/postgres`, library vs `std.postgres`, both linux-arm64 in Colima, `ZONTAN_CPUS=1`, checks agree,
  medians of 7, 15, 15 runs:

  | shape | run 1 | run 2 | run 3 (library placed as std) |
  |---|---|---|---|
  | point | 1.05x | 1.01x | 1.02x |
  | scan | 1.05x | 1.06x | 1.06x |
  | insert | 1.00x | 1.02x | 1.01x |
  | connect | 1.02x | 1.03x | 1.00x |

  Client CPU 773 vs 739 ms. Run 3 compiles the same file as `std.postgres`, so the gap is not gate 3's. Its cause:
  `std.postgres` plus one `share(0)` in `main` and nothing else changed gives scan 1.08x, point 1.01x. A program that
  calls `share`, `spawn` or `serve` is compiled with `threads` (compiler/tasks.zt:72), and every count change then
  tests for a shared object; the scan decodes 200,000 rows of counted values.

What the library costs its users besides the bar:

1. **Effects.** `query`, `run_script`, `transaction` and `close_postgres` need `uses net, task`; `connect_postgres`
   needs `uses net, rand, task`. Every caller up to `main` adds `task` (and `rand` where it connects).
2. **Another task.** `std.postgres` refuses a handle used from another task (08003) by `task_identity`, which user
   code has no counterpart of. The library serializes calls through the `Shared`: a task started by the owner may use
   the handle between the owner's calls (the module test now shows that), a call that meets a busy session gets
   08003 "in use by another task", and nothing stops another task's statement from landing inside the owner's open
   transaction. With one task the behavior is std's.

P0 named a single-task mutable cell for user code as the missing piece: state a value can name, that a lambda's copy
shares, that never crosses a task and that knows its task. Checked the same day against a smaller answer
([shared-one-task](shared-one-task.md), proposed): no cell. The library keeps `Shared[Held]`; `share` alone stops
turning on the shared-object test (scratch patch: scan 1.03x and 1.01x), one `std.task` function, `made_here`, brings
the 08003 check back, and `task` stays in the callers' `uses`. Until the user picks, `std.postgres` stays `preview`
and P1/P2 wait.

#### After P0 (2026-12-05): the bar is met

The user picked shared-one-task. With its two stages the library refuses another task with 08003, as std does, and
every bench shape is within 1.05x of `std.postgres`, with and without `spawn` in the program (numbers:
[shared-one-task](shared-one-task.md) §8). `uses net, task` stays in the callers. P1 is next and needs the user's yes.

#### P2 result (2026-12-05): `std.postgres` is out of core

- Removed: `lib/std/postgres.zt`, its doc page and the `std_opaque` builtin only it used. `import std.postgres` is
  E0204 and names the repository and the copy step. `compiler/` does not import the module; the seeds stay.
- `tests/postgres_oracle`, its mutants and the bench moved to the library; the capability case `postgres_denied` is
  gone (the denial is std.net's, covered by the `net_*` cases). Library oracle with this compiler: PostgreSQL 14.25
  and 19.0, 148,639 value checks each, 0 mismatches; mutants 4/4 caught; module tests 27/27.
- Eval task 036 copies the library beside the program.
- Shape S24 is `lib` (proofs `eval 036`, `bench/shapes/lib-postgres`): std 75.7% (81/107, was 78.5%),
  std + process 79.4%, lib 4.7%, all three 84.1%; the >= 75% target still holds.

### 4.4 `std.web` stays `preview`

It waits for web stage 8 ([web](web.md) §7: four tasks judged in headless Chrome against TypeScript with the DOM).
Stages 8 and 9 are outside the closed lists (direction §8, "Not gates"), and the task numbers 029-032 of web §7 are
taken since, so stage 8 renumbers them. Made `stable` now it would cost that stage: one build session, Chrome in the
harness, the TypeScript baseline and the runs.

## 5. Order

§4.1, §4.2 and P0 change no compiler and can run beside gate 3 at any time. P2 follows the merge of gate 3. Gate 4 is
done when §4.1, §4.2 and §4.3 are done and the decision of §4.4 is recorded in direction §9.

## 6. What the user decided

All five as proposed, 2026-12-05.

1. The reading of §2 for the nine (`std.flags`, `std.csv` and `std.unicode` stay as Go std counterparts), or the
   rule of 2026-12-01 as is (flags and csv leave too, the std headline 70.1%, below its 75% bar).
2. The definition of `stable` in §3.
3. `std.postgres` to a library (P0 to P2), or kept and made `stable` by eval 036.
4. `std.web` stays `preview` until web stage 8.
5. The agent runs of §4.1 and §4.2, which cost the user.

Open after P0 (§4.3, P0 result); point 6 settled 2026-12-05 by shared-one-task, whose bar is met:

6. Recommended: [shared-one-task](shared-one-task.md) (proposed 2026-12-05, its §9): the `Shared` library with two
   small core changes (compiler work after gate 3), then the P0 bars again. It replaces the task-local cell
   recommended here on the day of P0, which that note rejects. Or accept the `Shared` library with scan at 1.06x,
   `task` in every caller's `uses` and the cross-task gap, and go to P1. Or keep `std.postgres` in std and make it
   `stable` by eval 036 (the other branch of point 3).

Decided 2026-12-05 after the runs of §4.1: `std.flags` stays `preview`, waiting for an eval task whose agents import it
(0 of 6 runs of task 032 did), since §3 asks for a run on the module before `stable`; the missed tokens row is accepted
with its cause not measured. With §4.2 done, §4.3 done and §4.4 recorded, gate 4 is done.

Update 2026-12-06: task 044-tally (a subcommand CLI whose prompt fixes the help text and the usage errors, no module named) ran with agents, Zontan and Go, 3 runs each on Large high and Mid low: 12/12 passed, 0 of 12 on the first attempt. Zontan imported `std.flags` in 1 of 6 runs (Large high, 7,957 output tokens against 21,981 and 21,387 for the two runs that parsed by hand); on Mid low 0 of 3 did. §3 asks for a run on the module, which this is, so `std.flags` is `stable` in the README. The evidence is one run in six.

## 7. Drift found

- [shapes](../shapes.md) S42 named `eval 041` as a proof; 041 is the signals task and the archives task is
  042-repack (the archives design said 041 before the signals task took the number). Fixed with this note.
- [web](web.md) §7 names tasks 029-032, numbers other tasks hold since (§4.4).

## Sources read and not opened

Read: this repository (std modules and their line counts on main 22071ce6, the notes direction §6.4 and §8 and §9,
shapes, goals, archives, database, web, memory-safety, pilot-library, shared-one-task, and the agent-run records in
`bench/results/`). Named in §1 as "Go std" counterparts, the baseline of every bar, with no record of what was read of
each: `math/rand`, `unicode/utf8`, `bytes`, `strings`, `flag`, `encoding/csv`, `compress/*`, `hash/crc32`,
`archive/zip`, `archive/tar`; and in §1 and §2 that Go keeps database drivers such as `pgx` outside its standard library
(no record of what was read). The evals compare Zontan, Go and Python reference programs by black-box cases (§4.1,
§4.2). PostgreSQL 14.25 and 19.0 served the oracle of the P0 and P2 results (§4.3). A TypeScript baseline judged in
headless Chrome is named for web stage 8 (§4.4), not yet run. No record of any implementation code of another project
opened.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.

# Pilot libraries: `std.csv` and a toml library written outside the repository

Two pilots for gate 3 of release 0.1: `std.csv` rewritten as user code (sections 1 to 7) and a toml 1.0 reader and
writer of another shape ([second pilot](#second-pilot-toml), sections 8 to 14). Each has its own "decide before the
freeze" list.

Status of the csv pilot: done 2026-11-30, gate 3 of release 0.1 ([direction](../direction.md) §8). Nothing in the compiler, std or SPEC
changed. The library is a local repository, `../zontan-lib-csv` (no remote, no licence file):
tag `natural` (c20ba38) is the first version, written the way a library author would; tag `tuned` (46c9559) is the
same library after one tuning pass that uses only what user code can reach. Measured with the compiler of main
b4fafc2.

## Decide before the freeze

**No gap that the pilot met has to be decided before the freeze.** Every one is additive: it can be added after 0.1
without changing what an existing program means. Three of them stay additive only under a condition, and that
condition is what to confirm before the freeze:

| Gap | Stays additive if | Breaks old programs if |
|---|---|---|
| G1, G2: a byte search for library code | the new functions go into a standard module | they go into the prelude after 0.1 (the prelude closes at 0.1, §6.4); before 0.1 the prelude is still open |
| G5: no import alias | `as` is a word only inside an import list (`import std.csv (parse_csv as std_parse_csv)`) | `as` becomes a reserved keyword: today it is a valid name (`fn as(x: Int)` compiles) |
| Fourth-review limit, not met here: every field of a `pub struct` is public | private fields are opt-in, added later | the default flips to private: every importer that builds or reads such a struct breaks |

Decided 2026-11-30 ([direction](../direction.md) §6.4, "Points from the pilot library"): the three "stays additive"
columns are the rule, and nothing else is decided now.

## Result at a glance

| Question | Answer |
|---|---|
| Can user code reproduce `std.csv` without `std.native`? | Yes. Same five names, signatures, results and error text; the seven intrinsics are replaced by prelude functions |
| Correct? | Its 12 tests pass plain, `--no-opt` and `--guard-heap` (Linux arm64); the Go oracle finds 0 mismatches over 100,000 texts and 100,000 row lists, and catches both of its mutants with the counts std's version gives (248, 10,127) |
| As fast as std? | The natural version is not: 1.45x to 4.26x std's time on the four rows. The tuned version is close on parse (1.09x, 1.16x) and still behind on write (1.42x, 1.71x) |
| Why | Width: std reads 8 bytes per step (`scan_byte`, `str_word`), a byte loop reads 1. Bounds and overflow checks are 2.7% of the samples, not the cause. Building text as a list of pieces costs 1.7x and 27-46 MB more memory |
| Name clash with std.csv | E0203 on the second import; a two-line bridge module renames a function; a type cannot be renamed, only left unnamed |
| Limits of the fourth review that a csv library meets | none of the four. csv is a library of functions over prelude types, the easiest kind (§6) |

## 1. What was built

Layout, as `zontan doc libraries` prescribes:

```text
zontan-lib-csv/
  csv/csv.zt          module csv; the library and its 12 test blocks (std.csv's, unchanged)
  oracle_check.zt     tests/csv_oracle/check.zt with `import csv.csv (parse_csv, csv_text)`
  oracle/oracle.go    tests/csv_oracle/oracle.go, unchanged
  oracle.sh           tests/csv_oracle/run.sh pointed at the files above
  bench_csv.zt        bench/perf/csv/csv.zt with the same one-line import change
  bench/csv.go        bench/perf/csv/csv.go, unchanged
  bench/run.sh        builds std's bench, the library's and Go's; measures on macOS or in zt-perf Docker
  bench/measure.py    median of N runs per op, peak RSS, binary size
```

The programs that use the library sit at the repository root, beside `csv/`, because a module imports only from its
own directory and below. Copying `bench_csv.zt` and changing one import line was all the bench needed; the oracle
program also had its module header renamed, because a module is named after its file.

How each intrinsic was replaced:

| `std.native` intrinsic | Natural version (`natural`) | Tuned version (`tuned`) |
|---|---|---|
| `scan_byte(s, b, from, to)` | `find_byte`: a `while` loop over `byte_at` | `find_byte`: `le64(to_bytes(s), at)` 8 bytes at a time with a zero-byte test, a byte loop for the last 0-7 bytes |
| `str_word(s, at)` in `needs_quotes` | four `field.contains(...)` calls | one byte loop testing four bytes |
| `new_str`, `put_str`, `set_byte_len` | a `List[Str]` of pieces, `join("")` once | `out.text = out.text + piece` on one `Str` |
| `str_from_bytes` (tests only) | `to_text(b"\xef\xbb\xbf")` | same |
| `fail` (bad separator) | `requires is_separator(separator)` on the two `_with` functions | same |

Lines before the tests: std 294, `natural` 274, `tuned` 297.

`requires` turned out better than `unreachable`, the first replacement tried: `unreachable("...")` prints
`unreachable: csv separator: ...`, the wrong word for a caller's mistake, while `requires` prints
`requires failed: \`is_separator(separator)\` in \`parse_csv_with\` with text = "a,b\na,b...", separator = "ab"` at the
caller's line, with long values cut. The abort text differs from std's (`std.csv separator: ...`); docs/csv.md §1
specifies an abort, not its words.

## 2. Correctness

- `zontan test csv/csv.zt`: 12 passed, plain and `--no-opt`, macOS and Linux arm64 (Docker, a Linux compiler built
  from b4fafc2). `--guard-heap`: 12 passed on Linux arm64. On macOS the round-trip test stops at the guard heap's cap
  (`guard heap full: over 30,000 guarded objects`), and so does std's own suite (`zontan test --guard-heap std.csv`:
  11 passed, 1 failed): macOS counts every allocation against the cap ([memory-safety](memory-safety.md)), so this
  is a limit of the tool on macOS, not of the library.
- Oracle, both tags: 100,000 texts, 0 mismatches; 100,000 row lists, 0 mismatches.
- Mutants: `""` read as the end of the field, 248 mismatches; `\r` before `\n` kept, 10,127, the counts of std's
  version (docs/csv.md §9). On `tuned` also: a match index off by one in `find_byte` fails 10 of 12 tests; ending the
  word loop one word early is an equivalent mutant (the tail loop takes the rest), 0 mismatches as expected.

## 3. Speed and resources

Linux arm64 Docker (`zt-perf`), `ZONTAN_CPUS=1`, median of 5 runs, all four programs in one run, 200,000 records
(`bench/run.sh docker`):

| Op | std | natural | tuned | Go | natural / std | tuned / std | tuned / Go |
|---|---|---|---|---|---|---|---|
| parse plain | 20.7 ms | 40.9 ms | 24.0 ms | 37.3 ms | 1.97x | 1.16x | 0.64x |
| write plain | 16.5 ms | 70.4 ms | 28.3 ms | 26.3 ms | 4.26x | 1.71x | 1.08x |
| parse quoted | 48.1 ms | 69.6 ms | 52.6 ms | 49.3 ms | 1.45x | 1.09x | 1.07x |
| write quoted | 29.8 ms | 87.4 ms | 42.5 ms | 46.4 ms | 2.93x | 1.42x | 0.92x |
| peak RSS | 61 MB | 88 MB | 61 MB | 104 MB | | | |
| binary | 151,824 B | 152,384 B | 154,048 B | 2,426,604 B | | | |

An earlier Docker run of std, natural and Go alone gave natural / std 1.86x, 4.15x, 1.43x, 2.95x. macOS (same
build, `bench/run.sh mac`): natural / std 2.11x, 5.16x, 1.52x, 3.44x; tuned / std 1.16x, 1.99x, 1.07x, 1.51x.

Every row of `natural` is a clear loss (over 1.10x std). So are parse plain, write plain and write quoted of `tuned`.

## 4. Causes

Each cause was isolated by an A/B in the other direction: std's own `csv.zt` with one intrinsic at a time replaced
by the library's code, loaded with `ZONTAN_STD_DIR` (no compiler rebuild), on macOS, median of 5. When all three
replacements are applied together std's time equals the library's (s123 against natural: 2.08x against 2.04x,
5.10x against 5.17x, 1.55x against 1.49x, 3.34x against 3.39x), so nothing is left unexplained.

| Replacement in std | parse plain | write plain | parse quoted | write quoted | peak RSS |
|---|---|---|---|---|---|
| none (control) | 0.98x | 1.01x | 1.00x | 0.98x | 63 MB |
| `scan_byte` by a byte loop | 2.02x | 0.99x | 1.51x | 1.01x | 63 MB |
| writer buffer by a list of pieces + `join` | 1.00x | 1.66x | 1.01x | 1.80x | 109 MB |
| `needs_quotes` word scan by four `contains` | 1.00x | 4.59x | 1.01x | 2.54x | 63 MB |

And in the library, one change at a time against `natural` (macOS):

| Change | parse plain | write plain | parse quoted | write quoted |
|---|---|---|---|---|
| `natural` | 2.13x | 5.14x | 1.48x | 3.37x |
| `find_byte` with `le64` | 1.17x | 5.17x | 1.07x | 3.36x |
| `needs_quotes` as one byte loop | 1.98x | 2.41x | 1.51x | 2.26x |
| `needs_quotes` with `le64` | 2.10x | 2.74x | 1.46x | 2.30x |
| writer `out.text = out.text + piece` | 2.06x | 4.67x | 1.43x | 2.65x |
| writer on `Bytes`, `to_text` at the end | 2.00x | 4.76x | 1.50x | 2.72x |

Per row:

- **Parse (both inputs).** The whole loss is `scan_byte`. The intrinsic tests 8 bytes per step in the runtime; the
  byte loop tests one. A dynamic instruction mix of the natural bench (`zt-asm-stats/asm_mix.py`, Docker) puts 2.7% of
  the samples in checks, so bounds and overflow checks are not the cause: the width is. User code can get most of it
  back with `le64` over `to_bytes(text)` (no copy) and a zero-byte test (1.09x and 1.16x std in Docker), but that is
  twenty lines of bit tricks every library would repeat. What would close it: a byte search as a std function, or the
  compiler turning a byte-search loop into a word scan (the vectorizer, a non-gate of §8).
- **Write, the field test.** Four `contains` calls per field are the natural way to ask "does this field need
  quotes", and the largest single loss (4.59x on write plain): each is a full substring search with its own call, on
  fields of six bytes on average. One byte loop halves it. A word scan, which std uses, does not help user code: `le64`
  aborts past the end of the bytes, so every field shorter than 8 bytes goes to the byte loop; std's `str_word` may
  read past the end of a string. What would close it: a std function that finds the first of a set of bytes (the C3
  kernel docs/csv.md §10 kept for later), or a fast path in the runtime for `contains` with a one-byte needle.
- **Write, the text building.** A list of pieces joined once is the natural builder; it costs 1.7-1.8x and 27 MB
  (Docker) to 46 MB (macOS) of peak memory. `out.text = out.text + piece` appends in place when the string has one
  owner, so it runs within about 10% of std's buffer and at std's memory. The compiler does this on purpose
  ([optimizations](../optimizations.md), "`push`/`+` update it in place"), but SPEC §11 promises it only for
  `push`, `insert` and index assignment: a library author reading the SPEC has no reason to prefer `+` over a list.

After tuning, the write rows are still 1.42x and 1.71x std (Docker); the remainder is the byte loop of `needs_quotes`
against std's word scan.

## 5. Gaps met

| # | Gap | Where it was met | Kind | Proposal |
|---|---|---|---|---|
| G1 | No byte search for user code (`scan_byte` is std-only) | `find_byte`; parse 1.45-1.97x std | additive in a std module; a prelude name only before 0.1 | a std function such as `find_byte(s, byte, from, to) -> Int`, or the vectorizer recognising the loop. Compiler gap: goals general-purpose coverage step 3. Closed on branch `byte-search`: `std.text.byte_index_of` (`Str` and `Bytes`), parse 1.15-1.21x std against 1.45-1.97x before ([byte-search](byte-search.md) §8) |
| G2 | No scan for the first of several bytes, no word read that may pass the end | `needs_quotes`; write up to 4.26x std natural, 1.71x tuned | additive (same condition as G1) | a std function for the first of a set of bytes, or a runtime fast path for `contains` with a one-byte needle (no API change). Closed on branch `byte-search`: `std.text.byte_index_of_any`, write 1.33-1.61x std against 2.9-5.2x before (§8) |
| G3 | The cheap way to build a string is undocumented | the writer; 1.7-1.8x and up to +46 MB with the natural list of pieces | additive (documentation) | SPEC §11: `s = s + t` appends in place when `s` has one owner, as `push` does. Closed on branch `byte-search`: documented, peak memory equals std's (§8) |
| G4 | No word in the docs on how a library rejects a caller's mistake | the separator check; `unreachable` reads wrong | additive (documentation) | done 2026-11-30: `zontan doc libraries` says to check arguments with `requires` |
| G5 | No import alias | probe: `import std.csv (parse_csv)` and `import csv.csv (parse_csv)` in one file | additive if `as` stays contextual (see the top) | today: a bridge module (`pub fn parse_csv_std(text: Str) -> ... { parse_csv(text) }`) renames a function; a type with a clashing name can be used only unnamed (by inference) in that file. Later: `import m (a as b)` |
| G6 | E0203 on an import does not say where the first name came from | the same probe: "`parse_csv` is already declared in this module" | additive (diagnostic) | name the earlier import and point at the bridge-module workaround in the hint |
| G7 | A one-module library has a stuttering path: `import csv.csv (...)` | the layout | additive | none proposed: name the file after what it holds, or ship one file flat (`import csv (...)` loads `csv.zt`) |
| G8 | `--guard-heap` on macOS stops at its cap on an allocation-heavy test, std's included | the library's round-trip test | additive (tooling) | done 2026-11-30: `zontan doc libraries` says the flag is meant for Linux |

The speed left after G1-G3 was closed in the compiler by gate 3 of release 0.2: every row within 1.10x `std.csv`
([outside-speed](outside-speed.md) §6.2).

Not gaps: module identity (std.csv's module and the library's are both named `csv` and meet in one program without
trouble), `zontan test csv/csv.zt` from any directory, the effects (the library is pure, nothing to declare), the
oracle and bench switching by one import line.

## 6. Limits of the fourth review that this library does not meet

csv takes and returns `Str` and `List`, has no type of its own in its API and no generic function, so it exercises
none of the four limits. Their kind, from the language rules rather than from this pilot:

| Limit | Kind |
|---|---|
| no import alias | G5 above |
| every field of a `pub struct` is public | additive if private fields are opt-in; breaking if the default flips (see the top) |
| generics without bounds | additive: a bound is new syntax that no program has today |
| no `push`, `get`, `len` on a user type (E0203) | additive: direction §6.4 already records that letting user functions share a prelude name by type "can still be added later" |

The first library to hit the second limit would be one with an opaque type of its own, a parser state or a client
connection: the evidence for or against private fields comes from such a library, not from csv.

## 7. Re-running

From `../zontan-lib-csv` with `R` the zontan repository:

```sh
$R/bin/zontan test csv/csv.zt                     # also --no-opt; --guard-heap on Linux
ZONTAN=$R/bin/zontan sh oracle.sh                 # local Go, under 2 s
ZONTAN=$R/bin/zontan ZONTAN_REPO=$R sh bench/run.sh mac 5
ZONTAN=$R/bin/zontan ZONTAN_REPO=$R sh bench/run.sh docker 5   # takes the Docker lock
```

The A/B of §4 generates std variants from `lib/std/csv.zt` and builds `bench/perf/csv/csv.zt` with
`ZONTAN_STD_DIR=<variant>`; the scripts were scratch files of this session and are not kept.

# Second pilot: toml

Status: done 2026-12-01, the second check of gate 3 added by "Decisions of 2026-12-01" ([direction](../direction.md)
§8). Nothing in the compiler, std or SPEC changed. The library is a local repository,
`../zontan-lib-toml` (no remote, no licence file), head 6278295. Measured with the compiler of
main 078b2e0, on macOS arm64.

toml was chosen for what csv never needed: state carried through a parse (the current table, dotted keys, arrays of
tables), a value type of its own (a recursive enum), a generic container with ordered keys, and errors with a
position.

## 8. Decide before the freeze

**No gap of this pilot breaks old programs if it is closed after the freeze.** One of them stays additive only under
a condition that is new, and that condition is the one point to confirm:

| Gap | Stays additive if | Breaks old programs if |
|---|---|---|
| T7: a user type cannot choose its text in `"${x}"` | the hook is a name user code cannot declare today: `to_str` chosen by the type of its first argument (the §6.4 way out for prelude names; `fn to_str(e: TomlError)` is E0203 today), or new syntax | interpolation starts calling an ordinary name (`text`, `display`, `describe`): a program that declares such a function today would print something else |
| T8: every field of a `pub struct` is public | private fields are opt-in per field (the rule of §6.4 already) | the default flips to private |

Decided 2026-12-01 ([direction](../direction.md) §6.4, "Points from the toml pilot"): T7's "stays additive" column is
the rule.

T8 is not a new decision. §6.4 waited for "the first library with an opaque type"; this is it, and the evidence is
for private fields as an opt-in, not against the rule: `OrderedMap { keys, values }` keeps an invariant across two
fields (every key of `keys` is in `values`), any importer can break it, and the writer then aborts inside the
library.

## 9. Result at a glance

| Question | Answer |
|---|---|
| Can user code write a toml 1.0 library? | Yes: parser, writer and value type, 1,340 lines in three modules including 9 test blocks, no `std.native` |
| Correct? | toml-test v2.2.0, TOML 1.0 list: 679/679 (205 valid, 474 invalid), and every valid file round-trips through the writer. Python `tomllib` oracle: 500,000 generated cases (seeds 1 to 5), 0 mismatches, and the writer's output of every accepted case re-read by `tomllib`, 0 mismatches. The oracle found one real parser bug |
| Fast? | Linear on four document shapes up to 100,000 items, 0.11x to 0.13x `tomllib`'s time, but only after a workaround: the natural tree update was quadratic (T1) |
| Can its value enum meet `std.json` in one file? | Yes: `toml_test.zt` imports both; `Json*` and `Toml*` variants do not clash |
| Limits of the fourth review that toml meets | all four: bounds (T4), prelude names on a user type (T5), the alias (T6, avoided by prefixing every name), public fields (T8) |

## 10. What was built

```text
zontan-lib-toml/
  toml/value.zt       enum Toml (TomlStr, TomlInt, TomlFloat, TomlBool, TomlDateTime, TomlLocalDateTime,
                      TomlLocalDate, TomlLocalTime, TomlArray, TomlTable), OrderedMap[V], accessors toml_*
  toml/parse.zt       parse_toml(text) -> Result[Toml, TomlError], TomlError { line, column, message }, toml_error_text
  toml/write.zt       toml_text(doc) -> Str requires is_toml_table(doc)
  tags.zt             toml-test's tagged JSON form of a value, shared by the two checks below
  toml_test.zt        runs the toml-test 1.0 list, valid files also round-tripped
  fetch_suite.sh      downloads toml-test v2.2.0 by sha256 pin into ~/.cache/zontan-native/toml-test (never committed)
  oracle/oracle.py    Python 3.13 tomllib: `gen N SEED` (random documents plus mutations), `verify FILE`
  oracle_check.zt     reads the generated cases, compares with the library, writes the writer's output back
  oracle.sh           gen, check, verify in one run
  bench_toml.zt       parse and write time of one file
  bench/run.py        generates the four shapes, times the library against tomllib
```

The parser is a `struct Parser { text, pos, end, depth }` passed as `mut` through small functions that read
`byte_at`. The tree under construction is an internal `enum Node { Leaf(Toml), Branch(Table), Branches(List[Table]) }`
with `struct Table { kind, keys, children: Map[Str, Node] }`; `open_header` and `put_value` walk it recursively and
enforce toml's rules on where a header or a dotted key may add (the table `kind`: implicit, header, dotted). The tree
is frozen into `Toml` at the end. The error position is a byte offset until the error path turns it into a line and a
column in characters. The writer puts plain values first, then `[a.b]` sub-tables and `[[a.b]]` arrays of tables,
keys bare when they can be, strings escaped, datetimes in canonical form.

Choices the library made, and why: `TomlDateTime` is a record variant and the table type is called `OrderedMap`
because a variant and a type cannot share a name (T3); `OrderedMap` is generic in the value only, keys are `Str` (T4);
every public function is prefixed `toml_` (T5, T6); errors print through `toml_error_text` (T7). A float literal out
of range (`1e400`) is an error, because `to_float` gives `None` there; `tomllib` gives `inf`, so the oracle keeps its
exponents small. Year 0000 is accepted (RFC 3339 allows it); the oracle skips it because Python's `datetime` cannot
hold it.

## 11. Correctness

- `zontan test` on the three modules: 2 + 5 + 2 passed, plain and `--no-opt`.
- toml-test v2.2.0, `tests/files-toml-1.0.0`: 679/679, 0.16 s with `--no-opt`. Every valid file is also written and
  read back, and compared with the first read through the tagged form.
- Oracle: seeds 1 to 5 at 100,000 cases each, 0 mismatches. About 46% of the cases are accepted (the mutations make
  the rest invalid), and every accepted case's written text is re-read by `tomllib`, 0 mismatches. Datetimes are
  compared at microsecond precision, `tomllib`'s.
- The oracle found one bug that toml-test did not: a token with `-` at byte 4 (`+17e-775290_206308`) was read as a
  date. The date test now needs four digits before the `-`; the case is a test block.
- Mutants, seed 1 (oracle mismatches / toml-test failures): leading zeros accepted 66 / 9; dotted keys allowed into a
  table that has a header 42 / 3; five closing quotes of a multi-line string keep one 6,683 / 2.

## 12. Speed

macOS arm64, best of 5, one file per shape and size (`bench/run.py`); `tomllib` is Python's, a pure-Python parser,
so the ratio says only that the library is not slow, not that it is fast. There is no toml in Go's std.

| Shape | n | parse, natural (6adfec9) | parse (6278295) | write | tomllib | parse / tomllib |
|---|---|---|---|---|---|---|
| `key{i} = i` in one table | 10,000 | 2.1 ms | 2.1 ms | 0.5 ms | 17.5 ms | 0.12x |
| | 100,000 | | 25.0 ms | 6.6 ms | 187 ms | 0.13x |
| `[[item]]` with two keys | 1,000 | 2.2 ms | 0.5 ms | 0.1 ms | 4.8 ms | 0.11x |
| | 10,000 | 264 ms | 5.6 ms | 1.3 ms | 48.5 ms | 0.12x |
| | 100,000 | | 60.5 ms | 16.0 ms | 505 ms | 0.12x |
| `[t{i}]` with one key | 10,000 | 87.5 ms | 4.4 ms | 0.9 ms | 35.4 ms | 0.12x |
| | 100,000 | | 52.0 ms | 14.0 ms | 407 ms | 0.13x |
| `a.b.k{i} = i` | 10,000 | 224 ms | 3.2 ms | 0.5 ms | 29.3 ms | 0.11x |
| | 100,000 | | 33.3 ms | 5.6 ms | 295 ms | 0.11x |

The natural version grows about 100 times from 1,000 to 10,000 items on the three shapes that add to an existing
table; at 100,000 items it would take seconds to minutes, so those rows were not run. The cause is T1.

## 13. Gaps met

| # | Gap | Where it was met | Kind | Proposal |
|---|---|---|---|---|
| T1 | The map-take pass does not fire when an early return sits between the read and the put | `open_header`, `put_value`: `match t.children.get(key) { Some(Branch(found)) => { let mut child = found; ...?; t.children[key] = Branch(child) } }` copies the child, and for an array of tables the whole list, on every line: quadratic (10,000 items 264 ms) | additive (compiler) | in the compiler: take anyway and put the value back on the early exits, which return the `mut` parameter to the caller. Today: `t.children = t.children.remove(key)` before changing the value (4 lines, linear, 0.12x tomllib). A probe without the tree: a `Result`-returning get-change-put with one `return Err` before the put is quadratic (10,000 updates 12 ms, 40,000 198 ms), the same function without it is linear |
| T2 | No re-export | a program importing `Toml` from `toml.parse`, which imported it from `toml.value`: E0205 "module `toml.parse` has no item", and the hint does not name `toml.value` | additive (an explicit re-export is new syntax; the hint is a diagnostic) | a hint naming the module that declares the item; later, if wanted, an explicit `pub` on an import |
| T3 | Variants and types share one namespace | `enum Toml { TomlTable(TomlTable) }` with a `struct TomlTable`: E0203 | additive (forbidden today) | none: the library names the payload differently (`OrderedMap`) or uses a record variant (`TomlDateTime { date, time, offset_minutes }`) |
| T4 | Generics without bounds | `struct Ordered[K, V] { keys: List[K], values: Map[K, V] }`: E0228 | additive (new syntax) | keys fixed to `Str`, which is all toml needs |
| T5 | A user type cannot have `get`, `len`, ... (prelude names) | `pub fn get[V](m: Ordered[V], key: Str)`: E0203; and inside that module `m.values.get(key)` then resolves to the user's `get` (E0220) | additive (§6.4: a user function chosen by the type of its first argument) | prefixed names: `toml_field`, `toml_item`, `toml_str`, ... |
| T6 | Two libraries' functions of one name cannot meet in a file | `import std.json (as_int)` and `import lib.toml (as_int)`: E0203 | additive: G5 again | prefixed names; a bridge module |
| T7 | A user type cannot choose its text | `print("${err}")` of a `TomlError` prints `TomlError { line: 1, column: 5, message: "expected a value" }`; the library exports `toml_error_text` | additive under the condition of section 8 | `to_str` for a user type, chosen by the type of its first argument |
| T8 | Every field of a `pub struct` is public | an importer builds `OrderedMap { keys: m.keys.push("c"), values: m.values }`; `toml_text` then aborts at `write.zt:42` with `key "c" is not in the map` | additive if opt-in (section 8) | private fields opt-in per field; today the invariant is documented and broken input aborts loudly, it never writes wrong text |

Not gaps: `std.json` and `toml.value` in one program; a recursive enum through a generic struct
(`TomlTable(OrderedMap[Toml])`) and `empty_ordered()` typed from a `let` annotation; `requires is_toml_table(doc)` on
the writer, which compiles and reads well; `to_float` giving `Some(0.0)` on `17e-775290206308`, as documented;
`std.unicode from_code_point` for `\u` escapes; `read_bytes` then `to_text` to count invalid UTF-8 as a rejection.

## 14. Re-running

From `../zontan-lib-toml` with `R` the zontan repository and `P` a Python with `tomllib`
(3.11 or later):

```sh
for m in value parse write; do $R/bin/zontan test toml/$m.zt; done   # also --no-opt
sh fetch_suite.sh && $R/bin/zontan run toml_test.zt ~/.cache/zontan-native/toml-test/v2.2.0
ZONTAN=$R/bin/zontan PYTHON=$P sh oracle.sh 100000 1                   # about 8 s
$R/bin/zontan build bench_toml.zt -o /tmp/bench_toml && $P bench/run.py /tmp/bench_toml <work dir> 5
(cd oracle && $P -m unittest)                                          # the generator's own tests
```

## Sources read and not opened

Read: this repository (its std.csv, SPEC, docs and notes: direction §6.4 and §8, optimizations, memory-safety,
byte-search, outside-speed). Used as test material and measured as black boxes: the toml-test suite v2.2.0 with its TOML
1.0 list (§10, §11; fetched by sha256 pin, never committed), Python 3.13 `tomllib` as the oracle and the speed baseline
of the toml pilot (§10 to §12), and Go as the csv oracle and baseline (§2, §3). RFC 3339 is cited in §10 for year 0000,
and the TOML 1.0 format is the subject of the second pilot; the note does not list a specification document among its
sources. std.json is named in §9 as the module the value enum was made to coexist with in one file. No record of any
implementation code of another project opened.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.

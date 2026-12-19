# Byte search and text building for code outside std

Status: APPROVED 2026-12-01 (branch `byte-search` from main 078b2e0): the user approved the six points of §10 as
written. First item of the core speed order ([direction](../direction.md) §8, "Decisions of 2026-12-01"),
closing gaps G1, G2 and G3 of the [pilot library](pilot-library.md).

Why: a library written the natural way took 1.45x to 4.26x std's time in the pilot, because std scans text eight
bytes at a step with `scan_byte` and `str_word` (`std.native`, which user code cannot import) and a library scans
one byte at a step. The repository itself wrote the missing helper four times: `find_byte` (compiler/body.zt and
the csv library), `find_byte_index` (compiler/zontan.zt), `find_bytes` (lib/std/tls_x509.zt). Direction §6.4
already fixed where the answer goes: a standard module, never the prelude.

## Decisions at a glance

Each point was decided for agents; the reason is in the section named.

| Question | Decision |
|---|---|
| Module | `std.text`, the home of text functions once the prelude closes at 0.1 (§2) |
| Search for a part | `byte_index_of(s, part, from) -> Option[Int]` and `byte_index_of(s, part, from, to)`; `s` and `part` are both `Str` or both `Bytes` (§2) |
| Needle | A `Str` (or `Bytes`), never a raw byte number: a one-byte part takes the scan kernel, and a match is always a character boundary (§2.2) |
| Result | `Option[Int]`, no `-1` and no `to` sentinel; it costs nothing once the compiler threads it (§3) |
| Bad range | Aborts unless `0 <= from <= to <= byte_len(s)`, as `byte_slice` does (§2.1) |
| First of a set of bytes | `byte_index_of_any(s, set, from, to)`, stage 2, after an experiment on its set-up cost; no prepared-set type (§4) |
| Text builder | None. `s = s + t` on one `Str` is the builder: 1-13% behind std's private buffer, same memory. SPEC §11 and `zontan doc libraries` say so (§5) |
| List of pieces in a struct field | Not rewritten by the compiler in this note; documented instead (§5.2) |
| Compiler work | Three small general items the API rests on: `fail` as a dead end, the one-byte path inlined, literal needles folded (§3) |
| Kernels | None. No new `std.native` entry, no audit row; x86-64 and wasm run the same code (§6) |
| `std.regex` filter prefix row | Leaves this note: its cause is `read_lines`, not the search. Recorded cause corrected, own item (§7) |
| Bars | Natural csv library with the new functions: parse <= 1.10x std, write <= 1.25x std, peak memory = std's (§8) |
| SPEC cost | About 150 Small tokens for the module row, 6 for the cost clause (§2.4, §5.1) |

## 1. What the measurements say

Apple M4 Pro, quiet machine (2026-12-01, load about 2.5, no other container), compiler of main 078b2e0,
`ZONTAN_CPUS=1`, 200,000 records (1.6 million fields of about 6 bytes). Every ratio is to `std.csv` on
`bench/perf/csv`, best of 9 rounds with all eleven variants interleaved; the median of the rounds is within 0.04
of the best on every cell but one (the natural parse plain row in the container: 1.80x best, 1.94x median).
"macOS" is native arm64, "Linux" is the `zt-perf` arm64 container on the same machine. std's own times: parse
plain 17.2 ms macOS and 18.8 ms Linux, write plain 11.5 and 14.7, parse quoted 40.8 and 43.7, write quoted 22.5
and 26.7.

### 1.1 How agents and the repository work on text

`bench/results` holds 482 Zontan episodes and 490 distinct final programs.

| Fact | Count |
|---|---|
| Episodes that tried a byte-search or builder name that does not exist | 0 (E0200 names are `field`, `as_int`, `as_list`, `Unit`, `hex`, ...) |
| Final programs using `chars(` / `starts_with(` / `split(` / `join(` / `contains(` / `index_of(` | 378 / 294 / 264 / 223 / 93 / 47 |
| Final programs using `byte_at(` / `to_bytes(` / `le64(` | 7 / 4 / 0 |
| Text building: `.join("")` / a list field pushed and later joined / a `mut List[Str]` parameter joined / `s = s + ...` | 43 / 29 / 7 / about 60 |

Byte-offset code is library code, not agent code, and there is no evidence for what an agent would guess first.
The names below therefore follow the prelude's own pattern, not a guess. One trace of a guess exists:
`import std.text` is on the checker's list of wrong module names that E0204 redirects to `std.unicode`
(compiler/check.zt, [unicode](../unicode.md)); stage 1 takes it off that list and keeps the redirect for the
names (§2.3).

### 1.2 Byte search (G1): what each part of a signature costs

The library's `find_byte` replaced by a function in a std module (`ZONTAN_STD_DIR`, no compiler rebuild):

| Variant | parse plain, macOS / Linux | parse quoted, macOS / Linux |
|---|---|---|
| natural byte loop over `byte_at` (today) | 1.98x / 1.80x | 1.45x / 1.43x |
| `scan_byte` wrapper: Int byte, Int result, no check | 1.03x / 1.02x | 1.01x / 0.99x |
| + abort unless `0 <= from <= to <= byte_len(s)` and `0 <= byte <= 255` | 1.11x / 1.09x | 1.09x / 1.07x |
| + `Option[Int]` result, check written as `return fail(...)` in the same function | 1.31x / 1.28x | 1.26x / 1.24x |
| + `Option[Int]` result, check in a helper function | 1.13x / 1.10x | 1.11x / 1.12x |
| `Str` needle (one-byte dispatch), `Option[Int]`, helper check: the proposed form, as a prototype | 1.33x / 1.26x | 1.21x / 1.20x |

Read with the IR beside it:

- **`Option[Int]` is free when the compiler threads it.** The IR has 0 `make Option` with the helper check and 24
  with `return fail(...)`. An Option result across a call is already two registers (`-> (Int, Int)` in the IR).
  The 24 come from one gap: the value of `builtin fail` flows into the merge block, so `known_variants.zt` sees an
  edge without a made value. Every std body that writes `return fail(...)` before returning an Option or a Result
  pays it today.
- **The range check is the floor**: 7-9% over the unchecked wrapper, with or without the Option.
- **The `Str` needle is 7-18% behind the Int byte only because it is not inlined**: two calls deep plus the kernel
  call. `fast_paths.zt` splices a callee whose entry chain returns after at most 8 plain instructions; the
  prototype's entry is longer. `byte_len` and `raw_byte_at` of a literal needle do not fold.
- **There is no missing one-byte fast path in the runtime.** `contains`, `index_of`, `split` and `replace` already
  scan for the first byte with `scan_byte` (`find_text` in lib/runtime.zt). What the pilot lacked is a search that
  takes a start offset and returns one.
- `scan_byte` reads 8 bytes per step and clamps its range ([native-audit](native-audit.md) row "clamped");
  `str_word` is checked (past the end gives 0). A std function over the two adds no native entry.

### 1.3 First of a set (G2) and text building (G3)

std writes a field in about 8 ns, so a call per field is visible.

| Change | write plain, macOS / Linux | write quoted, macOS / Linux | peak, macOS / Linux |
|---|---|---|---|
| std | 1.00x | 1.00x | 63 / 61 MB |
| natural library (four `contains`, a list of pieces) | 5.25x / 4.36x | 3.38x / 2.94x | 109 / 88 MB |
| std with its buffer replaced by `out.buffer = out.buffer + text` | 1.13x / 1.09x | 1.04x / 1.01x | 63 / 61 MB |
| std with `needs_quotes` replaced by the prototype `byte_index_of_any` | 1.53x / 1.40x | 1.23x / 1.20x | 63 / 61 MB |
| std with both | 1.65x / 1.52x | 1.30x / 1.24x | 63 / 61 MB |
| natural library + `byte_index_of` + `byte_index_of_any` + `+` writer | 1.64x / 1.50x | 1.35x / 1.30x | 63 / 61 MB |
| the same library, parse rows | 1.30x / 1.27x plain | 1.21x / 1.20x quoted | |

- **`+` on a `Str` field is the builder**: 1-13% behind std's private buffer at the same memory.
- **The set search loses 20-53% to std's inline word scan.** The prototype (Zontan over `str_word`, sets of 1 to 4
  bytes, exact zero-byte test) builds four broadcast words on every call, where std builds them once per record,
  and it is a call per 6-byte field.
- **A local list of pieces is already rewritten**: `parts.push(..)` in a loop followed by `parts.join("")`
  compiles to an in-place `concat` (`compiler/joined.zt`; IR checked; 28.9 ms and 67 MB, identical to the `+` form
  at 3 million rounds). A list held in a struct field or a `mut` parameter across functions, the pilot's
  `Writer { pieces }`, is not: 1.66-1.80x and +46 MB there.
- Binary size: the std functions cost 16 to 320 bytes when used and nothing when unused. A `fail` message with an
  interpolation added 16 KB in the prototype, so the messages are constants.

## 2. `std.text`

```zontan
import std.text (byte_index_of, byte_index_of_any)

pub fn byte_index_of(s: Str, part: Str, from: Int) -> Option[Int]
pub fn byte_index_of(s: Str, part: Str, from: Int, to: Int) -> Option[Int]
pub fn byte_index_of(b: Bytes, part: Bytes, from: Int) -> Option[Int]              stage 3
pub fn byte_index_of(b: Bytes, part: Bytes, from: Int, to: Int) -> Option[Int]     stage 3
pub fn byte_index_of_any(s: Str, set: Str, from: Int) -> Option[Int]               stage 2
pub fn byte_index_of_any(s: Str, set: Str, from: Int, to: Int) -> Option[Int]      stage 2
```

No effect. The forms differ by argument count and by the first argument's type, which SPEC §9 already allows a
standard module.

### 2.1 Meaning

- `byte_index_of(s, part, from, to)` is `Some(at)` for the smallest byte offset `at` with `from <= at`,
  `at + byte_len(part) <= to` and the bytes of `part` at `at`; `None` when there is none. The three-argument form
  has `to = byte_len(s)`.
- It aborts unless `0 <= from <= to <= byte_len(s)`, the rule and the wording of `byte_slice`. A search does not
  clamp: an offset outside the text is a bug in the caller, and `get`-style leniency would hide it behind `None`.
- An empty `part` gives `Some(from)`, as `index_of` gives `Some(0)`.
- A match of a non-empty `Str` part is a character boundary, because UTF-8 is self-synchronizing. So
  `byte_slice(s, start, at)` is safe whenever `start` is a boundary, with no check by the caller.
- `byte_index_of_any(s, set, from, to)` is the offset of the first byte in `from..to` that is one of the characters
  of `set`. `set` holds ASCII characters only and is not empty, else the call aborts; so here too a match is a
  boundary. Sets of any size work; the speed stated in §8 is for 1 to 4 characters.

### 2.2 Decisions

- **The name follows the prelude**: `len` / `byte_len`, `slice` / `byte_slice`, so `index_of` / `byte_index_of`.
  One name covers `Str` and `Bytes`, as `contains` and `split` do. Rejected: `find`, which the prelude has for
  lists with a predicate.
- **The needle is a `Str`.** Rejected: `find_byte(s, byte: Int, from, to) -> Int`. It is the fastest form today, by
  11-20% against the prototype of the proposed form, but a raw byte and an Int sentinel are the convention of no
  prelude function, a byte such as `0x80` matches inside a character (and `byte_slice` then aborts), and the gap
  is compiler work that pays everywhere (§3).
- **`Option[Int]`, not `to` on a miss.** The four hand-written helpers return `to`, which reads well in a scanner
  (`let stop = find_byte(...)`); `byte_index_of(...).unwrap_or(to)` says the same in the caller, costs nothing
  (§1.2) and keeps "not found" impossible to mistake for an offset.
- **`from` is required.** A search without a start is `index_of` or `contains`; every use the repository wrote
  resumes from an offset.
- **`std.text` qualifies as a new module** under the rule of 2026-12-01 (std takes a module only when code
  outside the repository cannot write it): the body is `scan_byte` and `str_word`, kernels user code cannot reach.
  Functions a library can write at full speed do not go into it.

### 2.3 Diagnostics

- `std.text` leaves the wrong-module list of E0204. Importing a Unicode name from it (`to_lower`, `is_letter`,
  `category` and the others E0205 knows for `std.unicode`) keeps the E0205 text that says such tables are not in
  std.
- E0204 for `std.strings` and `std.string` names `std.text` beside `std.unicode`.
- The abort messages are constants: `byte search: range outside the text`, `byte search: empty set`,
  `byte search: the set must be ASCII`.

### 2.4 Documents

One row in the SPEC §9 module table (350 bytes with both functions, about 150 Small tokens by the ratio of the
last measurement, 30.3 KB = 13.0k; the core is already over its 11.5k budget, a row accepted in Missed bars), the
topic `zontan doc std.text`, and one paragraph in `zontan doc libraries` ("scanning text by byte offset").

```text
| `std.text` | `byte_index_of(s, part, from) -> Option[Int]` (byte offset of the first `part` at or after byte `from`; `(s, part, from, to)` ends the search at `to`; a range outside `s` aborts; `s` and `part` are both `Str` or both `Bytes`), `byte_index_of_any(s, set, from, to)` (the first byte that is one of the ASCII characters of `set`) | none |
```

## 3. Compiler items the API rests on

Each is small, general and measured as the cause of a row in §1.2. They land in stage 1 before the std body, each
with its own IR test.

| # | Item | Evidence | Who else gains |
|---|---|---|---|
| C1 | A block that calls `builtin fail` is a dead end for `known_variants.zt`: its edge carries no value into the merge | 24 `make Option` against 0; 1.31x against 1.13x on parse plain | every std body that checks with `return fail(...)` before returning an Option or a Result |
| C2 | The one-byte path of `byte_index_of` reaches the caller through `fast_paths.zt` (limit: 8 plain instructions on the entry chain). First by shaping the std body; the limit changes only if the shape cannot fit | 1.33x against 1.13x: the Str form is two calls deep | nothing, if the body is shaped; every small std wrapper, if the limit moves |
| C3 | `byte_len` and `raw_byte_at` of a literal `Str` fold to constants | after C2 the `m == 1` test and the byte load stay in the caller's loop | any code that measures or indexes a literal |

After C1-C3 the call `byte_index_of(text, ",", at, end)` should be the range check, one `scan_byte` call and a
compare. A separator known only at run time (the csv library's `separator` parameter) keeps the `m == 1` test and
one byte load per call.

Not in this note: recognising the natural loop `while at < to && byte_at(s, at) != b { at += 1 }` and compiling
it to `scan_byte`. It would give the speed with no new name, the reading of direction §6.1, but it catches one
loop shape, does nothing for a longer part or a set, and gives the writer no documented cost. It belongs to the
vectorizer thread (direction §7 item 8) and stays open there; the function is needed either way.

## 4. First of a set of bytes (stage 2)

`needs_quotes` in a csv writer asks one question per field: does it hold the separator, a quote, a line feed or a
carriage return. The natural version is four `contains` calls (5.25x together with the list of pieces).
`byte_index_of_any(field, special, 0, byte_len(field)).is_some()` is the one-call form.

The prototype is 1.40x to 1.53x std on write plain and 1.20x to 1.23x on write quoted, because the four broadcast
words are rebuilt per call.
Stage 2 starts with an experiment, cheapest way first, and stops at the first that meets the write bar of §8:

1. **Split the body**: a small pure `set_words(set)` and a scan that takes the words; the public function is a
   wrapper thin enough for `fast_paths.zt`, so the set-up sits in the caller's loop as a pure call on an argument
   that does not change.
2. **Hoist pure calls on loop-invariant arguments** out of the loop. This is direction L5's "next" (purity is a
   checked fact; only the checker uses it today). General: it pays for every pure helper called in a loop with
   constant arguments.
3. **Neither**: the measured ratio becomes the bar, with the cause recorded as a row in Missed bars.

**Result (2026-12-01): way 3.** Measured with the natural csv library on `+` (stage 2 body of `lib/std/text.zt`),
best of 9 interleaved rounds, macOS / Linux container, write plain and write quoted as ratios to `std.csv`:

| Variant | write plain | write quoted |
|---|---|---|
| the shipped body: set-up on every call, the library's `needs_quotes(field, special)` calls it | 1.59x / 1.53x | 1.37x / 1.30x |
| the same with the `needs_quotes` call written out | 1.52x / 1.49x | 1.34x / 1.30x |
| set-up hoisted by hand (the best way 2 can give), through `needs_quotes` | 1.35x / 1.32x | 1.24x / 1.19x |
| set-up hoisted by hand, call written out | 1.25x / 1.23x | 1.17x / 1.15x |
| set-up hoisted by hand, call written out, no range check (macOS only) | 1.20x | 1.14x |

- **Way 1 does not apply.** The public function with a set of up to four characters is about 100 IR instructions
  before the loop; the wrapper rule of `inline.zt` takes 32. Checked in the IR: a literal set is not folded and the
  call stays. Splitting the body into a set-up function and a scan function costs a second call per field and
  measured 1.82x against 1.59x on write plain (macOS).
- **Way 2 would not meet the bar on its own.** Hoisting the set-up is worth 0.22x to 0.24x on write plain, but what
  is left (1.35x / 1.32x) is still over 1.25x: the library's `needs_quotes` is a wrapper of a wrapper (0.07x to
  0.10x, the stage 1 cause again), the range check costs about 0.07x, and `+` on a field 0.13x (§1.3). A hoisting
  pass is also not cheap: the set-up aborts on a bad set, so it can leave a loop only where the loop is known to
  run.
- So the write rows are recorded at their measured ratios, with these causes, in [Missed bars](../goals.md#missed-bars).
- `std.csv` keeps its own `needs_quotes`: with `byte_index_of_any` (set built once per call to `csv_text`) it is
  1.36x / 1.32x on write plain and 1.23x / 1.17x on write quoted against itself.

Rejected: a prepared set value (`byte_set(",\"\n\r")` returning a type that the search takes). It solves the
set-up by hand, at the price of one more type and one more name that every agent must learn, for one pattern of
one kind of library. It stays additive, so it can come later on evidence.

Rejected: a runtime fast path for `contains` with a one-byte needle (the pilot's other proposal). `contains`
already scans with `scan_byte`; four passes over a 6-byte field cost four calls, not four slow scans.

## 5. Text building (G3): no builder type

### 5.1 The rule to document

`out.text = out.text + piece` on a `Str` that has one owner appends in place, through a struct field and through a
`mut` parameter, as `push` does on a list. The compiler does this on purpose
([optimizations](../optimizations.md), "`push`/`+` update it in place"); SPEC §11 promises it only for `push`,
`insert` and index assignment, so a library author has no reason to prefer `+` over a list of pieces. Measured: std
with its private buffer replaced by `+` on a field is 1.01x to 1.13x and holds the same memory.

- SPEC §11, first sentence: add `` `s = s + t` `` to the list of updates that do not copy (13 bytes, about 6
  tokens). This turns an optimization into a promise: from then on a compiler change that makes `+` on a
  singly-owned `Str` or `Bytes` copy is a regression, as it already is for `push`.
- `zontan doc libraries`: build text across functions on one `Str` (a field or a `mut Str` parameter), not on a
  list of pieces joined at the end.

Rejected: a `Builder` type with `append` and `finish`. It would be a second way to do what `+` does at the same
speed and memory, and the type agents reach for in other languages for a reason that does not hold here.

### 5.2 The list of pieces in a field stays as written

29 of 490 agent programs keep a list of pieces in a struct field and join it later; 7 pass a `mut List[Str]`. The
compiler rewrites the local form only. Extending `build_joined_text` to fields means proving, over the whole
program, that every use of the field is a `push` or the one final `join` with a constant separator, then changing
the field's representation: a new kind of pass (none changes a field's type today). No measured program of the
agents loses time to the shape; the pilot did (1.66-1.80x, +46 MB at 1.6 million fields) and the documents of §5.1
close it there. Reopen when a measured row outside std loses more than 1.25x to a field of pieces.

## 6. Kernels and memory safety

No kernel in any stage. The bodies are Zontan over `scan_byte` and `str_word`, which exist on arm64, x86-64 and
wasm, so there is no new `std.native` entry, no row in [native-audit](native-audit.md) and nothing new for
[memory-safety](memory-safety.md): a wrong range aborts in Zontan code before either intrinsic runs.

The `Bytes` forms (stage 3) were the one open point: `scan_byte` took a `Str`. The rename of the prelude's
`contains` and `starts_with` on `Bytes` in `compiler/bytes.zt` does not carry over: those are builtins, while
`byte_index_of` is a function call, and the `Str` form is in the program only when something calls it. Stage 3
declares instead the two intrinsics the body reads, `raw_byte_at` and `scan_byte`, on `Bytes` as well in
lib/native.zt (the prelude's own way for `len`, `contains` and `starts_with`). They are the same code: `erase_bytes`
makes a `Bytes` the same object as a `Str` at pass 3, before any backend, and lower.zt already emitted
`raw_byte_at` on a `Bytes` for `for b in bytes`. So there is no new kernel, no cast in source, and one sentence in
[native-audit](native-audit.md) §2 says the two rows hold for `Bytes`. A cast through `object_at`, as `bytes_view`
in std.net, was not needed.

A NEON scan is proposed only if a bar of §8 is still missed after §3 and §4, under
[sources](../sources.md) §7.3 (profile names the scan, codegen cannot close it).

## 7. The `std.regex` filter prefix row is a `read_lines` miss

Direction §8 says the byte search "also carries the `std.regex` filter prefix row", and Missed bars classifies
that row "kernel: the row costs the prelude's `contains` per line". Measured, that cause is wrong:

| Program (98 MB log, 1 million lines) | macOS Zontan | macOS Go | Linux container Zontan | Go |
|---|---|---|---|---|
| read lines only | 72.9 ms | 40.5 ms | 84.4 ms | 53.6 ms |
| + `contains(": timeout")` | 103.3 | 76.1 | 116.0 | 90.0 |
| + `contains("ERROR ")` | 89.5 | 53.1 | 102.0 | 66.7 |
| the row: `regex("ERROR [a-z]+: timeout")` | 114.1 | 91.9 | not run | not run |

The search adds 30 ms in Zontan against 36 ms in Go (`: timeout`) and 17 against 13 (`ERROR `). The whole gap is
line reading: 1.80x Go on macOS, 1.57x in the container. The profile of the lines-only program (container):
`first_invalid_utf8` 22.8%, `rt.ascii_range` 14.7%, `rt.scan_byte` 10.2%, `utf8_step` 8.1%, `line_known_ascii`
7.2%, `copy_bytes` 4.2%. UTF-8 validation per line is about half of line reading, because the corpus has
non-ASCII lines and the per-buffer ASCII flag is off.

So, on approval of this note:

- `docs/regex.md` §9.4, the row in [Missed bars](../goals.md#missed-bars) and the sentence in direction §8 get
  the measured cause. The row stays accepted until the item below is measured.
- A separate item, not a stage of this note: `read_lines` validates the 64 KiB buffer once instead of every line.
  No API change; every `read_lines` program gains. Bar: lines-only <= 1.0x Go, then the regex row re-measured.
  A wider `scan_byte` would not close the row.

## 8. Bars

The parity check of the pilot: the csv library written the natural way (tag `natural` of
`../zontan-lib-csv`, with `find_byte`, `needs_quotes` and the writer using the functions
and the rule of this note) against `std.csv` on `bench/perf/csv`, `ZONTAN_CPUS=1`, macOS arm64 and the Linux
arm64 container.

| Row | Today, natural (macOS / Linux) | Prototype (macOS / Linux) | Bar | Rests on |
|---|---|---|---|---|
| parse plain | 1.98x / 1.80x | 1.30x / 1.27x | <= 1.10x | C1-C3 |
| parse quoted | 1.45x / 1.43x | 1.21x / 1.20x | <= 1.10x | C1-C3 |
| write plain | 5.25x / 4.36x | 1.64x / 1.50x | <= 1.25x | §4 way 1 or 2, C1-C3 |
| write quoted | 3.38x / 2.94x | 1.35x / 1.30x | <= 1.25x | §4 way 1 or 2, C1-C3 |
| peak memory | 109 / 88 MB | 63 / 61 MB | = std's | §5.1 |
| binary size of a program that does not import `std.text` | | | unchanged, byte for byte | |
| self-build time and `bench/perf` geomean | | | no row worse than 1.02x from C1-C3 | A/B with `zt-ab-batch` |

Stage 1 result (9b423db, 2026-12-01, quiet machine, best of 9 interleaved rounds, `v1` = the natural library with
`find_byte(text, wanted, from, to) = byte_index_of(text, wanted, from, to).unwrap_or(to)` on the embedded
`std.text`; `v1 direct` = the same with each `find_byte` call written as `byte_index_of(...).unwrap_or(to)`):

| Row | `v1` (macOS / Linux) | `v1 direct` (macOS / Linux) | Bar | Verdict |
|---|---|---|---|---|
| parse plain | 1.19x / 1.21x | 1.13x / 1.14x | <= 1.10x | missed |
| parse quoted | 1.16x / 1.15x | 1.17x / 1.16x | <= 1.10x | missed |
| write plain, write quoted, peak memory | unchanged (5.2x / 4.5x, 3.5x / 3.1x, 109 / 88 MB) | same | stage 2 | the library's writer still joins a list of pieces |
| binary size of a program that does not import `std.text` | csv, json_std, regex, word_freq byte-identical to d6816c3 | | unchanged | met |

Causes of the parse miss, from the IR of `v1` and the rows of §1.2:

- The library's `find_byte` is a wrapper of a wrapper. C2 inlines `byte_index_of` into it, and then `find_byte` is
  too large to be inlined at its 10 call sites: every search pays a call. Writing the call out (`v1 direct`) removes
  every call to `byte_index_of` and gains 5-6% on parse plain. Parse quoted does not gain: its hot searches look
  for one quote over a long range, where the call is a small share.
- The range check is the floor measured in §1.2 (third row, 7-9% over the unchecked wrapper), and it stays: the compiler does not drop it
  from what it knows of `from` and `to` in the callers.

The excess of `v1 direct` over the bar (3-7%) is smaller than the range check alone. The bar is recorded as missed with these
two causes; the parse rows are 1.19x-1.21x against 1.98x / 1.80x before stage 1.

Stage 2 result (2026-12-01, quiet machine, best of 9 interleaved rounds, `v2` = the natural library with
`byte_index_of` for the reader, `byte_index_of_any(field, special, 0, byte_len(field)).is_some()` in `needs_quotes`
and the writer on `out.text = out.text + piece`):

| Row | `v1` (stage 1) | `v2` (macOS / Linux) | Bar | Verdict |
|---|---|---|---|---|
| write plain | 5.16x / 4.54x | 1.59x / 1.53x | <= 1.25x | missed, way 3 of §4: the measured ratio with its causes |
| write quoted | 3.48x / 3.04x | 1.37x / 1.30x | <= 1.25x | missed, the same |
| peak memory | 109 / 88 MB | 63 / 61 MB | = std's (63 / 61 MB) | met |
| parse plain, parse quoted | 1.22x / 1.20x, 1.15x / 1.16x | 1.21x / 1.17x, 1.17x / 1.15x | <= 1.10x | unchanged from stage 1 |
| binary size | | `byte_index_of_any` adds 64 bytes to a program that calls it | | |

Causes of the write miss, in the order of their size (§4 table): the set-up of the four words on every call
(0.22x to 0.24x on write plain), `+` on a field against std's private buffer (0.13x), the library's own wrapper
`needs_quotes` (0.07x to 0.10x), the range check (about 0.07x). The `v2` binary is 17 KB larger than `std_csv`
because of the `+` writer's runtime path, not the search.

Stage 3 result (2026-12-01): the `Bytes` forms of `byte_index_of` (bodies as the `Str` forms, over the `Bytes`
declarations of `raw_byte_at` and `scan_byte`, §6), and C3 extended to `bytes` literals (`b","` folds as `","`
does). After the passes, a loop calling `byte_index_of(b, b",", at, end)` on `Bytes` has the same IR as the same loop
on `Str`, instruction for instruction (probe `bs-work/s3/main.zt`), so the `Bytes` rows are the `Str` rows of stage 1
and are not measured apart. `find_bytes` of lib/std/tls_x509.zt is gone: its four calls are
`byte_index_of(...).unwrap_or(-1)`, each with `0 <= from <= to <= len` from its caller (the PEM decoder bounds
`rest` by `n` before each search), so none can reach the abort.
The `Bytes` tests (fixed cases, any byte value, the property test against a loop over the bytes) live in
tests/test/bytes_byte_index_of.zt, not in lib/std/text.zt: the wasm backend has no `Bytes` yet, and the std.text
suite still runs on wasm for the `Str` forms. The abort golden is tests/native/bytes_abort_byte_index_of_from_past_end.zt.

Stage 4 result (2026-12-01, tree 546db7e, stage 3 included; best of 9 interleaved rounds, `ZONTAN_CPUS=1`, 200000 records,
macOS arm64 and the Linux arm64 container; `v3` = the library of stage 2: `byte_index_of`, `byte_index_of_any` in
`needs_quotes`, writer on `out.text = out.text + piece`; the Ubuntu x86-64 host did not answer all day, so its run is owed):

| Row | `natural` tag (macOS / Linux) | `v3` (macOS / Linux) | Bar | Verdict |
|---|---|---|---|---|
| parse plain | 1.95x / 1.80x | 1.19x / 1.20x | <= 1.10x | missed, causes of stage 1 |
| parse quoted | 1.45x / 1.43x | 1.16x / 1.15x | <= 1.10x | missed, the same |
| write plain | 5.07x / 4.4x | 1.61x / 1.56x | <= 1.25x | missed, way 3 of §4 |
| write quoted | 3.39x / 2.9x | 1.35x / 1.33x | <= 1.25x | missed, the same |
| peak memory | 109 / 88 MB | 63 / 61 MB | = std's | met |

The stage 3 change (`Bytes` forms, C3 on `bytes` literals) moved no row: the numbers equal those of stages 1 and 2 within noise.

The parse bar is tight on purpose and may be missed: the range check alone measures 1.07x to 1.11x (§1.2, third
row), so 1.10x holds only if, once the call is inlined, the compiler drops part of the check from what it knows
of `from` and `to` in the caller. A miss is recorded with that cause, not hidden by a looser bar. If §4 ends at
way 3, the write bars become the measured ratios with the cause, and the rows go to Missed bars.

Correctness: inline tests in `lib/std/text.zt` (ranges, empty part, part longer than the range, a match that
straddles `to`, every offset modulo 8, non-ASCII text, each abort), and a property test against the byte loop
(`byte_index_of` equals the first offset where a loop over `byte_at` matches) on generated texts, run plain,
`--no-opt` and `--guard-heap`; the same on x86-64 and wasm through the golden suites.

The rows missed here were met on 2026-12-05 by compiler work, every one within 1.10x
([outside-speed](outside-speed.md) §6.2).

## 9. Stages

One compiler branch at a time (direction §7 item 5). Each stage: tests first, then `tools/verify.sh` on the Ubuntu
host, Docker for arm64 and `--mac`; x86-64 by golden only.

| Stage | Content | Model, effort |
|---|---|---|
| 0 | The corrections of §7 in `docs/regex.md`, goals.md and direction §8; the handoff for the `read_lines` item | mid, medium |
| 1 | C1, C2, C3 with IR tests; `lib/std/text.zt` with the two `Str` forms of `byte_index_of`; §2.3 diagnostics; SPEC row and §11 clause, `zontan doc std.text`, the `libraries` paragraphs; parse rows measured | large, high |
| 2 | The experiment of §4, then `byte_index_of_any`; write rows measured; std.csv's own `needs_quotes` moves to it only if it loses nothing | large, high |
| 3 | The `Bytes` forms through `compiler/bytes.zt`; `find_bytes` of lib/std/tls_x509.zt replaced | large, high |
| 4 | The bars of §8 on a quiet machine and the Ubuntu host; pilot-library §5 rows G1-G3 and goals.md updated; the csv library's `natural` tag re-measured as written with the new functions | mid, medium |

`compiler/` keeps its own `find_byte` and `find_byte_index`: the seeds do not know `std.text`, and seeds are
refreshed only when they cannot compile the compiler.

## 10. Expensive to reverse: for the user's approval

1. **`std.text` exists and is where text functions go after 0.1.** A module name is forever.
2. **`byte_index_of`: a `Str` or `Bytes` part, `Option[Int]`, a required `from`, an abort on a range outside the
   text.** Rejected `find_byte(s, byte, from, to) -> Int`, the pilot's own proposal.
3. **No builder type; SPEC §11 promises that `s = s + t` appends in place.** The promise binds the compiler.
4. **`byte_index_of_any` takes its set as a `Str` of ASCII characters**; no prepared-set type. Its write bar is
   fixed by the experiment of §4.
5. **The bars of §8**, measured against `std.csv`, not against Go.
6. **The regex filter prefix row is reclassified** from "kernel" to `read_lines`, which makes an accepted row
   fixable and adds an item outside this note.

## 11. Left out

| Item | Why, and what would reopen it |
|---|---|
| A search from the end (`byte_last_index_of`) | No use in the repository or the pilot. Additive |
| A 2-argument `byte_index_of(s, part)` | `index_of` and `contains` cover a search from the start; the offset form exists to resume. Additive |
| A word read for user code (`str_word`) | The pilot's tuned version used `le64(to_bytes(s), at)`; with the set search no library in sight needs raw words. Reopen on a second library that scans by word |
| Recognising the natural byte loop | §3: the vectorizer thread |
| `build_joined_text` over struct fields | §5.2 |
| A NEON scan kernel | §6: only after a missed bar and a profile that names the scan |
| An eval task | Byte offsets are library code (7 of 490 agent programs use `byte_at`). The toml pilot and eval 039/040 are where an outside writer meets the names first |

## 12. Not measured

- §1.1, the IR counts, the local-join probe and §7 come from the first session of 2026-12-01, when another
  session ran a Docker verify on the machine; only the csv tables (§1.2, §1.3, §8) were re-run quiet.
- x86-64 and wasm: no number. Both run the same Zontan bodies over their own `scan_byte`.
- A real Linux host: the Linux column is a container on the M4 Pro.
- `byte_index_of` with a part longer than one byte against `contains`, and the `Bytes` forms: no number.
- Way 2 of §4 was measured by hoisting the set-up by hand, not built.
- The token counts are bytes divided by the ratio of the last tokenizer run (2.33 bytes per token), not a new run.

## 13. Re-running

The scratch of the measurements is `~/.cache/zontan-native/bs-work` (not in git): `text_full.zt` is the prototype
`std.text`; `std_A`..`std_F` and `std_sA/sB/sC` are std variants for `ZONTAN_STD_DIR`; `nat`, `la`, `lc`,
`v1`..`v4` are csv library variants made by `edit.py`; `rebuild.sh <mac|linux-arm64> <dir>` builds the eleven
programs of §1.2 and §1.3; `bin/measure2.py <rounds> <records> <dir> <variant...>` runs them interleaved and
prints best and (median) ratios to the first variant.

## Sources read and not opened

Read: this repository (its code, SPEC, the pilot library, bench results and measurements made here), with these outside
names: Go, as a measured baseline for reading a 98 MB log (§7 table; black box, no record of any source read); UTF-8's
self-synchronizing property (§2.1) and an Arm NEON scan (§6, §11, proposed and not built), named without a document;
"other languages" builder types (§5.1), named without a project. The note names no other source outside this repository.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.

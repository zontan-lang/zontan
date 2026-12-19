# std.unicode

Status: design decided 2026-11-26, data handling redecided twice and closed 2026-11-27: std holds no Unicode data
and fetches none. Implemented on branch `unicode`.

Why: in the commonmark rewrite pilot ([bench/rewrite](../bench/rewrite/commonmark/task.md)) the Go port called
`unicode.IsPunct`, `unicode.IsSymbol`, `unicode.ToLower`, `unicode.ToUpper`, `strings.ToLower`, `strings.ToUpper` and
`utf8.DecodeRuneInString`. The Zontan port had none of them: it carries 28 lines of punctuation ranges, 200 lines of
case-folding pairs, the code that parses both, a UTF-8 decoder and an encoder. std now covers the decoder and the
encoder; the ranges and the folding pairs stay in the program, by decision.

## Decisions at a glance

| Question | Decision |
|---|---|
| Shape | `lib/std/unicode.zt`, a std module with real bodies like std.json: pure, no effect, every target (no `Bytes`) |
| API | `code_point(c)`, `code_point_at(s, byte_index)`, `from_code_point(code) -> Option[Str]`: UTF-8 arithmetic, no data |
| Classes and case | not in std: no `category`, no `is_letter` or other classifier, no `to_lower`, `to_upper`, `casefold`, no `UNICODE_VERSION` |
| Prelude | unchanged: `lower`, `upper`, `is_alpha`, `is_digit`, `is_space` stay ASCII ([direction](direction.md) §6.4); their documentation points here |
| Agents' guesses | `import std.utf8`, `std.unicodedata`, `std.strings`, `std.string`, `std.text`, `std.char`, `std.chars`, `std.rune` get E0204 naming std.unicode and saying what it lacks; importing a removed name (`to_lower`, `is_letter`, `category` and 27 others) from std.unicode gets E0205 saying that classes and case mapping beyond ASCII are not in std and that a program carries its own table |
| Helper for a program's own range table | none: the pilot's port keeps its 20-line binary search; a helper would be the only std function that exists to read Unicode data |

## 1. The data question

Character classes and case mapping need tables derived from the Unicode Character Database. Three ways were put to the
user; each keeps two of three properties:

| Option | std has full Unicode | no licence of another party carried | nothing from outside | Verdict |
|---|---|---|---|---|
| 1. `zontan unicode` downloads five pinned files once and generates the tables into a cache | yes | yes | no | rejected 2026-11-27 |
| 2. generated tables committed, with a data notice (what most languages do) | yes | no | yes | rejected 2026-11-26 |
| 3. no Unicode tables in std | no | yes | yes | chosen 2026-11-27 |

The user's reasons: Zontan carries no licence of any other party (2026-11-26, [sources](sources.md) §8.1); the
original goal is that Zontan does everything itself and depends on nothing outside, and a user having to download
data from the network feels wrong (2026-11-27). Option 3 is additive: tables can enter std later without breaking a
program, so it does not close option 2.

A program that needs classes or case mapping carries its own table and answers for its source and licence, as the
commonmark port does.

## 2. API

```
module unicode

pub fn code_point(c: Str) -> Int
pub fn code_point_at(s: Str, byte_index: Int) -> Int
pub fn from_code_point(code: Int) -> Option[Str]
```

| Function | Meaning |
|---|---|
| `code_point(c)` | the code point of a one-character string |
| `code_point_at(s, byte_index)` | the code point of the character that starts at that byte; its UTF-8 width follows from the value (below 0x80: 1, below 0x800: 2, below 0x10000: 3, else 4) |
| `from_code_point(code)` | the one-character string; `None` for a surrogate (`0xD800..=0xDFFF`) and outside `0..=0x10FFFF` |

Argument rules, the prelude's: a function that returns data aborts on a caller's mistake, as an out-of-range index
does. `code_point` aborts unless `c` is exactly one character; `code_point_at` aborts unless
`0 <= byte_index < byte_len(s)` and the byte there is the first byte of a character, and, for a string cut inside a
character by std's internal slicing, when the character runs past the end. The abort messages name the function and
the index.

No width function: a scanner that holds the code point computes the width in one line, and the pilot's port
computes it from the first byte, before decoding.

## 3. Implementation

`decode` reads the lead byte and the continuation bytes with `byte_at` (each read checked unless the bounds analysis
proves it), masks and shifts;
`encode` is std.json's `utf8_text` with `ascii_char` for ASCII. A Zontan `Str` is valid UTF-8, so the decoder checks
widths, not continuation bytes. `fail` aborts with the message as written; the wasm backend gained `fail` for this
(it shares the abort path of `unreachable` without the `unreachable:` prefix).

## 4. Tests

| Check | Where |
|---|---|
| One character of each width; `code_point_at` at each start of `"aé€😀"`; a byte walk equals `chars()`; first and last scalar value; each width boundary (0x7F, 0x80, 0x7FF, 0x800, 0xFFFF, 0x10000); both surrogate bounds and their neighbours; 0x110000 and -1; `from_code_point(code_point(c)) == Some(c)`; a continuation byte announces no width | inline tests, golden job `std unicode`, every target |
| `code_point_at` inside a character, `code_point` of two characters | `tests/native/abort_code_point_at_inside.zt`, `abort_code_point_two_chars.zt` |
| E0204 for `std.utf8`, E0205 for `to_lower` | `tests/errors/e0204_std_utf8.zt`, `e0205_unicode_case_mapping.zt` |
| The doc example | `lib/doc/std.unicode.md`, golden `doc` job |

Every test states single facts; no table, range list or data line enters the repository.

## 5. Bars and the re-port

| Check | Bar | Result |
|---|---|---|
| Decode 1,000,000 characters with `code_point_at` (ASCII, Latin, mixed scripts) against Go `utf8.DecodeRuneInString` and Rust `chars()` | <= 1.0x the best | §6 |
| A copy of the commonmark port with its decoder and encoder replaced by std calls | 730/730 visible, 347/347 held out, time unchanged | §6 |

## 6. Results

Measured 2026-11-27, macOS arm64, `bench/perf/code_points` (best of 20 passes per run, best of 3 runs, nice 10;
checksums equal in all three languages):

| Text | Zontan `code_point_at` | Go `utf8.DecodeRuneInString` | Rust `chars()` | Zontan / Go | Zontan / best |
|---|---|---|---|---|---|
| ASCII | 0.84 ms | 0.46 ms | 0.47 ms | 1.8x | 1.8x, missed |
| Latin | 1.26 ms | 0.86 ms | 0.42 ms | 1.5x | 3.0x, missed |
| mixed scripts | 3.32 ms | 2.09 ms | 0.54 ms | 1.6x | 6.1x, missed |

First numbers (4f36ebe): 1.75, 2.43 and 4.36 ms. What closed part of the gap:

- `code_point_at` decodes in one compare chain on the lead byte, and its error messages live in small private
  helpers, so the body stays small and each non-ASCII character costs one call.
- The caller takes the ASCII case without a call: fast paths pass through up to four guards and admit `byte_len` and
  `byte_at` (`compiler/fast_paths.zt`).
- A small function that always ends in `fail` is not inlined: it is the cold side and only bloats the hot caller.
- CSE reuses `byte_len` across blocks in a function with no in-place string writes, and folds an Int comparison that
  a dominating branch already decides (`at >= n` inside `while at < n`).

Classified remainder: per byte read the code tests whether the string is stored inline or on the heap, each inlined
call site keeps its call-depth check, `at < 0` stays (no fact says a loop counter never goes negative), and the
non-ASCII case re-runs the bounds checks inside the call. Rust's lead is its decoder inlined whole with bounds checks
removed by LLVM; it is the scalar-codegen gap of direction.md §7, not a std question.

Re-port: a copy of the commonmark port (`ports/zontan-unicode` in the pilot cache) with `decode_at` replaced by
`code_point_at` and `cp_str` by a one-line wrapper over `from_code_point`: 730/730 visible, 347/347 held out plain and
`--smart`, byte-equal to node; 3,918 lines to 3,887 (31 removed). Its punctuation ranges, folding pairs and
`char_width` stay. Time against the original port, both built with this branch, interleaved best of 15: `spec10`
115.2 ms vs 120.5 ms (0.96x), `corpus` 57.1 ms vs 57.6 ms (0.99x), RSS equal (150 MB, 76 MB). Bar "time unchanged"
met.

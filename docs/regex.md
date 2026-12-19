# std.regex: regular expressions in linear time

Status: approved 2026-11-29 (design by the note session, clean room per [sources](sources.md) §4); R1 built on branch
`regex` 2026-11-29 (Pike VM, whole API, §8 diagnostics, docs, goldens); R2 done (oracle d8e6809: 0 mismatches over
1,000,000 generated cases and the GOROOT corpus; baselines on macOS, §9.3); R3 done (forward and reverse DFAs,
prefilters, Pike VM tuning; R4 done: eval 037, S02 std; time <= best std-only on 9 of 10 rows on macOS and 8 of 10 in the Linux container,
the prefix row a `read_lines` miss (reclassified 2026-12-01 from "kernel"), words in the container an engine miss, §9.4).
Gap row 8 of [goals](goals.md#general-purpose-coverage); shape S02 "filter or rewrite lines by a regular expression
given at run time" moves to std when R4 lands ([shapes](shapes.md) §5 "`regex`"). std API is public API
([direction](direction.md) §6.4).

Why: a program that filters or rewrites text by a pattern it is given (grep -E, sed -E, a log query, a form check)
has nothing in std today; an agent carries an engine of its own, which is more than one task writes correctly
(`beyond` in the catalog). A Go agent writes `regexp.MustCompile` and one method call.

## Decisions at a glance

| Question | Decision |
|---|---|
| Shape | `lib/std/regex.zt` (internal `std.regex_*` modules if it splits, as std.tls does), a std body in Zontan; no `Bytes`, no builtin, no runtime change, so it runs on every target, `--target web` included (form checks) |
| Syntax | Go's `regexp/syntax` (RE2 syntax) without Unicode classes (§2). Rule: a pattern std.regex accepts means what it means in Go, with one stated exception (§3) |
| Without Unicode tables | `.` and `[...]` work on code points; `\d \s \w \b` and `[[:alpha:]]` are ASCII, as in Go; `(?i)` folds ASCII letters only, and a non-ASCII character or range written under `(?i)` is a pattern error; `\p{...}` is a pattern error (§3) |
| Semantics | leftmost-first (Perl, Python, JavaScript, Go); captures, `$`, and the empty-match rule of iteration as Go's (§4) |
| API | `regex(p) -> Regex` aborts on a bad pattern (literals in code); `compile_regex(p) -> Result[Regex, Str]` (patterns given at run time); `is_match`, `find_first -> Option[Match]`, `find_all -> List[Match]`, `replace_first`, `replace_all`, `replace_all_with(re, text, fn(Match) -> Str)`, `split_text`, `escape_regex` (§1) |
| Match | `Match { text, byte_start, byte_end, groups, named }`: `groups[0]` is the match, `groups[i]` group i, `""` when a group took no part; `named["year"]` aborts on a name the pattern lacks, like std.flags' maps |
| Positions | bytes, named `byte_start` / `byte_end` so that `byte_slice` is the obvious partner and `slice` (characters) is not; most programs read `m.text` and `m.groups` only |
| Templates | `$1`, `$<name>`, `$$`; any other `$` is literal text, including a group the pattern lacks; a template never aborts (§4.3) |
| Errors | `compile_regex`: `Err("<problem> at byte <n>")`, each unsupported construct with its alternative; `regex` aborts with the same text and the pattern; every other function is total |
| Limits | repetition count <= 1000 and nesting <= 1000 (as Go); compiled program <= 50,000 instructions; no limit on text (§5) |
| Time | linear: one search is O(n) on the DFA, O(n·m) on the NFA; never backtracking; whole-text iteration has Go's, RE2's and Rust's quadratic worst case (§5) |
| Engine | parse; NFA over bytes, code point classes compiled to UTF-8 byte ranges; Pike VM as the reference and for captures; forward and reverse DFA built eagerly by `compile_regex` within a budget; prefilters on a required literal and a literal prefix (§6) |
| Why eager | a `Regex` is an immutable value, so a lazy DFA's cache would not outlive one call, and a line filter calls once per line. Built once, read-only, shared by tasks without a copy or a lock |
| Agents' guesses | E0204 for `std.regexp`, `std.re`, `std.re2`, `std.pcre`, `std.pattern`, `std.patterns`, `std.rx`, `std.regexes`; E0205 for Go, Python, Rust and JavaScript names imported from std.regex; prelude `find`, `replace`, `split`, `contains` used on a `Regex` name the std.regex function; E0003 for `"\d"` says `"\\d"`; E0008 for `"${1}"` (§8) |
| Bars | time and peak memory <= 1.0x Go 1.26.5 `regexp` on ten rows, macOS and the Linux arm64 container; compile time recorded with a budget, not gated against Go (stated exception, §9.1) |
| Oracle | Go's `regexp` as a black box over 1,000,000 generated cases and the patterns and texts of `re2-search.txt` from the local GOROOT (read at test time, never committed); DFA against Pike VM in every verify (§9.2) |
| Capabilities | none: pure, no effect, nothing for the run policy to grant |
| Stages | R1 parser, NFA, Pike VM, API, diagnostics, docs; R2 oracle and baselines, merge; R3 DFA and prefilters to the bars, merge; R4 eval task, S02 probe, meter (§11) |

## 1. API

```
import std.regex (Regex, Match, regex, compile_regex, is_match, find_first, find_all, replace_first, replace_all, replace_all_with, split_text, escape_regex)

pub fn regex(pattern: Str) -> Regex
pub fn compile_regex(pattern: Str) -> Result[Regex, Str]

pub fn is_match(re: Regex, text: Str) -> Bool
pub fn find_first(re: Regex, text: Str) -> Option[Match]
pub fn find_all(re: Regex, text: Str) -> List[Match]
pub fn replace_first(re: Regex, text: Str, template: Str) -> Str
pub fn replace_all(re: Regex, text: Str, template: Str) -> Str
pub fn replace_all_with(re: Regex, text: Str, replacement: fn(Match) -> Str) -> Str
pub fn split_text(re: Regex, text: Str) -> List[Str]
pub fn escape_regex(text: Str) -> Str

pub struct Match {
    text: Str,
    byte_start: Int,
    byte_end: Int,
    groups: List[Str],
    named: Map[Str, Str],
}
```

- Every function takes the `Regex` first, so method syntax reads as in Go and Rust: `re.is_match(line)`,
  `re.replace_all(line, "$2 $1")`. `Regex` is opaque, like std.web's `Html`: no text form and no `==`
  (E0247, like `File`); print or compare the pattern instead.
- `regex` is for a pattern written in the program: a bad one is the program's mistake and aborts at the first run
  that reaches it, as the prelude does for a caller's mistake. `compile_regex` is for a pattern that arrives at run
  time (an argument, a config file) and returns the reason.
- `is_match`: a match anywhere in `text` (anchor with `^` and `$` for the whole text).
- `find_first`: the leftmost-first match. `find_all`: every match of the iteration of §4.2, in order.
- `replace_first` and `replace_all` rewrite the first and every match with a template (§4.3); `replace_all_with`
  calls the function on every match and inserts what it returns, so a replacement can use interpolation and code:
  `re.replace_all_with(text, fn(m) { m.groups[1].upper() })`.
- `split_text`: the pieces between the matches, as Go's `Split(text, -1)`: `regex(",").split_text("a,b,,c")` is
  `["a", "b", "", "c"]`. The empty text splits to `[""]`; an empty match at the end of the text adds no trailing
  piece (`regex("x*").split_text("ab")` is `["a", "b"]`).
- `escape_regex`: the text with a `\` before each of `\ . + * ? ( ) | [ ] { } ^ $`, a pattern that matches the text
  literally (Go's `QuoteMeta`).
- `Match.groups` has one entry per capturing group plus entry 0, numbered by the position of each `(`; `named` has
  one entry per named group. A group that took no part in the match is `""` in both.

Compile once: `compile_regex` builds the automata (§6), so a regex belongs before the loop that uses it, passed to the
functions that need it. `lib/doc/std.regex.md` says so in its first lines, and §6.7 has the later fix.

## 2. Syntax

Go's `regexp/syntax` documentation is the specification; where this table and Go disagree on what Go accepts, the
oracle (§9.2) settles it and this note is corrected.

| Kind | Accepted |
|---|---|
| Characters | literals; `.`; `[xyz]`, `[^xyz]`, ranges `[a-z]`; `\d \D \s \S \w \W`, also inside brackets; ASCII classes `[[:alnum:]]` and the other 13 of Go's list, negated `[[:^alpha:]]` |
| Composites | `xy`, `x\|y` |
| Repetitions | `x*`, `x+`, `x?`, `x{n,m}`, `x{n,}`, `x{n}`; lazy forms `x*?`, `x+?`, `x??`, `x{n,m}?`, `x{n,}?`, `x{n}?`; a `{` that does not start a valid count is a literal, as in Go |
| Groups | `(re)`, `(?P<name>re)`, `(?<name>re)`, `(?:re)`; names of letters, digits and `_`, unique |
| Flags | `(?flags)` for the rest of the group, `(?flags:re)`; `i` case-insensitive (§3), `m` `^`/`$` at line ends, `s` `.` matches `\n`, `U` lazy and greedy swapped; `-` clears (`(?i-s)`) |
| Empty strings | `^`, `$`, `\A`, `\z`, `\b`, `\B` |
| Escapes | `\a \f \t \n \r \v`; octal `\123`; `\x7F`, `\x{10FFFF}`; `\Q...\E` literal text; `\` before any punctuation |

Rejected, each with its reason in the error (`compile_regex`'s `Err`, `regex`'s abort):

| Construct | Go | Reason given |
|---|---|---|
| backreferences `\1`, `\k<name>` | rejects | need backtracking, which std.regex never does (linear time); capture the group and compare in code |
| lookaround `(?=`, `(?!`, `(?<=`, `(?<!` | rejects | not supported (linear time); match more and check the group in code, or use a second regex |
| possessive and atomic `a*+`, `(?>...)` | rejects | not supported; a plain repetition never backtracks here anyway |
| `\Z`, `\G`, `\K`, `\R`, `\h` and other unknown escapes | rejects | unknown escape; for `\Z`: the end of the text is `\z` |
| `\pL`, `\p{Greek}`, `\PL`, `\P{...}` | accepts | Unicode classes need tables std does not carry ([unicode](unicode.md) §1); write code point ranges, `[\x{0400}-\x{04FF}]` |
| a non-ASCII character or range under `(?i)` | accepts | case-insensitive matching covers ASCII letters only; write both cases (`[éÉ]`) or scope the flag: `(?i:error) – é` |
| a group name used twice, `(?P<a>x)(?P<a>y)` | accepts | each group needs a name of its own: `named` and `$<name>` would pick one in silence; name them apart, as `y1` and `y2` |
| `$` followed directly by a literal character other than `\n` | accepts (never matches) | `$` is the end of the text, so this never matches; a literal dollar sign is `\$`, written `"\\$"` in a Zontan string |

The last row exists for Zontan's string escapes: `"\$"` is the string `$`, so `"\$\\d+"` meant as "a dollar and
digits" reaches std.regex as `$\d+`. The four "accepts" rows are the only patterns Go accepts and std.regex rejects;
each is loud where the alternative would match differently in silence, and each can become accepted later without
changing what a program means ([direction](direction.md) §6.4).

## 3. Meaning without Unicode tables

std carries no Unicode data ([sources](sources.md) §8.1). What each construct needs:

| Construct | Meaning | Same as Go |
|---|---|---|
| `.` | any character (code point) but `\n`; under `s`, any character | yes |
| `[à-ÿ]`, `[^é]`, `\x{1F600}` | code points and code point ranges | yes |
| `\d`, `\s`, `\w` | `[0-9]`, `[\t\n\f\r ]`, `[0-9A-Za-z_]` | yes |
| `\b`, `\B` | between a `\w` byte and a non-`\w` byte (or an end) | yes |
| `[[:alpha:]]` and the others | ASCII sets | yes |
| `(?i)` | an ASCII letter matches both its ASCII cases; nothing else folds | no: Go also folds U+212A KELVIN SIGN with `k` and U+017F LATIN SMALL LETTER LONG S with `s`, and folds non-ASCII letters, which std.regex rejects under `(?i)` (§2) |

The `(?i)` rule is permanent, also if std ever gets case tables: an ASCII letter then still folds only with ASCII
letters, so no program's meaning changes, and the rejected non-ASCII patterns may become accepted (they fold among
themselves). This is the one exception to "accepted means what it means in Go"; the oracle prints it (§9.2).

## 4. Matching

### 4.1 One match

- **Leftmost-first.** The match starts at the leftmost position where any match starts; among the matches starting
  there, the pattern's priority picks one: an alternation prefers its left branch, a greedy repetition more
  iterations, a lazy one fewer. This is what Perl, Python, JavaScript and Go do by default, so it is what agents
  expect. POSIX leftmost-longest is out of scope (§12).
- **Captures.** A group holds the text it matched in the chosen match; inside a repetition, its last iteration. The
  oracle compares every group with Go's, including groups in iterations that match the empty string.
- **Anchors.** `^` and `\A` are the start of the text, `$` and `\z` its end (not before a final `\n`, unlike Perl
  and Python); under `m`, `^` is also just after a `\n` and `$` just before one.
- **Characters.** A match starts and ends on character boundaries: the search moves by whole characters and every
  atom matches whole characters.

### 4.2 Iteration

`find_all`, `replace_all`, `replace_all_with` and `split_text` search from byte 0; after a match ending at `e` the
next search starts at `e`, and after an empty match one character later. An empty match that starts where the
previous match ended is skipped (Go's rule: `regex("a*").find_all("baaac")` gives `""`, `"aaa"`, `""` at 0, 1-4 and
5, not at 4). Matches never overlap.

### 4.3 Templates

| In the template | Inserts |
|---|---|
| `$` and digits | the group named by the longest prefix of the digits that is a group of the pattern: `$1`, `$12` (when there are 12 groups), `$0` the whole match |
| `$<name>`, `$<3>` | the named or numbered group |
| `$$` | `$` |
| any other `$` | itself: `$9` when there is no group 9, `$x`, a `$` at the end |

With `(\w+)@(\w+)`: `"$2 at $1"` gives `example at ann`; `"$1_x"` group 1 then `_x`; `"US$$"` gives `US$`. Every
form is safe in a Zontan string literal, where `${` would start interpolation. Differences from Go's `Expand`, which
the oracle maps (§9.2): Go reads `$1_x` as a group named `1_x` and inserts `""`, takes `${1}` braces, and inserts
`""` for a group the pattern lacks. Here a mistake shows in the output instead of vanishing, and no template aborts,
so a template given at run time needs no check of its own.

## 5. Errors, limits and cost

- `compile_regex` returns `Err("<problem> at byte <n>")`, `n` the byte offset in the pattern where the problem is
  seen: `` missing `)` for the `(` at byte 0 ``, ``unknown escape `\Z` at byte 3; the end of the text is `\z` ``.
  `regex` aborts with `` regex `<pattern>`: <problem> at byte <n> ``. The texts are part of the API: R1's tests
  compare them, as std.flags' tests compare its reasons. The oracle compares only accept against reject.
- **Limits**, each an `Err`: a repetition count above 1000, nesting deeper than 1000 (both as Go), a compiled
  program above 50,000 instructions after counted repetitions are expanded (`(a{1000}){100}`: "pattern too large").
  Texts have no limit.
- **Time.** Compiling is linear in the program plus the DFA budget (§6.5), so it is bounded for every pattern. A
  search on the DFA reads each byte once: O(n). On the NFA (captures, or a pattern past the budget) it is O(n·m), m
  the program size. A search may read past the match it returns, to rule out a better one, so the iteration of §4.2
  over a whole text is O(n²·m) at worst (`[a-z]*x|a` over `aaaa...`), as in Go, RE2 and Rust's regex; no pattern
  makes one search super-linear.
- **Memory.** A compiled regex holds its program and tables (§6.8); a search allocates only its result, plus two
  thread lists of m entries when the NFA runs.

## 6. Engine

### 6.1 Survey

From the published descriptions listed in §7 and black-box behaviour; no implementation was read.

| Engine | Algorithm | Linear | Captures | Not picked because |
|---|---|---|---|---|
| Go `regexp` | NFA simulation with captures (Pike VM); special cases for one-pass patterns and small inputs; literal-prefix scan | yes | yes | (the baseline) no DFA, so every non-literal byte pays the VM's per-thread cost |
| RE2 | lazy DFA forward and reverse, one-pass matcher, bounded backtracker, NFA (Cox 2010) | yes | yes | its lazy DFA keeps a cache across calls, which a Zontan value cannot |
| Rust `regex` | lazy DFA ("hybrid"), optional full DFA, Pike VM, bounded backtracker, one-pass; literal prefilters including SIMD | yes | yes | same cache question; its SIMD prefilters need kernels (§9.1) |
| .NET `NonBacktracking` | symbolic derivatives with a lazy DFA (Moseley et al., PLDI 2023) | yes | yes | one deployment; states are regex terms, which needs hash-consing of trees; newer analysis |
| Hyperscan | SIMD automata | yes | no | no captures, no leftmost-first, x86 SIMD |
| PCRE2, Python `re`, Java, JavaScript engines, C++ `std::regex` | backtracking | no | yes | exponential on `(a+)+b`; linear time is the shape's requirement |

### 6.2 Choice

Parse to a syntax tree, compile it to an NFA over bytes, and run three engines on it: a Pike VM, a forward DFA and
a reverse DFA, the two DFAs built eagerly by `compile_regex` within a budget. Thompson's construction and the Pike VM
are published, analysed and deployed for decades (Go, RE2, Rust); subset construction is textbook; the forward and
reverse DFA pair with leftmost-first is RE2's published design (Cox 2010).

What decides between eager and lazy is Zontan's value semantics. A lazy DFA pays off when its cache lives across
calls; a `Regex` is an immutable value, so the cache would live for one call, and S02's line filter makes one call
per line: each call would rebuild the few states it visits (estimated 1-5 us per 100-byte line, against Go's VM at
about 1 us). An eager DFA is built once, holds no mutable part, and a task that captures the regex reads it without
a copy or a lock ([concurrency](concurrency.md): captured values are shared, read-only). The cost moves to compile
time (§9.1), bounded by the budget.

### 6.3 Parse and program

- The parser keeps the byte offset of every node for errors. It expands `(?i)` letters into two-member classes,
  counted repetitions into copies (checking the 50,000 limit as it goes), and `\Q...\E` into literals; flags scope
  by group. A repetition after an empty `\Q\E` or a flag group `(?i)` applies to the item before it.
- `x*` compiles as `(x+)?` when `x` can match the empty string, so an empty iteration never runs and the captures
  of `(a*)*` are Go's; otherwise as the classic loop (split, `x`, jump back).
- Code point classes become byte-range sequences: the UTF-8 encoding of RFC 3629 §3 splits a range of code points at
  the width boundaries (0x7F, 0x7FF, 0xFFFF) and then into ranges of lead and continuation bytes. Since a `Str` is
  valid UTF-8, no instruction checks validity.
- Instructions: byte range, split (two targets, the first preferred), save (a capture slot), assertion (start of
  text, start of line, end of text, end of line, word boundary, not a boundary), match.
- An unanchored search adds a lowest-priority loop over whole characters in front, so matches start at character
  boundaries (§4.1).

### 6.4 Pike VM

Thompson's simulation with Pike's submatch threads (Pike 1987, Cox 2009): a list of threads in priority order, each
with its capture slots, advanced byte by byte; adding a thread follows splits in preference order and skips a state
already in the list, which is what makes leftmost-first priority and linear time hold together. It is the reference
engine: the first stage ships on it alone, the DFAs are tested against it, and it computes captures (§6.6) and runs
every search for a pattern past the DFA budget. Two filters keep its lists short (R3): each instruction carries the
set of bytes it can consume first and whether it reaches the match without consuming (computed once at compile time,
a fixpoint over the program), and adding a thread skips an instruction that cannot take the next byte. The lists of
one call (`find_all`, `replace_all`) are reused across its searches.

### 6.5 The DFAs

- **Forward DFA.** Subset construction over the program. A state is the priority-ordered list of NFA states plus
  what the previous byte was (start of text, `\n`, a `\w` byte, other), which decides `^` under `m`, `\b` and `\B`.
  Bytes the program never tells apart share a class, so a transition table has one column per class. One more column,
  end of text, decides `$`, `\z` and a `\b` at the end. When a state's list reaches the match instruction, the NFA
  states after it in priority are dropped (leftmost-first); the scan remembers the last match position and stops
  when the list is empty.
- **is_match** stops at the first match state: no end or start is needed.
- **Reverse DFA**, over the program reversed and anchored, longest match: run backwards from the end the forward DFA
  found, it stops at the start of the leftmost-first match (the leftmost start that reaches that end). A pattern
  anchored at the start (`^` without `m`, `\A`) skips it: the start is the search position.
- **Budget**: each DFA at most 4,096 states and 2 MiB of tables. A pattern past it keeps the NFA only and every
  search runs the Pike VM, slower and still linear; when only the reverse DFA is past it (`[ab]{12}a[ab]*`),
  `is_match` keeps the forward one. A plain literal pattern builds neither (§6.7); `lib/doc/std.regex.md` says which patterns grow DFAs (a counted
  repetition after an alternation that can match at many places, `(a|b)*a(a|b){20}`). R3 may tune the numbers, not
  the rule.

### 6.6 Captures

When the pattern has groups, the Pike VM runs anchored at the start the DFAs found, over the text from there (the
assertions see the real neighbours) and stops at the end they found, so its cost is the length of the match times m. Knowing the end, it counts the match
instruction only there, so it builds no match thread at an earlier position.
A pattern without groups never runs it: `groups` is `[text]`. A reverse DFA that finds no start for an end the forward
DFA found means the two disagree, an engine bug: the search aborts naming the pattern and the byte instead of looping.

### 6.7 Prefilters and compile cost

- **Required literal.** The longest byte string every match contains, read from the syntax tree (concatenated
  literal pieces outside alternations and optional parts). A text without it has no match, found with the runtime's
  substring search (`contains_text`): a line filter on `ERROR .* timeout` rejects most lines without running the DFA.
- **Literal prefix.** When every match starts with a literal, the forward DFA, each time it falls back to its start
  state, jumps to the next occurrence of the prefix (the byte scan `find_text` uses for its first byte, then the rest
  compared).
- **Literal pattern.** A pattern that is one literal string runs only the substring search.
- **Later, compile cost.** Until goal 4 gap 9 (build-time values) lands, each `regex("...")` call compiles. Gap 9's
  rule (a call that only computes from constants is evaluated at build time) extended to calls whose arguments are
  all constants makes `regex("literal")` read-only data: no compile at run time, and a bad literal pattern fails the
  build. That extension goes to goal 4's gap list with this module as its motivation; R4's eval counts the agent
  programs that compile a regex inside a loop, which is the trigger.

### 6.8 Representation

The program and both DFAs are `List[Int]` tables in one struct with the group names, the prefilter strings and the
flags of the pattern: no `Bytes`, so the module builds for `--target web` as std.unicode and std.json do. Text is
read with `byte_at`, checked unless the bounds analysis proves the read, as std.unicode does; the DFA loops are
proven, the one entry read of `reverse_start` stays checked.

## 7. Sources and the clean room

The implementation sessions read these, and Zontan's own code ([sources](sources.md) §2-§4):

- K. Thompson, "Regular expression search algorithm", CACM 11(6), 1968.
- R. Pike, "The text editor sam", Software: Practice and Experience 17(11), 1987 (submatch threads).
- R. Cox, "Regular Expression Matching Can Be Simple And Fast" (2007), "Regular Expression Matching: the Virtual
  Machine Approach" (2009), "Regular Expression Matching in the Wild" (2010): the prose and the algorithms; the
  articles' example code is not copied.
- Aho, Lam, Sethi and Ullman, *Compilers: Principles, Techniques, and Tools*, 2nd ed., §3.6-§3.7 (subset
  construction, simulation of an NFA).
- RFC 3629 (UTF-8).
- Go's package documentation for `regexp` and `regexp/syntax` (pkg.go.dev): the syntax, the class definitions, the
  method semantics and the empty-match rule.
- For the survey only: the documentation of Rust's `regex` and `regex-automata` crates (docs.rs prose), and
  Moseley et al., "Derivative Based Nonbacktracking Real-World Regex Matching with Backtracking Semantics", PLDI 2023.

Not opened, by this session or the implementation sessions: the source code of Go's `regexp` and `regexp/syntax`,
Go's regexp test files, RE2, Rust's regex crates, PCRE2, Hyperscan and .NET's regex. The test data of §9.2 is read as
input at test time from the local Go installation and never committed ([sources](sources.md) §8). This note was
written from the publications above as the author knows them; it quotes none of them. Each implementation commit says
"clean-room from docs/regex.md" and lists what it read.

## 8. Agents' guesses

- **Module.** E0204 for `std.regexp`, `std.re`, `std.re2`, `std.pcre`, `std.pattern`, `std.patterns`, `std.rx` and
  `std.regexes`, with a hint naming std.regex and its functions; `common_std_module` already turns
  `import std.regexp (is_match)` into a fix.
- **Names imported from std.regex** (E0205, with the fix where one name maps to one): `compile`, `new` ->
  `compile_regex`; `must_compile` -> `regex`; `match_string`, `test` -> `is_match`; `find`, `search`, `find_string`,
  `captures`, `exec` -> `find_first`; `findall`, `find_iter`, `captures_iter`, `find_all_string` -> `find_all`; `sub`,
  `gsub`, `replace_all_string` -> `replace_all`; `replace` -> `replace_first`; `split` -> `split_text`; `escape`,
  `quote_meta` -> `escape_regex`; `fullmatch` -> `is_match` with `^(?:...)$`.
- **Prelude names on a Regex.** `find`, `replace`, `split` and `contains` are prelude names, so std.regex cannot
  declare them (E0203). A call that puts a `Regex` where those functions take a `List` or a `Str`
  (`re.find(line)`, `line.split(re)`, `line.contains(re)`) gets its type error with the std.regex function named.
- **Escapes in string literals.** Zontan has no raw strings, so a pattern doubles its backslashes: `"\\d+"`. E0003
  (unknown escape) for `\d \D \w \W \s \S \b \B \A \z \p \Q \E \.` and the other regex escapes adds "in a regular
  expression write `\\d`" with that fix.
- **Go-style templates.** `"${1}"` interpolates the number 1, so a Go or Rust template `"${1}-${2}"` silently becomes
  `"1-2"`. E0008, which already rejects an empty `${}`, rejects an interpolation of an integer literal: "`${1}`
  interpolates the number 1; write `1` for the text, or `$1` for group 1 in a std.regex template", with the fix `$1`.
  This is a language change that breaks loudly ([direction](direction.md) §6.4); SPEC §2's string line says it.

## 9. Bars and oracle

### 9.1 Bars

`bench/perf/regex/`: a corpus generator in Zontan (fixed seed): `log`, 1,000,000 lines of about 100 bytes
(timestamps, levels, request lines, `key=value` pairs, e-mail addresses, some é, € and CJK text in messages), `prose`,
32 MB of words in lines, and `emails`, 1,000,000 short strings, half valid. Each row is the same program in each
language: read the file line by line, make the calls, print a count or a checksum, compared across languages.

| Row | Pattern | Calls |
|---|---|---|
| filter prefix | `ERROR [a-z]+: timeout` | `is_match` per `log` line |
| filter inner | `[a-z0-9.]+@[a-z]+\.com` | `is_match` per `log` line |
| filter classes | `\b[A-Z][a-z]+ [A-Z][a-z]+\b` | `is_match` per `log` line |
| filter alternation | `(GET\|POST\|PUT\|DELETE) /api/v[0-9]+/` | `is_match` per `log` line |
| filter case | `(?i)fatal\|panic` | `is_match` per `log` line |
| words | `\w+` | `find_all` per `prose` line, matches and total length |
| captures | `(\w+)=("[^"]*"\|\S+)` | `find_all` per `log` line, total length of groups 1 and 2 |
| replace | `(\w+)@(\w+)\.com` to `$2 at $1` | `replace_all` per `log` line, checksum of the output |
| split | `\s*[,;]\s*` | `split_text` per `log` line, piece count |
| validate | `^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$` | `is_match` per `emails` string |

- **Gate**: time and peak RSS <= 1.0x the best std-only implementation per row: Go 1.26.5 `regexp` and C++
  `std::regex` (clang -O2, libc++ on macOS, libstdc++ in the container; expected slower than Go everywhere, measured
  so the rule of [sources](sources.md) §7.1 is checked, not assumed). Both hosts: macOS and the Linux arm64 container
  (`bench/perf/inside.py`); x86-64 makes no claim.
- **Linear check** (gated): `(x+x+)+y` on 10, 20 and 40 KB of `x`; each doubling at most 2.2x the time.
- **Ceilings**, recorded: Rust's `regex` crate (release build), ripgrep and GNU grep on the filter rows.
- **Compile** (recorded, not gated; a stated exception): `compile_regex` of each corpus pattern against Go's
  `regexp.Compile`. The eager DFAs (§6.2) trade compile time for search time, so compile is expected above Go's;
  budget 0.2 ms per corpus pattern on macOS. The fix for compiling in a loop is §6.7's build-time evaluation, not a
  slower search.
- **Size and build**: a program using every function is at most 200 KB larger stripped than without std.regex, and
  builds at most 0.1 s slower (macOS).
- **Assembly on the other side.** Go's literal-prefix scan and required-literal checks run on its arm64 assembly
  (`strings.Index`, `IndexByte`); Zontan's byte scan is a scalar loop. If a filter row misses for that reason only,
  the miss is classified as a kernel ([sources](sources.md) §7.3: an arm64 byte-search kernel would also speed the
  prelude's `contains`, `index_of` and `split`) and recorded; the speed threads stay frozen by the focus order, so
  that kernel is a gap-list item, not part of this one.

### 9.2 Oracle

`tests/regex_oracle/`, development only (Go is a dev-only dependency, as in `tests/time_oracle`); Go only, so it runs
on macOS and in the container:

- `gen.zt` writes cases from a grammar: patterns of depth <= 4 and <= 30 characters over every accepted construct of
  §2 (rejected ones at a low rate), texts of 0-40 characters over `a b c x 0 1 _ -`, space, `\n`, `é`, `€`, `😀` (one to
  four bytes), U+212A and U+017F in 1% of texts, and a template per case built from `$N`, `$<name>`, `$$` and text.
- `oracle.go` prints one canonical line per case from Go's `regexp`: `reject`, or `is_match`, `find_first`'s span and
  group spans, `find_all`'s spans, `replace_all`'s output and `split_text`'s pieces. The template reaches Go
  translated from the generated form (`$1` as `${1}`, `$<name>` as `${name}`, a literal `$` as `$$`).
- `check.zt` prints the same line from std.regex; `run.sh` compares.
- **Not counted, printed**: `(?i)` cases whose result differs only through Go's folding of U+212A or U+017F (a text
  that contains one, or a negated class such as `\W` or `[^a-z]`, whose folded form in Go can take in `k` or `s`),
  each printed with that reason; patterns of the four "accepts" rows of §2, which must be rejected here and are
  counted on their own (any other reject Go accepts is a mismatch).
- **Corpus**: also every pattern and text of `re2-search.txt` from `$(go env GOROOT)/src/regexp/testdata/`, as inputs
  to the same comparison (its expected results are not read).
- **Target**: 0 mismatches over 1,000,000 generated cases and the GOROOT corpus. Mutants that must be caught: lazy
  read as greedy; leftmost-longest instead of leftmost-first; the empty-match rule of §4.2 dropped; `$` under `m`
  before `\n` lost; `\b` at the end of the text; a UTF-8 range split off by one at 0x7FF/0x800.
- **Every verify, no Go**: std.regex's inline tests run their cases through the DFA path and through the Pike VM alone
  (an internal switch) and compare: two algorithms over the same program.

### 9.3 R2 results

Oracle (d8e6809, `tests/regex_oracle/run.sh`, about 31 s on macOS): GOROOT corpus 7,552 cases and 1,000,000
generated cases (seeds 1 and 1001), 0 mismatches; mutants caught 6 of 6. Classes it found and fixed: `x*` over an
`x` that can match empty (§6.3), a repetition after an empty `\Q\E` or flag group, `split_text`'s Go rules (§1),
`text_between` cutting a character; duplicate group names stay rejected (the fourth "accepts" row of §2). Open
points it settled, all as Go: `split_text` around empty matches; the captures of empty iterations (`(a*)*`); `\_`
and `\ ` are literals; `[\d-z]` is digits, `-` and `z`; `[a-\d]` is rejected. The required literal stays the longest
exact run (R3 may extend it). `Regex` has no text form and no `==` (E0247, bbafba7).

Baselines before any DFA (§11 R2, [sources](sources.md) §7.1): `bench/perf/regex/run.sh` (`gen.zt`, `rows.zt`,
`rows.go`, `rows.cpp`, `rust/`), whole-process wall time and peak RSS, best of 3, `ZONTAN_CPUS=1`; macOS, Apple M4
Pro, Go 1.26.5, Apple clang 21 `-O2` libc++, Rust `regex` 1 with `(?-u)` (ASCII classes as Go's). All four print the
same result on every row. Linear rows repeat the match 200 times on 10, 20, 40 KiB.

| Row | Zontan s / MB | Go | C++ | Rust (ceiling) | Zontan / Go |
|---|---|---|---|---|---|
| filter prefix | 0.48 / 2 | 0.08 / 10 | 5.18 / 2 | 0.04 / 2 | 6.0x |
| filter inner | 0.50 / 2 | 1.24 / 11 | 16.88 / 2 | 0.05 / 3 | 0.40x |
| filter classes | 2.21 / 2 | 1.18 / 11 | 5.88 / 2 | 0.11 / 2 | 1.87x |
| filter alternation | 0.41 / 2 | 1.71 / 10 | 23.86 / 2 | 0.05 / 3 | 0.24x |
| filter case | 2.51 / 2 | 1.51 / 10 | 5.34 / 1 | 0.04 / 3 | 1.66x |
| words | 2.23 / 2 | 0.70 / 11 | 2.46 / 2 | 0.27 / 2 | 3.2x |
| captures | 8.96 / 2 | 2.22 / 11 | 19.73 / 2 | 0.51 / 3 | 4.0x |
| replace | 1.44 / 2 | 2.50 / 11 | 24.71 / 2 | 0.12 / 3 | 0.58x |
| split | 3.07 / 2 | 1.71 / 11 | 11.40 / 2 | 0.22 / 3 | 1.80x |
| validate | 0.43 / 2 | 0.18 / 10 | 1.28 / 2 | 0.03 / 2 | 2.4x |
| linear 10 / 20 / 40 KiB | 0.10 / 0.20 / 0.40 | 0.06 / 0.12 / 0.23 | not run | 0.00 | 1.7x |

- Peak RSS is met on every row (2 MB against Go's 10-11 MB). C++ `std::regex` is slower than Go on every row, so
  Go is the best std-only implementation (§9.1 gate); C++ is not run on the linear rows (backtracking).
- Linear check met: each doubling 2.0x (bar 2.2x).
- Time met on three rows (inner, alternation, replace), where the required-literal prefilter rejects most lines
  before the Pike VM runs. Missed on seven, where lines reach the Pike VM: classes, case, words, captures, split
  and validate have no required literal; prefix has one, but Go also jumps to the literal prefix (§6.7, R3).
  Classified as engine (§6.2), not profiled: the DFAs and the prefix prefilter of R3 are the planned fix.
- Linux arm64 container numbers: not measured in R2 (Docker was in use by another session); R3 measures both hosts.

### 9.4 R3 results

Engine as built (§6.4-§6.7): forward and reverse DFA under the budget, the Pike VM's first-byte filter, the captures
pass that knows its end, the prefix and literal-pattern prefilters. Correctness: `tests/regex_oracle/run.sh` with
`ZONTAN_STD_DIR` set to the branch's std, GOROOT corpus 7,552 cases and 1,000,000 generated cases, 0 mismatches;
mutants caught 6 of 6 (the "`$` under `m`" and "`\b` at the end" mutants, which also edit the DFAs, by the
reverse-start abort of §6.6: before that guard a forward and reverse DFA that disagree made `find_all` loop and grow
its list without end); wall 37.7 s (31 s in R2), peak RSS 35 MB. The inline test "the DFAs agree with the Pike VM"
runs 3,000 generated patterns over 4 texts each through both paths on every verify.

Same harness and machine as §9.3, best of 3, `ZONTAN_CPUS=1`; all four languages print the same result on every
row. Another session's suites were running on the host (load about 8 of 12 cores); each binary runs on one core.

| Row | Zontan s / MB | Go | C++ | Rust (ceiling) | Zontan / Go | R2 |
|---|---|---|---|---|---|---|
| filter prefix | 0.11 / 2 | 0.08 / 10 | 5.47 / 2 | 0.04 / 2 | 1.38x | 6.0x |
| filter inner | 0.11 / 2 | 1.31 / 10 | 17.17 / 2 | 0.05 / 3 | 0.08x | 0.40x |
| filter classes | 0.23 / 2 | 1.16 / 11 | 5.86 / 2 | 0.12 / 2 | 0.20x | 1.87x |
| filter alternation | 0.13 / 2 | 1.72 / 11 | 23.84 / 2 | 0.05 / 3 | 0.08x | 0.24x |
| filter case | 0.23 / 2 | 1.55 / 11 | 5.36 / 1 | 0.04 / 3 | 0.15x | 1.66x |
| words | 0.63 / 2 | 0.70 / 11 | 2.49 / 2 | 0.27 / 2 | 0.90x | 3.2x |
| captures | 1.83 / 2 | 2.20 / 11 | 20.00 / 2 | 0.51 / 3 | 0.83x | 4.0x |
| replace | 0.35 / 2 | 2.46 / 11 | 24.05 / 2 | 0.12 / 3 | 0.14x | 0.58x |
| split | 0.32 / 2 | 1.69 / 11 | 11.16 / 1 | 0.22 / 3 | 0.19x | 1.80x |
| validate | 0.05 / 2 | 0.18 / 10 | 1.29 / 2 | 0.03 / 2 | 0.28x | 2.4x |
| linear 10 / 20 / 40 KiB | 0.00 / 0.00 / 0.01 | 0.06 / 0.12 / 0.23 | not run | 0.00 | | 1.7x |

Linux arm64 container (`zontan-resources` image, Debian 13, Go 1.26.11, clang++ with libstdc++, same Apple M4 Pro,
the Zontan binaries cross-built with `--target linux-arm64`), same rows and harness:

| Row | Zontan s / MB | Go | C++ | Rust (ceiling) | Zontan / best std-only |
|---|---|---|---|---|---|
| filter prefix | 0.14 / 1 | 0.11 / 8 | 0.82 / 3 | 0.07 / 3 | 1.27x (Go) |
| filter inner | 0.14 / 1 | 1.30 / 8 | 2.74 / 3 | 0.08 / 3 | 0.11x |
| filter classes | 0.26 / 1 | 1.34 / 8 | 3.28 / 3 | 0.17 / 3 | 0.19x |
| filter alternation | 0.16 / 1 | 2.01 / 8 | 1.97 / 3 | 0.07 / 3 | 0.08x |
| filter case | 0.24 / 1 | 1.58 / 8 | 1.32 / 3 | 0.06 / 3 | 0.18x |
| words | 0.66 / 1 | 0.74 / 8 | 0.59 / 3 | 0.34 / 3 | 1.12x (C++) |
| captures | 1.97 / 1 | 2.33 / 8 | 2.73 / 3 | 0.51 / 3 | 0.85x |
| replace | 0.40 / 1 | 2.69 / 8 | 3.80 / 3 | 0.12 / 3 | 0.15x |
| split | 0.38 / 1 | 1.73 / 8 | 1.33 / 3 | 0.25 / 3 | 0.29x |
| validate | 0.05 / 1 | 0.19 / 8 | 0.22 / 3 | 0.04 / 3 | 0.26x |
| linear 10 / 20 / 40 KiB | 0.00 / 0.00 / 0.01 | 0.06 / 0.12 / 0.24 | not run | 0.00 | |

libstdc++'s `std::regex` is 2-15x faster than libc++'s and beats Go on words, filter case and split, so in the
container C++ is the best std-only implementation on those rows (the §9.1 rule, checked, not assumed).

- **Gate**: time met on 9 of 10 rows on macOS and 8 of 10 in the container; peak RSS met on every row of both
  (1-2 MB against 3-11 MB).
- **words in the container, missed 1.12x libstdc++, classified engine** (Go met on both hosts, 0.90x and 0.89x):
  the row is 7.8 million short matches, so per-match cost decides it. Split on macOS: reading the lines 0.04 s,
  `split_text` with the same pattern (the same search loop, no `Match` values) 0.45 s, `find_all` 0.64 s; about
  50 ns per match go to the search itself: the forward DFA to the end, the reverse DFA back over the word, and the
  span list. Candidates, not tried: a forward DFA that also reports where the match started for patterns whose
  start state is left once (`\w+`), skipping the reverse pass, and a span pair without a list per match.
- **filter prefix, missed 1.38x (1.27x in the container), classified `read_lines`** (reclassified 2026-12-01 from
  "kernel", [byte-search](notes/byte-search.md) §7): the search is not the gap. On the 98 MB log, reading the lines
  alone is 72.9 ms against Go's 40.5 ms on macOS (1.80x) and 84.4 against 53.6 in the container (1.57x);
  `contains(": timeout")` then adds 30 ms in Zontan against 36 ms in Go, `contains("ERROR ")` 17 against 13. The
  profile of the lines-only program (container) is UTF-8 validation per line for about half: `first_invalid_utf8`
  22.8%, `rt.ascii_range` 14.7%, `utf8_step` 8.1%, `line_known_ascii` 7.2%, beside `rt.scan_byte` 10.2%; the corpus
  has non-ASCII lines, so the per-buffer ASCII flag is off. The fix is its own item: `read_lines` validates the
  64 KiB buffer once instead of every line; a wider `scan_byte` would not close the row. Skipping the required-literal check when a prefix exists saved 0.01 s and was dropped: it would
  slow a pattern whose prefix is common and whose required literal is rare.
- **Linear check**: the rows fall below the timer's resolution, because `(x+x+)+y` requires `y` and the
  required-literal check rejects the text with one scan; the Pike VM's linear time stays checked by the inline test
  "search time stays linear" (a 20,000-byte text that does reach it).
- **captures**: met by tuning the Pike VM, not by §12's one-pass engine. Probe `find_all` of the captures pattern over
  the 98 MB log: 4.60 s with the DFAs alone, 1.91 s after VM reuse, the next-byte filter, lazily grown thread lists,
  first-byte sets and the exact end (§6.4, §6.6); a profile named `add_thread`, `new_vm` and `pike` throughout.
- **Compile** (recorded, budget 0.2 ms): the ten row patterns compile in 6-123 µs (Go 0.3-2.0 µs, about 30x), the
  slowest `(\w+)=("[^"]*"|\S+)`; a plain literal 0.7 µs (`abc`) to 2.4 µs (21 bytes), after the review dropped its
  unused DFAs (10-61 µs before); the 468 GOROOT corpus patterns std.regex accepts, median 4 µs, p99 37 µs, max 70 µs
  (`^.........$`), Go about 10x faster. Budget met on every pattern; measured with a 200-iteration loop per pattern
  over `compile_regex` and `regexp.MustCompile` (probe not kept in the repo).

## 10. Build

- `lib/std/regex.zt` with `test` blocks; imports from `std.native` only `scan_byte` and `fail`.
- `compiler/check.zt`: `std.regex` in `STD_MODULE_LIST`, `regex_guesses()` and `REGEX_HINT`;
  `tests/modules/expected/unknown_std_module.stdout` follows the list.
- `compiler/declare.zt`: the std.regex names of §8 in `missing_export`.
- The type checker: the prelude-name hint for a `Regex` argument (§8).
- `compiler/lexer.zt`: E0003's regex hint, E0008 for an interpolated integer literal; `tests/errors/` cases
  `e0204_std_regexp.zt`, `e0205_regex_findall.zt`, `e0003_regex_escape.zt`, `e0008_interpolated_integer.zt` and the
  `Regex`-argument hint.
- `tools/embed.zt` and `compiler/stdlib.zt` as for std.flags; `tests/native/regex_*.zt` goldens, abort goldens for
  `regex("(")`, and a `--target web` golden.
- Docs: `lib/doc/std.regex.md` (compile once, the syntax and meaning tables, templates, `"\\d"`, the escape traps
  `"\\$"` and `"\\{"`) and `topics`; SPEC §9 row (effect none) and §2's string sentence; this note's status.
- No prelude name is added: the test "the prelude is closed" does not change.

## 11. Stages

Clean room: each stage is a fresh session that reads this note and §7's sources, never another engine's code.

| Stage | Scope | Routing |
|---|---|---|
| R1 | parser and its errors and limits, program, Pike VM, the whole API on the Pike VM, templates, `escape_regex`, the required-literal prefilter, §8's diagnostics, docs and SPEC, goldens; `zt-x64-golden`, `tools/verify.sh` in Docker and `--mac`; not merged | large high |
| R2 | the oracle with its mutants and the GOROOT corpus, every mismatch fixed; `bench/perf/regex` with Go, C++ and Rust baselines measured before any DFA is written ([sources](sources.md) §7.1) and R1's numbers; merge (correct and linear, speed recorded) | large high |
| R3 | forward and reverse DFA, budget, prefix and literal-pattern prefilters, the DFA-against-Pike test; tuned to §9.1, every miss classified ([sources](sources.md) §7.2); merge | large high |
| R4 | eval task (the next free number; 034 is csv's): `rgrep PATTERN [files]` with `-i`, `-v`, `-c`, `-o`, `-n` and `--replace TEMPLATE`, a bad pattern on stderr with exit 2; references in Zontan, Go and Python; bar: output tokens per pass <= Go's on Large and Mid effort low, pass and first-attempt rates no lower (goal 1 rule); count of programs that compile inside a loop (§6.7); probe `bench/shapes/s02-regex-grep`; S02 to `std` with proofs `eval NNN, bench/shapes/s02-regex-grep`; goals row 8 and the meter; merge | mid medium |

Expected size: parser and program about 900 lines, Pike VM 250, DFAs 600, API and prefilters 400, tests 800.

## 12. Out of scope

Each can come later without changing what a program written today means: `Bytes` input (`is_match_bytes` and the
rest, for binary files and invalid UTF-8), matching over `Chunks` or `Lines` streams, POSIX leftmost-longest, a match
count limit (Go's `n`), `replace_first_with`, regex sets (many patterns in one pass), Unicode classes and folding
beyond §3 (they need tables, [sources](sources.md) §8.1), a lazy DFA for patterns past the budget, and one-pass or
bounded-backtracking engines (R3 adds one only if a captures row misses with a profile that names the Pike VM).
Backreferences and lookaround are not in std.regex at all: linear time is its contract.

## 13. Example

```
module main

import std.io (print, read_lines)
import std.flags (Flag, arg, str_flag, parse_flags, usage_error)
import std.regex (regex, compile_regex, is_match, find_first, replace_all, split_text)

fn spec() -> List[Flag] {
    [
        arg("pattern", "regular expression, RE2 syntax"),
        str_flag("replace", "", "rewrite each match: $1, $<name>, $$"),
    ]
}

fn main() -> Result[Unit, Str] uses io, env {
    let f = parse_flags("rgrep", spec())
    let re = match compile_regex(f.strs["pattern"]) {
        Ok(re) => re,
        Err(reason) => usage_error(f, "bad pattern: ${reason}"),
    }
    let template = f.strs["replace"]
    for line in read_lines() {
        if re.is_match(line) {
            print(if template == "" { line } else { re.replace_all(line, template) })
        }
    }
    Ok(())
}

test "dates, templates and pieces" {
    let date = regex("(\\d{4})-(\\d{2})-(\\d{2})")
    match date.find_first("due 2026-11-29, paid") {
        Some(m) => assert m.text == "2026-11-29" && m.groups[1] == "2026" && m.byte_start == 4,
        None => unreachable("no date found"),
    }
    assert date.replace_all("2026-11-29", "$3/$2/$1") == "29/11/2026"
    assert regex("\\s*,\\s*").split_text("a , b,c") == ["a", "b", "c"]
    assert compile_regex("(ab").is_err()
}
```

## 14. For the user

Approval covers every row of "Decisions at a glance". Three are expensive to reverse once published, so they are
the ones to read closely:

1. **Names and templates** (§1, §4.3): `find_first`, `split_text` and the rest because `find`, `replace` and `split`
   are prelude names; JavaScript-style templates (`$1`, `$<name>`, a missing group stays literal) instead of Go's
   (`${1}`, `$1x` as a name, a missing group inserts `""`), because `${` is interpolation in Zontan strings.
2. **Loud rejections Go does not make** (§2, §3): `\p{...}`, non-ASCII characters under `(?i)`, and `$` before a
   literal. Each can be lifted later without changing a program; the reverse could not.
3. **Two language changes outside std** (§8): E0008 for `"${1}"` and E0003's regex hint, and the compile-time
   exception to the bar (§9.1).

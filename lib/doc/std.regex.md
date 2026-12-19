# std.regex

```
import std.regex (Regex, Match, regex, compile_regex, is_match, find_first, find_all, replace_first, replace_all, replace_all_with, split_text, escape_regex)
```

Compile once: `regex` and `compile_regex` build the matcher, so make the `Regex` before the loop that uses it and pass
it to the functions that need it. A pattern in a Zontan string doubles its backslashes: `regex("\\d+")`.

Regular expressions in RE2 syntax, as Go's `regexp`, matched in linear time: no backtracking, so no pattern makes a
search slow. Written in Zontan, it works on every target, `--target web` included.

| Item | Meaning |
|---|---|
| `regex(pattern: Str) -> Regex` | for a pattern written in the program: a bad one aborts at the first run that reaches it with `` regex `(`: missing `)` for the `(` at byte 0 `` |
| `compile_regex(pattern: Str) -> Result[Regex, Str]` | for a pattern that arrives at run time (an argument, a config file): `Err(reason)` |
| `is_match(re: Regex, text: Str) -> Bool` | a match anywhere in `text`; anchor with `^` and `$` for the whole text |
| `find_first(re: Regex, text: Str) -> Option[Match]` | the leftmost-first match |
| `find_all(re: Regex, text: Str) -> List[Match]` | every match, in order, never overlapping |
| `replace_first(re: Regex, text: Str, template: Str) -> Str` | the first match rewritten by the template |
| `replace_all(re: Regex, text: Str, template: Str) -> Str` | every match rewritten by the template |
| `replace_all_with(re: Regex, text: Str, replacement: fn(Match) -> Str) -> Str` | every match replaced by what the function returns: `re.replace_all_with(text, fn(m) { m.groups[1].upper() })` |
| `split_text(re: Regex, text: Str) -> List[Str]` | the pieces between the matches: `regex(",").split_text("a,b,,c")` is `["a", "b", "", "c"]` |
| `escape_regex(text: Str) -> Str` | `text` with a `\` before each of `\ . + * ? ( ) \| [ ] { } ^ $`: a pattern that matches it literally |
| `Match { text, byte_start, byte_end, groups, named }` | the matched text and its byte range in `text`; `groups[0]` the whole match, `groups[i]` the group of the `i`-th `(`; `named[name]` each named group; a group that took no part is `""` |

- `Regex` is opaque: it comes only from `regex` or `compile_regex` and has no fields to read, no text form, no
  `==` and no `contains` (E0247, also through a generic function); print or compare the pattern you compiled it
  from.
- Every function takes the `Regex` first, so method syntax reads naturally: `re.is_match(line)`,
  `re.replace_all(line, "$2 $1")`.
- The prelude's `find`, `replace`, `split` and `contains` work on `List` and `Str`, not on a `Regex`; the std.regex
  functions are `find_first`, `replace_first` or `replace_all`, `split_text` and `is_match`.

## Syntax

| Kind | Accepted |
|---|---|
| Characters | literals; `.`; `[xyz]`, `[^xyz]`, ranges `[a-z]`; `\d \D \s \S \w \W`, also inside brackets; ASCII classes `[[:alnum:]]`, `[[:alpha:]]`, `[[:digit:]]`, `[[:space:]]` and the others, negated `[[:^alpha:]]` |
| Composites | `xy`, `x\|y` |
| Repetitions | `x*`, `x+`, `x?`, `x{n,m}`, `x{n,}`, `x{n}`; lazy `x*?`, `x+?`, `x??`, `x{n,m}?`, `x{n,}?`, `x{n}?`; a `{` that does not start a valid count is a literal |
| Groups | `(re)`, `(?P<name>re)`, `(?<name>re)`, `(?:re)`; names of letters, digits and `_`, unique |
| Flags | `(?flags)` for the rest of the group, `(?flags:re)`; `i` case-insensitive (ASCII letters), `m` `^`/`$` at line ends, `s` `.` matches `\n`, `U` lazy and greedy swapped; `-` clears (`(?i-s)`) |
| Empty strings | `^`, `$`, `\A`, `\z`, `\b`, `\B` |
| Escapes | `\a \f \t \n \r \v`; octal `\123`; `\x7F`, `\x{10FFFF}`; `\Q...\E` literal text; `\` before any punctuation |

Rejected, each with its reason in the `Err` or the abort:

| Construct | Reason |
|---|---|
| backreferences `\1`, `\k<name>` | they need backtracking; capture the group and compare in code |
| lookaround `(?=`, `(?!`, `(?<=`, `(?<!` | not supported; match more and check the group in code, or use a second regex |
| possessive and atomic `a*+`, `(?>...)` | not supported; a repetition never backtracks here anyway |
| `\Z`, `\G`, `\K`, `\R`, `\h` and other unknown escapes | unknown escape; the end of the text is `\z` |
| `\pL`, `\p{Greek}`, `\PL`, `\P{...}` | Unicode classes need tables std does not carry; write code point ranges, `[\x{0400}-\x{04FF}]` |
| a non-ASCII character or range under `(?i)` | `(?i)` folds ASCII letters only; write both cases (`[éÉ]`) or scope the flag: `(?i:error) é` |
| `$` followed directly by a literal character other than `\n` | it never matches; a literal dollar sign is `\$`, written `"\\$"` |

## Meaning

| Construct | Meaning |
|---|---|
| `.` | any character (code point) but `\n`; under `s`, any character |
| `[à-ÿ]`, `[^é]`, `\x{1F600}` | code points and code point ranges |
| `\d`, `\s`, `\w` | `[0-9]`, `[\t\n\f\r ]`, `[0-9A-Za-z_]`: ASCII only, so `\w+` on `héllo` finds `h` and `llo` |
| `\b`, `\B` | between a `\w` byte and a non-`\w` byte (or an end) |
| `(?i)` | an ASCII letter matches both its cases; nothing else folds |
| `^`, `\A` / `$`, `\z` | the start / the end of the text (`$` is not before a final `\n`); under `m`, also just after / before a `\n` |

- **Leftmost-first**, as Perl, Python, JavaScript and Go: the match starts at the leftmost position where any match
  starts; there an alternation prefers its left branch, a greedy repetition more iterations, a lazy one fewer.
- **Captures.** A group holds the text it matched; inside a repetition, its last iteration.
- **Characters.** A match starts and ends on character boundaries; `byte_start` and `byte_end` are byte offsets, for
  `byte_slice`.
- **Iteration** (`find_all`, `replace_all`, `replace_all_with`, `split_text`): after a match ending at `e` the next
  search starts at `e`, after an empty match one character later, and an empty match where the previous match ended
  is skipped: `regex("a*").find_all("baaac")` gives `""`, `"aaa"`, `""` at bytes 0, 1-4 and 5.

## Templates

| In the template | Inserts |
|---|---|
| `$` and digits | the group of the longest prefix of the digits that is a group: `$1`, `$12` (with 12 groups), `$0` the whole match |
| `$<name>`, `$<3>` | the named or numbered group |
| `$$` | `$` |
| any other `$` | itself: `$9` when there is no group 9, `$x`, a `$` at the end |

With `(\w+)@(\w+)` on `ann@example`: `"$2 at $1"` gives `example at ann`, `"$1_x"` gives `ann_x`, `"US$$"` gives
`US$`. No template aborts, so one given at run time needs no check. Go and Rust's `${1}` is not a template here:
`"${1}"` is Zontan interpolation, and the compiler rejects it (E0008) with the fix `$1`.

## Patterns in string literals

Zontan has no raw strings; the string escapes run first, then std.regex reads what is left.

| Meant | Write | Not |
|---|---|---|
| a digit `\d` | `"\\d"` | `"\d"`: E0003, unknown escape |
| a literal dot `\.` | `"\\."` | `"\."`: E0003 |
| a literal dollar `\$` | `"\\$"` | `"\$"`: the string `$`, the end of the text |
| a literal brace `\{` | `"\\{"` | `"\{"`: the string `{`, so `"a\{2\}"` is the repetition `a{2}` |
| a backslash `\\` | `"\\\\"` | `"\\"`: one backslash, an error at the end of a pattern |

`escape_regex(text)` builds the pattern for a literal text without any of this.

## Errors, limits and cost

- `compile_regex` returns `Err("<problem> at byte <n>")`, `n` the byte offset in the pattern; the texts are part of
  the API, so tests may compare them: `` missing `)` for the `(` at byte 0 ``, ``unknown escape `\Z` at byte 0; the
  end of the text is `\z` ``, ``invalid character class range `z-a` at byte 1``.
- Limits, each an `Err`: a repetition count above 1000, nesting deeper than 1000, and a program above 50,000
  instructions after counted repetitions are expanded (`(a{1000}){100}`: `pattern too large`). Texts have no limit.
- A search is O(n·m), n the text and m the pattern's size; `find_all` over a whole text may read past each match, so
  `[a-z]*x|a` over `aaaa...` is quadratic, as in every linear-time engine. A literal every match must contain is
  looked for first, so a search of text without it is a scan.
- Compiling builds two DFAs, so `regex` costs about 5-120 µs (a plain literal, which needs none, about 1-3 µs):
  compile once, outside the loop. A search runs the
  forward DFA to the match's end and the reverse one back to its start; only a pattern with groups then runs the
  slower NFA over the match itself to fill them, so write `(?:...)` where no group is read.
- A pattern whose DFAs would pass 4,096 states keeps only the NFA (`is_match` keeps the forward DFA when that one
  fits): the same results, still linear, several times slower. That happens to a counted repetition after something that can match at many places, as
  `(a|b)*a(a|b){20}` or `.*x.{15}` (any of the last positions may be the `a` or the `x`); `\w{30}`, `(a|b){20}`
  and `[a-z]+@[a-z]+\.com` stay small.

## Example

```
module logscan

import std.io (print, read_lines)
import std.regex (Regex, regex, find_first, replace_all, split_text)

fn status_of(entry: Regex, line: Str) -> Str {
    match entry.find_first(line) {
        Some(m) => "${m.named["path"]} ${m.groups[2]}",
        None => "skip",
    }
}

fn main() -> Result[Unit, Str] uses io {
    let entry = regex("^(?:GET|POST) (?P<path>\\S+) (\\d{3})")
    for line in read_lines() {
        print(status_of(entry, line))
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
    assert status_of(regex("^(?:GET|POST) (?P<path>\\S+) (\\d{3})"), "GET /items 404 2ms") == "/items 404"
}
```

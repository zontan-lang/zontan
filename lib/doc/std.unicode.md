# std.unicode

```
import std.unicode (code_point, code_point_at, from_code_point)
```

| Item | Meaning |
|---|---|
| `code_point(c: Str) -> Int` | The code point of a one-character string (`code_point("é")` is `0xE9`); aborts unless `c` is exactly one character |
| `code_point_at(s: Str, byte_index: Int) -> Int` | The code point of the character that starts at that byte; aborts unless `0 <= byte_index < byte_len(s)` and the byte is the first byte of a character |
| `from_code_point(code: Int) -> Option[Str]` | The one-character string of `code`; `None` for a surrogate (`0xD800..=0xDFFF`) and outside `0..=0x10FFFF` |

The functions are pure and work on every target. The character at `byte_index` takes 1 byte when its code point is
below `0x80`, 2 below `0x800`, 3 below `0x10000` and 4 otherwise: add that to step to the next character. For text
by character, `chars`, `len` and `slice` of the prelude are simpler; `code_point_at` is for a scanner that already
walks bytes with `byte_at`.

Not in std: character classes and case mapping beyond ASCII (Go's `unicode.IsLetter`, `unicode.IsPunct` and
`strings.ToLower`, Rust's `char::is_alphabetic` and `to_lowercase`, Python's `unicodedata`), normalization and grapheme
clusters. They need the Unicode data tables, and Zontan ships no outside data. The prelude's `lower`, `upper`,
`is_alpha`, `is_digit` and `is_space` cover ASCII; a program that needs more carries its own table of code point
ranges, built from the Unicode Character Database by its author.

## Example

```
module code_points

import std.unicode (code_point, code_point_at, from_code_point)

fn utf8_width(code: Int) -> Int {
    if code < 0x80 { 1 } else if code < 0x800 { 2 } else if code < 0x10000 { 3 } else { 4 }
}

fn codes(s: Str) -> List[Int] {
    let mut at = 0
    let mut found: List[Int] = []
    while at < byte_len(s) {
        let code = code_point_at(s, at)
        found = found.push(code)
        at += utf8_width(code)
    }
    found
}

fn escaped(s: Str) -> Str {
    s.chars().map(fn(c) {
        let code = code_point(c)
        if code < 0x80 { c } else { "&#${code};" }
    }).join("")
}

test "a byte scanner decodes each character once" {
    assert codes("aé€😀") == [0x61, 0xE9, 0x20AC, 0x1F600]
}

test "characters outside ASCII become numeric references" {
    assert escaped("café") == "caf&#233;"
}

test "a surrogate has no string" {
    assert from_code_point(0x2014) == Some("—")
    assert from_code_point(0xD800) == None
}
```

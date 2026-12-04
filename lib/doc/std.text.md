# std.text

```
import std.text (byte_index_of, byte_index_of_any)
```

| Item | Meaning |
|---|---|
| `byte_index_of(s: Str, part: Str, from: Int) -> Option[Int]` | The byte offset of the first `part` that starts at or after byte `from`; `None` when there is none |
| `byte_index_of(s: Str, part: Str, from: Int, to: Int) -> Option[Int]` | The same, but the match must end at or before byte `to` |
| `byte_index_of(b: Bytes, part: Bytes, from: Int) -> Option[Int]` | The same on `Bytes`: any byte value, text or not |
| `byte_index_of(b: Bytes, part: Bytes, from: Int, to: Int) -> Option[Int]` | The same on `Bytes`, ending at byte `to` |
| `byte_index_of_any(s: Str, set: Str, from: Int) -> Option[Int]` | The byte offset of the first byte at or after `from` that is one of the characters of `set` |
| `byte_index_of_any(s: Str, set: Str, from: Int, to: Int) -> Option[Int]` | The same, but the byte must be before byte `to` |

The functions are pure and work on every target. The call aborts unless `0 <= from <= to <= byte_len(s)` (the
three-argument form has `to = byte_len(s)`), the rule of `byte_slice`: an offset outside the text is a bug in the
caller, so the search does not clamp it. On `Bytes` the rule reads `b.len()` for `byte_len(s)`. An empty `part`
gives `Some(from)`. The `set` of `byte_index_of_any` holds ASCII characters only and is not empty, else the call
aborts; so its match starts a character too.

A match of a non-empty `part` starts a character, because no character of UTF-8 text starts inside another one. So
`byte_slice(s, start, at)` is valid text whenever `start` is the start of a character, with no check by the caller.

`byte_index_of` is for a scanner that walks a text by byte offset and resumes after each match: a parser of lines,
fields or tokens. One search costs one pass over the bytes it looks at, and a one-byte `part` such as `","` is the
fastest. Write `byte_index_of(...).unwrap_or(to)` for "the next delimiter or the end". For a search without an
offset, `contains`, `index_of` and `split` of the prelude are simpler. The `Bytes` forms do the same over raw
data, such as the end of the header of a binary message, at the speed of the `Str` forms.

`byte_index_of_any` answers "where is the next of these delimiters", or with `.is_some()` "does this field need
quoting", in one pass instead of one `contains` per character. Sets of one to four characters are the fast case.
The set is read again on every call, so a call per short field costs a few nanoseconds more than a hand-written
loop that prepares it once.

## Example

```
module fields

import std.text (byte_index_of, byte_index_of_any)

fn fields(line: Str, separator: Str) -> List[Str] {
    let mut found: List[Str] = []
    let mut start = 0
    while true {
        match byte_index_of(line, separator, start) {
            Some(at) => {
                found = found.push(byte_slice(line, start, at))
                start = at + byte_len(separator)
            }
            None => {
                return found.push(byte_slice(line, start, byte_len(line)))
            }
        }
    }
}

fn quoted_if_needed(field: Str, separator: Str) -> Str {
    if byte_index_of_any(field, separator + "\"\n\r", 0).is_none() {
        return field
    }
    "\"" + field.replace("\"", "\"\"") + "\""
}

fn header_end(message: Bytes) -> Option[Int] {
    Some(byte_index_of(message, b"\r\n\r\n", 0)? + 4)
}

fn value_of(line: Str, key: Str) -> Option[Str] {
    let end = byte_index_of(line, "#", 0).unwrap_or(byte_len(line))
    let at = byte_index_of(line, " = ", 0, end)?
    if byte_slice(line, 0, at) != key {
        return None
    }
    Some(byte_slice(line, at + 3, end).trim())
}

test "fields between separators, empty ones kept" {
    assert fields("a,,b,é", ",") == ["a", "", "b", "é"]
    assert fields("a => b => c", " => ") == ["a", "b", "c"]
    assert fields("", ",") == [""]
}

test "a field is quoted only when it holds a special character" {
    assert quoted_if_needed("plain", ",") == "plain"
    assert quoted_if_needed("a,b", ",") == "\"a,b\""
    assert quoted_if_needed("say \"hi\"", ";") == "\"say \"\"hi\"\"\""
}

test "the header ends after the first blank line" {
    assert header_end(b"GET / HTTP/1.1\r\nHost: x\r\n\r\nbody") == Some(27)
    assert header_end(b"GET / HTTP/1.1\r\n") == None
}

test "a comment ends the search for the value" {
    assert value_of("name = zontan # the language", "name") == Some("zontan")
    assert value_of("name # = not a value", "name") == None
    assert value_of("size = 3", "name") == None
}
```

# std.json

JSON is what agent-written programs exchange most: HTTP bodies, config files, tool output. `std.json` parses and
prints it with one value type and a handful of accessors, so a program never hand-rolls a parser.

## Shape: a std module with real bodies

Every other std module is a list of signatures whose bodies live in `lib/runtime.zt`, wired to the backends through
name tables. JSON is pure computation, so `lib/std/json.zt` is an ordinary Zontan module instead: `tools/embed.zt`
embeds it in `compiler/stdlib.zt` (`std_bodies()`), and `import std.json (...)` checks and lowers it like a user
module (cached once per program, path `<std>/json.zt`). It runs on every target, wasm included, with no codegen
support. Only such modules may `import std.native`; json uses `str_from_bytes` from it to turn a `\uXXXX` escape into
text, which the prelude cannot do.

## API

```
pub enum Json {
    JsonNull,
    JsonBool(Bool),
    JsonInt(Int),
    JsonFloat(Float),
    JsonStr(Str),
    JsonList(List[Json]),
    JsonMap(Map[Str, Json]),
}

pub fn parse_json(text: Str) -> Result[Json, Str]
pub fn json_text(value: Json) -> Str
pub fn json_pretty(value: Json) -> Str
pub fn json_text_ordered(value: Json, keys: List[Str]) -> Str
pub fn json_pretty_ordered(value: Json, keys: List[Str]) -> Str
pub fn ordered_keys(value: Json, keys: List[Str]) -> List[Str]
pub fn field(value: Json, key: Str) -> Option[Json]
pub fn item(value: Json, index: Int) -> Option[Json]
pub fn as_bool(value: Json) -> Option[Bool]
pub fn as_int(value: Json) -> Option[Int]
pub fn as_float(value: Json) -> Option[Float]
pub fn as_str(value: Json) -> Option[Str]
pub fn as_list(value: Json) -> Option[List[Json]]
pub fn as_map(value: Json) -> Option[Map[Str, Json]]
pub fn is_null(value: Json) -> Bool
```

- Names. Importing an enum imports its variants into the module namespace, so the variants carry a `Json` prefix and
  the payload's type name (`JsonStr(Str)`, `JsonList(List[Json])`): they cannot clash with an agent's own `Text` or
  `Object`, and the rule "Json + payload type" is guessable. `parse`, `get` and `to_text` are avoided for the same
  reason (`get` is a prelude name; `parse` is a common user function).
- Errors are `Str`: `parse_json(body)?` works directly in `main` and in any function whose error type is `Str`, and
  programs print parse errors rather than match on them. The text is
  `invalid JSON at line 3, column 7: expected `:` after a key, found `}``; columns count characters from 1.
- Accessors return `Option` so lookups chain with `?` inside a function returning `Option`, or with
  `.and_then(as_int).ok_or("missing id")?` elsewhere, instead of match ladders. `as_float` also accepts a
  `JsonInt` (JSON does not distinguish `10` from `10.0`); `as_int` does not accept a `JsonFloat`.
- Building: values are built with the variants and a `Map` (`fields["id"] = JsonInt(7)`).

## Semantics

- Numbers. A number without `.` or exponent that fits in `Int` is `JsonInt`, so ids and cents stay exact; every other
  number is `JsonFloat` (an integer outside the `Int` range becomes the nearest `Float`, `1e400` becomes infinity).
  The grammar is RFC 8259's: no leading zeros, no `+`, no `.5` or `1.`.
- Strings. All RFC escapes are decoded, `\uXXXX` included; a surrogate pair becomes one character, and a lone
  surrogate is an error because a `Str` is UTF-8. Raw control characters (below U+0020) inside a string are errors.
  Output escapes `"`, `\` and control characters (`\n`, `\r`, `\t`, `\b`, `\f`, otherwise `\u00XX`) and writes
  everything else as is.
- Objects. A `Map` is ordered by key, so output lists keys in sorted order: printing is deterministic and the input
  order is not kept. A repeated key keeps its last value. `json_text_ordered` and `json_pretty_ordered` take the field
  order as a list of keys (see "Field order").
- Floats print like `to_str` (`1.5`, `0.0000001`, `-0.0`), which is valid JSON and round-trips exactly; NaN and the
  infinities print as `null`, as in JavaScript.
- `json_text` is compact (`{"a":[1,2]}`); `json_pretty` indents by two spaces, puts one item or field per line,
  writes `"key": value`, and prints empty lists and maps as `[]` and `{}`. Neither adds a trailing newline.
- Whitespace is space, tab, CR and LF. Anything but whitespace after the value is an error, and so is an empty text.
- Lists and maps nest at most 500 deep; deeper input is an error rather than an abort from running out of stack.

## Field order (2026-11-29)

Gap item `json key order` of [goals](goals.md#general-purpose-coverage): a report or a manifest has a fixed field
order, and the port of `bench/perf/resources.zt` carried 15 lines to walk the keys of a parsed document in one.

- **Decision: `Json` keeps its representation; the order is an argument of the writer.** `JsonMap(Map[Str, Json])`
  stays, and three functions take a list of keys: `json_text_ordered`, `json_pretty_ordered` and `ordered_keys`. In
  every object, at any depth, the keys the list names come first, in the order of the list (a key named twice counts
  at its first place, a key the object lacks is skipped), and the other keys follow in sorted order. With an empty
  list the output equals `json_text`'s.
- **Why not objects that remember the order they were built or parsed in.** That needs `JsonMap` to hold a list of
  members instead of a `Map`. Every program that builds an object (`out["id"] = JsonInt(7)`) or matches `JsonMap(m)`
  would stop compiling, building would cost more tokens per field, and `field` would become a linear scan, quadratic
  for a program that looks keys up in a large object: a cost the writer would have to plan around. The yardstick of
  [shapes](shapes.md) is Go: its maps print sorted (and iterate in random order), and a fixed order comes from a
  struct's declared fields, which is a chosen order too.
- **One list for the whole document.** Nested objects that need two conflicting orders (`id` before `name` in one,
  after it in another) cannot be written with one call; a program writes the inner value with its own list and none
  has asked for that. Trigger for a per-object order: a real program that needs it.
- **`ordered_keys` is public** because the program that found the gap needed the order to read, not to write: it
  walks the keys of a parsed object and prints table rows in that order.
- **Cost.** The ordered writers are code of their own (`write_in_order`): `json_text` and `json_pretty` run the same
  instructions as before (`json_std` with 1,000,000 records on macOS: 1.17 s before and after). Sharing one writer,
  with the ranks in the `Writer` or as a parameter, cost that path 8% (1.27 s), so the two loops are written twice.
  With a list, an object of n keys costs one rank lookup per key and a sort of the named ones; the length of the list
  is paid once per call.
- **This closes the question of the representation**: `Json`'s variants and payload types are public API and do not
  change ([direction](direction.md) §6.4).

## Out of scope

- Decoding into structs (`decode[User](json)`) needs reflection or derived code; the language has neither, so
  programs read fields with the accessors.
- Streaming, comments, trailing commas and other JSON5 extensions.
- Keeping the key order of the input, or the order a program inserted keys in: see "Field order".

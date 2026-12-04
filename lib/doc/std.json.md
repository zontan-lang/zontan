# std.json

```
import std.json (Json, parse_json, json_text, json_pretty, json_text_ordered, json_pretty_ordered, ordered_keys, field, item, as_bool, as_int, as_float, as_str, as_list, as_map, is_null)
```

The module is pure: it needs no effect.

| Item | Meaning |
|---|---|
| `enum Json { JsonNull, JsonBool(Bool), JsonInt(Int), JsonFloat(Float), JsonStr(Str), JsonList(List[Json]), JsonMap(Map[Str, Json]) }` | A JSON value |
| `parse_json(text: Str) -> Result[Json, Str]` | Parses one JSON document |
| `json_text(value: Json) -> Str` | Compact JSON text |
| `json_pretty(value: Json) -> Str` | JSON text indented by two spaces |
| `json_text_ordered(value: Json, keys: List[Str]) -> Str` | `json_text` with a field order: in every object the keys named in `keys` come first, in that order, then the other keys sorted |
| `json_pretty_ordered(value: Json, keys: List[Str]) -> Str` | `json_pretty` with the same field order |
| `ordered_keys(value: Json, keys: List[Str]) -> List[Str]` | The keys of an object in that order, `[]` for a non-object |
| `field(value: Json, key: Str) -> Option[Json]` | The member `key` of an object, `None` for a missing key or a non-object |
| `item(value: Json, index: Int) -> Option[Json]` | The item at `index` of an array, `None` out of range or for a non-array |
| `as_bool(value: Json) -> Option[Bool]` | `Some` only for `JsonBool` |
| `as_int(value: Json) -> Option[Int]` | `Some` only for `JsonInt` |
| `as_float(value: Json) -> Option[Float]` | `Some` for `JsonFloat` and `JsonInt` |
| `as_str(value: Json) -> Option[Str]` | `Some` only for `JsonStr` |
| `as_list(value: Json) -> Option[List[Json]]` | `Some` only for `JsonList` |
| `as_map(value: Json) -> Option[Map[Str, Json]]` | `Some` only for `JsonMap` |
| `is_null(value: Json) -> Bool` | `true` only for `JsonNull` |

- `parse_json` follows RFC 8259. It gives `JsonInt` for a number without `.` or exponent that fits in `Int` and
  `JsonFloat` for every other number (`2.0` and `1e3` are floats, so read them with `as_float`; a number too large
  for a `Float`, such as `1e400`, is an error); it decodes every
  escape (a lone surrogate is an error), rejects raw control characters in strings, trailing text and nesting deeper
  than 500, keeps the last value of a repeated key, and reports `invalid JSON at line L, column C: <reason>` (columns
  count characters).
- A `Map` is ordered by key, so `json_text` and `json_pretty` list keys in sorted order and the order of the input is
  not kept. For a fixed field order give the keys once, for every object of the document:
  `json_text_ordered(report, ["id", "name", "total"])`. A key the list does not name follows the named ones,
  sorted; a named key an object lacks is skipped.
- Output writes floats like `to_str` and NaN / infinities as `null`, escapes only
  `"`, `\` and control characters, and adds no trailing newline.
- Chain lookups through `Option`: `value.field("user").and_then(fn(u) { u.field("id") }).and_then(as_int)`. Inside a
  function returning `Option`, `?` reads better: `let id = value.field("user")?.field("id")?.as_int()?`.
- Importing `Json` imports its variants. Build output with the constructors: `JsonMap(empty_map().insert("ok", JsonBool(true)))`.

## Example

```
module profile

import std.json (Json, parse_json, json_text, field, as_int, as_str, as_list)

struct Profile {
    name: Str,
    age: Int,
    tags: List[Str],
}

fn required(doc: Json, key: Str) -> Result[Json, Str] {
    doc.field(key).ok_or("missing `${key}`")
}

fn read_tags(value: Json) -> Result[List[Str], Str] {
    let items = value.as_list().ok_or("`tags` must be an array")?
    let mut tags: List[Str] = []
    for entry in items.enumerate() {
        tags = tags.push(entry.item.as_str().ok_or("`tags[${entry.index}]` must be a string")?)
    }
    Ok(tags)
}

fn parse_profile(text: Str) -> Result[Profile, Str] {
    let doc = parse_json(text)?
    let name = required(doc, "name")?.as_str().ok_or("`name` must be a string")?
    let age = required(doc, "age")?.as_int().ok_or("`age` must be an integer")?
    if age < 0 {
        return Err("`age` must not be negative")
    }
    let tags = match doc.field("tags") {
        Some(value) => read_tags(value)?,
        None => [],
    }
    Ok(Profile { name: name, age: age, tags: tags })
}

fn summary(p: Profile) -> Str {
    let mut out: Map[Str, Json] = empty_map()
    out["name"] = JsonStr(p.name.upper())
    out["adult"] = JsonBool(p.age >= 18)
    out["tag_count"] = JsonInt(p.tags.len())
    out["tags"] = JsonList(p.tags.sort().map(fn(t) { JsonStr(t) }))
    json_text(JsonMap(out))
}

test "validates a profile and builds a summary" {
    let text = "{\"name\": \"Ana\", \"age\": 31, \"tags\": [\"ops\", \"db\"]}"
    match parse_profile(text) {
        Ok(p) => assert summary(p) == "{\"adult\":true,\"name\":\"ANA\",\"tag_count\":2,\"tags\":[\"db\",\"ops\"]}",
        Err(_) => assert false,
    }
    assert parse_profile("{\"name\": \"Bo\"}") == Err("missing `age`")
    assert parse_profile("{\"name\": \"Bo\", \"age\": 2.5}") == Err("`age` must be an integer")
    assert parse_profile("{\"name\": \"Bo\", \"age\": 4, \"tags\": [1]}") == Err("`tags[0]` must be a string")
    assert parse_profile("{\"name\": 1,}").is_err()
}

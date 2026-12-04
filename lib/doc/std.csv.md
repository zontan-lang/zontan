# std.csv

```
import std.csv (parse_csv, parse_csv_with, csv_text, csv_text_with, column_index)
```

CSV text in memory: the whole text in, rows of fields out, and rows back to text. RFC 4180 with strict quotes.
Written in Zontan, it works on every target; no effect.

| Item | Meaning |
|---|---|
| `parse_csv(text: Str) -> Result[List[List[Str]], Str]` | every record of the text, in order, as a list of fields; the header is `rows[0]`, the data `rows.drop(1)` |
| `parse_csv_with(text: Str, separator: Str) -> Result[List[List[Str]], Str]` | the same with another separator: `"\t"`, `";"`, `"\|"` |
| `csv_text(rows: List[List[Str]]) -> Str` | the rows as CSV text, quoting a field only where it must; `\n` between records, none after the last |
| `csv_text_with(rows: List[List[Str]], separator: Str) -> Str` | the same with another separator |
| `column_index(header: List[Str], name: Str) -> Option[Int]` | the index of the first field equal to `name` (exact text, case and spaces included) |

- A separator is one ASCII character other than `"`, `\r` and `\n`; any other value aborts at the call, whatever the
  text.
- A number in a field is the program's `to_int` or `to_float`, and its failure the program's error.
- `parse_csv(csv_text(rows)) == Ok(rows)` for rows without an empty record, with any separator.

## Reading

| Input | Meaning |
|---|---|
| `a,b,c` | three fields |
| `\n`, `\r\n` | ends a record; a `\r` right before the end of the text is dropped too; any other `\r` is data |
| no line end after the last record | the record still counts |
| a blank line | skipped: `"a\n\nb\n"` is two records; `""` (a quoted empty field) is a record |
| `"a,b"`, `"say ""hi"""`, a quoted line break | a quoted field ends at the next `"` that is not doubled; `""` inside is one `"`; separators, `\r` and `\n` inside are data, kept as they are (`\r\n` too) |
| ` a , b ` | spaces are data: `" a "`, `" b "` |
| a leading byte order mark | dropped, so an Excel export's first header field reads `name` |
| records with different field counts | returned as they are; compare `row.len()` with the header's |
| `""`, a byte order mark alone, only blank lines | `Ok([])` |

## Errors

The first error in text order, as `invalid CSV at line L, column C: <reason>`. Lines are 1-based and every `\n`
starts one, inside a quoted field too; columns are 1-based and count characters. The reasons are part of the API:

| Case | Position | Reason |
|---|---|---|
| a `"` in an unquoted field (`a"b`, ` "a"`) | the `"` | `quote inside an unquoted field` |
| text after a closing quote (`"a"b`, `"a" ,b`) | the character after the quote | `text after a closing quote` |
| a quoted field never closed | its opening `"` | `quoted field is never closed` |

`?` passes the message on in a function that returns `Result[_, Str]`.

## Writing

- A field is quoted when it holds the separator, `"`, `\r` or `\n`; each `"` inside is doubled. Every other field is
  written as it is: no quotes around spaces, numbers or empty fields.
- The only field of a one-field record is written `""` when empty, so the line is not blank; the first field of the
  text is quoted when it starts with a byte order mark.
- An empty record (`[]`) is an empty line, which reading skips.
- No line end after the last record, so `print(csv_text(rows))` writes the exact text; a file takes
  `write_file(path, csv_text(rows) + "\n")`. `csv_text([row])` is one record, for printing rows as they come.

Not in std.csv: lenient quotes, comment lines, trimming spaces, a field-count check, records as maps, typed columns,
`\r\n` between written records, a separator longer than one character or outside ASCII, encodings other than UTF-8
and a row stream over a file larger than memory. A TSV file whose fields hold raw quotes (`5" screen`) is not CSV:
split its lines at `"\t"`.

## Example

```
module totals

import std.io (print)
import std.env (args)
import std.fs (read_file, FsError)
import std.csv (parse_csv, csv_text, column_index)

fn region_totals(text: Str) -> Result[Str, Str] {
    let rows = parse_csv(text)?
    let header = rows.get(0).ok_or("empty file")?
    let region_at = column_index(header, "region").ok_or("no region column")?
    let amount_at = column_index(header, "amount").ok_or("no amount column")?
    let mut totals: Map[Str, Int] = empty_map()
    for row in rows.drop(1) {
        if row.len() != header.len() {
            return Err("a row has ${row.len()} fields, the header ${header.len()}")
        }
        let amount = to_int(row[amount_at]).ok_or("bad amount `${row[amount_at]}`")?
        totals[row[region_at]] = totals.get(row[region_at]).unwrap_or(0) + amount
    }
    Ok(csv_text([["region", "total"]].concat(totals.entries().map(fn(e) { [e.key, to_str(e.value)] }))))
}

fn describe(error: FsError) -> Str {
    match error {
        NotFound(path) => "${path}: not found",
        PermissionDenied(path) => "${path}: permission denied",
        Other(reason) => reason,
    }
}

fn main() -> Result[Unit, Str] uses io, env, fs {
    let path = args().get(0).ok_or("usage: totals <file.csv>")?
    print(region_totals(read_file(path).map_err(describe)?)?)
    Ok(())
}

test "totals per region, quoted fields included" {
    let text = "id,region,amount\r\n1,\"North, east\",5\r\n2,South,7\r\n3,\"North, east\",1\r\n"
    assert region_totals(text) == Ok("region,total\n\"North, east\",6\nSouth,7")
    assert region_totals("region,amount\nx,1,2") == Err("a row has 3 fields, the header 2")
    assert region_totals("region,amount\n\"x,1") == Err("invalid CSV at line 2, column 1: quoted field is never closed")
}
```

# std.csv: CSV text

Status: design, approved by the user (2026-11-29). Gap item `csv` (row 6) of [goals](goals.md#general-purpose-coverage);
shape S10 moves to std ([shapes](shapes.md)).

Why: S10 (read CSV with quoted fields, group and total, write CSV back) is a weight-3 shape, and today each program
carries its own parser: the eval 007 reference spends about 75 lines on it. A Go agent writes
`csv.NewReader(r).ReadAll()`, a Python agent `csv.reader(f)`.

## Decisions at a glance

| Question | Decision |
|---|---|
| Shape | `lib/std/csv.zt`, a std body in Zontan on every target; no builtin, no runtime change (a scan kernel only if the bar is missed, stage C3) |
| Model | whole text in, rows out: `parse_csv(text) -> Result[List[List[Str]], Str]`; rows in, text out: `csv_text(rows) -> Str`; no effect |
| Dialect | RFC 4180, strict about quotes: `""` inside a quoted field, a quote anywhere else is an error; `\n` and `\r\n` end a record; spaces are data |
| Lenient on | a leading BOM (dropped), blank lines (skipped), ragged rows (returned as they are), a missing final line end |
| Separator | `,`; `parse_csv_with(text, sep)` and `csv_text_with(rows, sep)` take another ASCII character (`"\t"`, `";"`, `"\|"`) |
| Header | no record type; `column_index(header, name) -> Option[Int]` finds a column by its exact name |
| Errors | one `Str`, as `parse_json`: `invalid CSV at line 3, column 7: quote inside an unquoted field`; lines count every `\n`, columns count characters; `?` passes it on in a function that returns `Result[_, Str]` |
| Writer | quotes a field only when it must; `\n` between records and none after the last, so `print(csv_text(rows))` writes the exact text; `parse_csv(csv_text(rows)) == Ok(rows)` |
| Streaming, `Bytes` | neither: the text is in memory, as `read_file` gives it; a row stream is a later item |
| Agents' guesses | `std.tsv`, `std.dsv`, `std.encoding.csv`, `std.table` and `std.tabular` get E0204 naming std.csv |
| Bar | speed: parse and write within 1.0x Go's `encoding/csv` (bench `bench/perf/csv`); tokens: eval task 034, Zontan output tokens per pass <= Go |
| Oracle | Go's `encoding/csv` as a black box over generated texts and generated rows, local Go (no Docker) |

## 1. API

```
import std.csv (parse_csv, parse_csv_with, csv_text, csv_text_with, column_index)

pub fn parse_csv(text: Str) -> Result[List[List[Str]], Str]
pub fn parse_csv_with(text: Str, separator: Str) -> Result[List[List[Str]], Str]
pub fn csv_text(rows: List[List[Str]]) -> Str
pub fn csv_text_with(rows: List[List[Str]], separator: Str) -> Str
pub fn column_index(header: List[Str], name: Str) -> Option[Int]
```

- `parse_csv` returns every record of the text as a list of fields, in order. The header is the first record, like any
  other: the program reads it with `rows[0]` and the data with `rows.drop(1)`.
- `parse_csv_with` and `csv_text_with` use `separator` in place of `,`. It must be one ASCII character other than
  `"`, `\r` and `\n`; any other value aborts at the call, as a mistake in the code, whatever the text.
- `column_index(header, name)` is the index of the first field equal to `name` (exact text, case and spaces
  included), `None` when there is none: `column_index(rows[0], "amount").ok_or("no amount column")?`.
- A number in a field is the program's `to_int` or `to_float`, and its failure is the program's error.

## 2. Reading

The rules come from RFC 4180 §2 and from the documentation of Go's `encoding/csv`, under the clean-room rules of
[sources](sources.md); no implementation is read. Where Go differs, §5 says how and why.

| Input | Meaning |
|---|---|
| `a,b,c` | three fields |
| `\n`, `\r\n` | ends a record; a `\r` right before the end of the text is dropped too; any other `\r` is data |
| no line end after the last record | the record still counts |
| a blank line (nothing between two line ends) | skipped, so `"a\n\nb\n"` is two records; `""` (a quoted empty field) is a record |
| `"a,b"`, `"say ""hi"""`, `"two`↵`lines"` | a quoted field: it ends at the next `"` that is not doubled; `""` is one `"`; separators, `\r` and `\n` inside are data, kept as they are |
| ` a , b ` | spaces are data: `" a "`, `" b "` |
| a leading BOM (U+FEFF) | dropped, so an Excel export's header reads `name`, not U+FEFF then `name` |
| records with different field counts | returned as they are; comparing `row.len()` with the header's is the program's check |
| `""` (empty text), a BOM alone, only blank lines | no records: `Ok([])` |

## 3. Errors

The first error in text order is reported as `invalid CSV at line L, column C: <reason>`, the form of `parse_json`.
Lines are 1-based and every `\n` starts a new one, inside a quoted field too. Columns are 1-based and count characters
(code points) from the start of the line; a dropped BOM is not counted.

| Case | Position | Reason |
|---|---|---|
| a `"` in an unquoted field (`a"b`, ` "a"`) | the `"` | `quote inside an unquoted field` |
| anything but the separator, a line end or the end of the text after a closing quote (`"a"b`, `"a" ,b`) | the character after the quote | `text after a closing quote` |
| a quoted field never closed | its opening `"` | `quoted field is never closed` |

The reasons are part of the API (tests compare them). A program that must report a line number prints the message as
it is.

## 4. Writing

- Fields are joined by the separator and records by `\n`. The last record has no `\n` after it, as `json_text` and
  `join` end, so `print(csv_text(rows))` writes the exact text; a file gets its final line end from the program:
  `write_file(path, csv_text(rows) + "\n")`.
- A field is quoted when it contains the separator, `"`, `\r` or `\n`, and each `"` inside is doubled. Two more cases
  are quoted so that reading gives the rows back: the only field of a one-field record when it is empty (`""`, so the
  line is not blank) and the first field of the text when it starts with a BOM.
- Every other field is written as it is: no quotes around spaces, numbers or empty fields.
- An empty record (`[]`) is an empty line, which reading skips: it is the one row that does not come back.
- `parse_csv(csv_text(rows)) == Ok(rows)` for every `rows` without an empty record, and the same with a separator.
- `csv_text([row])` is one record without a line end, for a program that prints rows as it goes.

## 5. Differences from Go's `encoding/csv`

Seen by running Go 1.26.5 on these inputs (black box).

| Input | std.csv | Go | Why |
|---|---|---|---|
| a leading BOM | dropped | kept in the first field | Excel writes it, and a header field of U+FEFF then `region` is not `"region"`: the lookup fails silently |
| `\r\n` inside a quoted field | kept | read as `\n` | RFC 4180: quoted content is data; the round trip keeps the field |
| ragged rows | returned | an error unless `FieldsPerRecord = -1` | a task that skips bad rows needs the others; Zontan's `row[i]` aborts loudly |
| written `[[""]]` | `""` | an empty line, read back as no record | the round trip |
| written field with a leading space | as it is | quoted | the reader keeps spaces, so no quote is needed |
| line end after the last written record | none | `\n` | `print` adds it |
| error column | characters | bytes | as `parse_json`; editors count characters |
| unterminated quote | at the opening `"` | at the end of the text | the opening quote is where the fix goes |
| text after a closing quote | at that text | at the quote | the character that is wrong |
| options | the separator | also `Comment`, `LazyQuotes`, `TrimLeadingSpace`, `FieldsPerRecord`, `ReuseRecord`, `UseCRLF` | §6 |

Python's `csv` reads `a"b` and `"a"b` without an error (`a"b`, `ab`) and gives `[]` for a blank line; std.csv follows
Go's strict quotes, since a silent misread is worse than an error with a position.

## 6. Out of scope

Each is a few lines of the program on top of the rows, or rare in agent tasks: lenient quotes, comment lines, trimming
spaces, a field-count check, records as maps keyed by the header, typed columns, the line where each record starts,
`\r\n` written between records, a separator outside ASCII or longer than one character, `Bytes` and encodings other
than UTF-8 (a Latin-1 export is the program's conversion), and a row stream over a file larger than memory (trigger:
a shape or an eval task that needs one). A later item may add any of them without changing what a program written
today means ([direction](direction.md) §6.4).

A TSV file whose fields carry raw quotes (`5" screen`) is not CSV: split its lines at `"\t"`.

## 7. Example

```
module main

import std.io (print)
import std.env (args)
import std.fs (read_file)
import std.csv (parse_csv, csv_text, column_index)

fn main() -> Result[Unit, Str] uses io, env, fs {
    let path = args().get(0).ok_or("usage: totals <file.csv>")?
    let rows = parse_csv(read_file(path).map_err(fn(e) { to_str(e) })?)?
    let header = rows.get(0).ok_or("empty file")?
    let region_at = column_index(header, "region").ok_or("no region column")?
    let amount_at = column_index(header, "amount").ok_or("no amount column")?
    let mut totals: Map[Str, Int] = empty_map()
    for row in rows.drop(1) {
        let amount = to_int(row[amount_at]).ok_or("bad amount `${row[amount_at]}`")?
        totals[row[region_at]] = totals.get(row[region_at]).unwrap_or(0) + amount
    }
    print(csv_text([["region", "total"]].concat(totals.entries().map(fn(e) { [e.key, to_str(e.value)] }))))
    Ok(())
}

test "quoted fields come back" {
    let rows = [["name", "note"], ["Ann", "says \"hi\", twice"], ["Bo", "two\nlines"]]
    assert csv_text(rows) == "name,note\nAnn,\"says \"\"hi\"\", twice\"\nBo,\"two\nlines\""
    assert parse_csv(csv_text(rows)) == Ok(rows)
    assert parse_csv("a,b\r\nc,\"d") == Err("invalid CSV at line 2, column 3: quoted field is never closed")
}
```

## 8. Build

- `lib/std/csv.zt`: the reader, the writer and `test` blocks: RFC 4180's examples, eval 007's parse cases that its
  rules share (every case without a blank line or a `\r`; error positions are the same rule), every row of §2-§4, and
  the round trip over generated rows. No effect, no import beyond `std.native`'s scans.
- Speed shape: a line without `"` splits at the separator with `scan_byte`, 8 bytes at a time; a line with a quote
  takes the byte loop. The writer fills one buffer as std.json's does (`new_str`, `put_str`, `set_byte_len`) and finds
  the fields that need quotes with a scan, not a loop per character.
- `compiler/check.zt`: `std.csv` in `STD_MODULE_LIST`, the guesses above with a hint naming `parse_csv`, `csv_text`,
  the `_with` forms and `column_index`; `tests/errors/e0204_std_tsv.zt`;
  `tests/modules/expected/unknown_std_module.stdout`. `tools/embed.zt` and `compiler/stdlib.zt` as for std.flags.
- Docs: `lib/doc/std.csv.md` and its `topics` line, a SPEC §9 row, shapes S10 to `std` with the proofs
  `eval 034, doc std.csv`, the goals meter (+3 weight, one more weight-3 shape) and gap row 6 marked done.

## 9. Bar and oracle

Speed. Bench `bench/perf/csv` (`csv.zt`, `csv.go`), Linux arm64 Docker, `ZONTAN_CPUS=1`, median of 5 runs. Two
generated inputs of 200,000 records of 8 fields (11.2 MB plain, 14.2 MB quoted): `plain` (numbers and words, `\n`) and `quoted` (a
quarter of the fields quoted, with separators, doubled quotes and one in fifty with a line break, `\r\n`). Four
timings: parse each input (`parse_csv` against `csv.NewReader` with `FieldsPerRecord = -1` and `ReadAll`) and write
each (`csv_text` against `csv.NewWriter` on a `bytes.Buffer` and `WriteAll`). Bar: each of the four <= 1.0x Go. Peak
RSS is reported, with no bar.

Results (C1, Linux arm64 Docker, `ZONTAN_CPUS=1`, median of 5 runs; Go's checks agree):

| Op | Zontan | Go | Ratio |
|---|---|---|---|
| parse plain | 19.6 ms | 35.8 ms | 0.55x |
| write plain | 15.7 ms | 25.0 ms | 0.63x |
| parse quoted | 45.0 ms | 47.4 ms | 0.95x |
| write quoted | 28.1 ms | 35.3 ms | 0.80x |

Over three runs of the runner parse quoted gave 0.95x, 0.98x and 0.97x. Peak RSS 61 MB against Go's 106 MB. The bar
is met, so C3 is not needed. What got there: `needs_quotes` tests a word at a time for the separator, `"`, `\n` and
`\r`; the reader keeps the place of the next `"` instead of scanning each field and line for it; field readers return
`Str` and leave an error in the reader instead of a `Result` per field.

Tokens. Eval task `034-csv-rollup`: a program `rollup <file>` reads sales records (a header with `region`, `product`,
`qty` and `price` in any order among other columns; quoted fields with separators, doubled quotes and line breaks;
`\r\n` line ends; blank lines), groups by region and product, and prints a CSV report (orders, quantity, revenue,
sorted by revenue then names) whose fields are quoted where they must be. Malformed CSV, a missing column, a ragged
row and a bad number print one line on stderr and exit 1 with nothing on stdout. Hidden tests check stdout and the
exit code, never the wording of an error. References in Zontan (std.csv), Go (`encoding/csv`) and Python (`csv`).
Bar: Zontan output tokens per passed task <= Go's on Large and on Mid effort low, 8 runs each, pass
and first-attempt rates no lower than Go's (the goal 1 rule of [goals](goals.md)).

Oracle, `tests/csv_oracle/` (development only, local Go as `tests/time_oracle`; `encoding/csv` does not depend on
the platform, so no Docker): `oracle.go` generates texts from a small alphabet (`a`, `é`, `,`, `"`, `\n`, `\r`,
space, a BOM first in some) and prints each with Go's result as one JSON line; `check.zt` parses each text with
`parse_csv` and compares. Rows the other way: `oracle.go` generates rows from the same alphabet, `check.zt` writes
them with `csv_text`, and Go's reader must give the rows back. The differences of §5 are applied before comparing (the
Go side drops a leading BOM; `\r\n` in Zontan's fields is compared as `\n`), and errors are compared as error against
result, plus the line of a quote in an unquoted field. Target: 0 mismatches over 100,000 texts and 100,000 row lists,
and two mutants caught: `""` read as the end of the field, and a `\r` before `\n` kept as data.

Results (C2). Oracle: `sh tests/csv_oracle/run.sh` (local Go; one pass is under 2 s): 100,000 generated texts against
Go's reader, 0 mismatches; 100,000 generated row lists written by `csv_text` and read back by Go's reader, 0
mismatches. Mutants: reading `""` as the end of the field gives 248 mismatches, keeping a `\r` before `\n` gives
10,127; both are caught and reverted. Eval task `034-csv-rollup`: the three references (Zontan with `std.csv`, Go with
`encoding/csv`, Python with `csv`) pass its 36 hidden cases; the agent runs wait for the user. The Go and Python
references check one rule less than the task's text: a quote inside an unquoted field is not tested, since Python's
reader accepts it.

## 10. Stages

- C1, one session (large high): `csv.zt` with its tests, the loader hint, embed, docs and SPEC, the bench and its
  numbers; `zt-x64-golden`, `tools/verify.sh` in Docker and `--mac`.
- C2, one session (mid medium): the oracle and its mutants, eval task 034 with its references and hidden cases,
  shapes and goals numbers, merge. The agent runs of 034 cost the user, so they wait for
  the user, as 032's (todo-cli) do.
- C3, only if C1 misses the speed bar (large high): a runtime scan for the first of four bytes (separator, `"`, `\r`,
  `\n`) beside `scan_byte`, with its audit row in [native-audit](notes/native-audit.md).

## Sources read and not opened

Read: RFC 4180 and the documentation of Go's `encoding/csv`. Not opened: any CSV implementation (stated in the opening rules above).

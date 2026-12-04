# CSV report

Parse CSV text, then total an `amount` column per `region`.

## `parse_csv`

- The text is a sequence of records separated by `"\n"`. Empty text has no records. When the text ends with `"\n"`,
  that last `"\n"` does not start a new record (so `"\n"` alone is one record with one empty field).
- Fields are separated by `,`.
- A field that starts with `"` is quoted. It ends at the next `"` that is not doubled; inside it, `""` stands for one
  `"`, and `,` and `"\n"` are ordinary characters. The value excludes the surrounding quotes.
- Errors, reporting the first one in text order:
  - unterminated quote: a quoted field is never closed. Report the line of its opening `"`.
  - bad quote: a `"` inside an unquoted field (anywhere but its first character), or a character other than `,` or
    `"\n"` right after a closing quote. Report the line and column of that character.
- Lines and columns are 1-based. Every `"\n"`, including one inside a quoted field, starts a new line; columns count
  characters.

## `summarize`

- Parse the text with `parse_csv`; its errors are reported as they are (Zontan wraps them in `Csv`).
- The first record is the header. It must contain the columns `region` and `amount` (exact names, any position,
  other columns are ignored). With no records, or no `region` column, report the missing column `region`; otherwise
  with no `amount` column, report `amount`. If a name appears twice, the first one counts.
- Every other record is a data row. Rows are numbered by record, with the header as row 1 (a quoted field spanning
  lines is still one row).
- A row whose field count differs from the header's is a ragged row (report its number). Otherwise its amount must be
  an optional `-` followed by one or more digits `0-9` and nothing else (no spaces, no `+`); if not, report a bad
  amount with the row number and the amount text. Report the first failing row.
- Group rows by the exact region text (which may be empty). For each region return the region, the number of rows and
  the sum of amounts, ordered by sum descending, then region ascending.

## Interface (Zontan)

Module `csv_report`:

```
pub enum CsvError {
    UnterminatedQuote { line: Int },
    BadQuote { line: Int, col: Int },
}

pub enum ReportError {
    Csv(CsvError),
    MissingColumn(Str),
    RaggedRow(Int),
    BadAmount { row: Int, text: Str },
}

pub struct RegionTotal {
    region: Str,
    rows: Int,
    sum: Int,
}

pub fn parse_csv(text: Str) -> Result[List[List[Str]], CsvError]
pub fn summarize(text: Str) -> Result[List[RegionTotal], ReportError]
```

## Interface (Python)

File `solution.py`:

```python
class CsvError(Exception): ...

class UnterminatedQuote(CsvError):
    def __init__(self, line: int): ...  # same-named attribute

class BadQuote(CsvError):
    def __init__(self, line: int, col: int): ...  # same-named attributes

class ReportError(Exception): ...

class MissingColumn(ReportError):
    def __init__(self, name: str): ...  # same-named attribute

class RaggedRow(ReportError):
    def __init__(self, row: int): ...  # same-named attribute

class BadAmount(ReportError):
    def __init__(self, row: int, text: str): ...  # same-named attributes

def parse_csv(text: str) -> list[list[str]]: ...  # raises CsvError
def summarize(text: str) -> list[tuple[str, int, int]]: ...  # (region, rows, sum); raises CsvError or ReportError
```

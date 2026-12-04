# Parse money

Parse a decimal amount such as `"12.34"` into an integer number of cents (`1234`).

Leading and trailing whitespace is ignored, and one optional leading `-` makes the amount negative. Run the checks
in this order and report the first one that fails:

1. **Empty**: nothing remains after trimming and removing the optional `-`.
2. **Invalid character**: scanning the remaining text left to right, the first character that is not a digit is
   reported, unless it is the first `.`. A second `.` is reported as the invalid character `"."`.
3. **Invalid format**: there is no digit before the `.`, or a `.` is present with no digit after it.
4. **Too many decimals**: more than 2 digits after the `.`.
5. **Overflow**: more than 15 digits before the `.`.

| Input | Result |
|---|---|
| `"12"` | `1200` |
| `"12.3"` | `1230` |
| `" -0.05 "` | `-5` |
| `"1,000"` | invalid character `","` |
| `"12."` | invalid format |
| `"12.345"` | too many decimals |

## Interface (Zontan)

Module `parse_money`:

```
pub enum MoneyError {
    Empty,
    InvalidChar(Str),
    InvalidFormat,
    TooManyDecimals,
    Overflow,
}

pub fn parse_cents(input: Str) -> Result[Int, MoneyError]
```

## Interface (Python)

File `solution.py`:

```python
class MoneyError(Exception):
    def __init__(self, kind: str, char: Optional[str] = None): ...
    # kind is one of: "empty", "invalid_char", "invalid_format", "too_many_decimals", "overflow"
    # char is set only for "invalid_char"; the attributes are `kind` and `char`

def parse_cents(input: str) -> int: ...  # raises MoneyError
```

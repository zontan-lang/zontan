# Spreadsheet

Compute what every cell of a small spreadsheet displays.

## Cells

- The input maps cell names to their contents. A cell name in the input is one uppercase letter `A`-`Z` (the column)
  followed by a row number `1`-`99` without leading zeros: `A1`, `C12`, `Z99`. A cell that is not in the input is
  empty.
- The contents decide what a cell holds:
  - `""`: the cell is empty.
  - an optional `-` followed by one or more digits `0-9` and nothing else (no spaces): a number (`"42"`, `"-7"`,
    `"007"` is 7, `"-0"` is 0).
  - a string starting with `=`: a formula, the text after the `=` (below).
  - anything else: text, kept as is (`" 5"`, `"1.5"`, `"hello"`).
- A value is a number (an integer; numbers in the tests stay far from overflow), a text, empty, or an error.
- The result maps every cell name of the input to what the cell displays: a number in decimal (`-3`), a text as is,
  `""` for empty, and an error as its code: `#PARSE!`, `#REF!`, `#NAME?`, `#DIV/0!`, `#VALUE!` or `#CYCLE!`.

## Formula syntax

The text after the `=` is read as tokens. Spaces (`" "`) are skipped. A number is a run of digits `0-9`. A word is a
run of one or more ASCII letters `a-z` `A-Z` followed by any digits `0-9` (`A1`, `SUM`, `ab12`, `B`). The symbols are
`<= >= <>` (two characters, matched first) and `+ - * / ( ) , : = < >`. Any other character makes the formula fail to
parse.

```
formula = compare
compare = sum [ ( "=" | "<>" | "<" | ">" | "<=" | ">=" ) sum ]
sum     = product { ( "+" | "-" ) product }
product = unary { ( "*" | "/" ) unary }
unary   = "-" unary | primary
primary = NUMBER | REF | NAME "(" [ arg { "," arg } ] ")" | "(" compare ")"
arg     = REF ":" REF | compare
```

A word directly followed by `(` is a function NAME; any other word is a reference REF. Binary operators of the same
level are left-associative, and comparisons do not chain (`1<2<3` fails to parse). A range `REF:REF` is allowed only
as a whole argument of a function.

The function names are `IF`, `SUM`, `MIN`, `MAX` and `COUNT`, uppercase only. `IF` needs exactly three arguments, none
of them a range; `SUM`, `MIN`, `MAX` and `COUNT` need at least one argument. A call to any other name (including
`sum` or `If`) parses with any arguments.

When the formula does not match the grammar (including leftover tokens, or nothing after the `=`) or breaks one of the
argument rules above, the cell's value is the error `#PARSE!`, whatever else the formula contains.

## Evaluation

- A number gives that number.
- A reference is valid only when it is a cell name as defined above (`a1`, `AA1`, `A0`, `A01`, `A100` and `B` are
  not). Evaluating an invalid reference gives `#REF!`. A valid reference gives the value of that cell, except that an
  empty cell gives the number 0. So a formula never gives empty, and `=A1` displays the text of `A1` when it holds
  text.
- Unary `-`, the binary operators `+ - * /` and the comparisons need numbers. `/` truncates toward zero (`-7/2` is -3); dividing by 0
  gives `#DIV/0!`. A comparison gives 1 when it holds and 0 otherwise (`=` is equal, `<>` not equal).
- An operator evaluates its left operand, then its right operand, and then checks them: an operand that is not a
  number makes the result `#VALUE!`.
- Errors propagate, and evaluation stops at the first error: when an operand, condition or argument gives an error, that
  error is the result at once and nothing after it is evaluated.
- `IF(c, a, b)` evaluates `c`, which must give a number (`#VALUE!` otherwise); when it is not 0 the result is the value
  of `a`, otherwise of `b`. Only the chosen one of `a` and `b` is evaluated.
- `SUM`, `MIN`, `MAX` and `COUNT` take their arguments in order and collect numbers. A range argument `X:Y` covers the
  rectangle with `X` and `Y` as opposite corners (in any order), visited row by row from the top, each row from left
  to right; it is `#REF!` if either corner is an invalid reference. A cell in the range that holds a number is
  collected, a text or empty cell is skipped, and an error stops the evaluation with that error. Any other argument
  must give a number, which is collected (text gives `#VALUE!`; a reference to an empty cell gives 0, which is
  collected). `SUM` adds the numbers, `MIN` and `MAX` give the smallest and largest (0 when nothing was collected), and
  `COUNT` gives how many there are.
- A call to any other function name gives `#NAME?` without evaluating its arguments.

## Order and cycles

The value of a cell is computed the first time it is needed and then reused. While a cell is being computed, a
reference to it (directly, through other cells, or in a range) gives `#CYCLE!` at that point; this error then
propagates like any other. Cells of the input are computed in order of column, then row number (`A2`, `A10`, `B1`),
each one unless it was already computed.

## Interface (Zontan)

Module `sheet`:

```
pub fn evaluate(cells: Map[Str, Str]) -> Map[Str, Str]
```

## Interface (Python)

File `solution.py`:

```python
def evaluate(cells: dict[str, str]) -> dict[str, str]: ...
```

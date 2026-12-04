# Calc: conditional expressions

The existing code below checks, optimizes and runs programs written in Calc, a small calculator language, and returns
a report. Add a conditional expression `c ? a : b` to Calc. Keep the module name and the public interface. Everything
not listed under Changes behaves as before.

## Changes

- New symbols `?` and `:`.
- Grammar: `expr = sum [ "?" expr ":" expr ]`. The conditional is the lowest-precedence expression and groups to the
  right (`a ? b : c ? d : e` is `a ? b : (c ? d : e)`). The branch after `?` may be any expression; the condition is a
  `sum`, so a conditional used as a condition needs parentheses: `(a ? b : c) ? d : e`.
- Value: evaluate the condition; if it is not zero, evaluate the expression after `?` and give its value, otherwise
  evaluate the expression after `:` and give its value. The branch that is not chosen is not evaluated, so it cannot
  cause a runtime division by zero.
- Check: the condition and both branches are checked, whatever the condition's value.
- Unused variables: a read anywhere in a conditional (condition or either branch) counts as a read.
- Optimization: fold the condition first. If the folded condition is a number, the conditional is replaced by the
  folded chosen branch; the other branch is dropped without being folded, and the warning `L:C constant condition` is
  reported at the position of the `?`. Otherwise the result is a conditional of the folded condition and both folded
  branches. A dropped branch reports no warnings of its own (constant conditions inside it are not reported, and
  division-by-zero warnings come only from the optimized program).
- Printing: `c ? a : b` with a single space around `?` and `:`. The condition is in parentheses when it is itself a
  conditional; the branches never are. A conditional that is the operand of unary `-` or of a binary operator is in
  parentheses; a conditional that is a call argument or a statement's value is not.

## Tokens

Positions are `L:C`: the 1-based line and 1-based column of a token's first character. A newline starts a new line at
column 1; every other character, including a tab, takes one column.

- Spaces, tabs and newlines are skipped. A `#` starts a comment that runs to the end of the line.
- A number is a run of digits `0-9`.
- A name starts with a character in `a-z`, `A-Z` or `_`, followed by any of `a-z`, `A-Z`, `0-9`, `_`. The words
  `let` and `print` are keywords; every other name is a name (including `min`, `max` and `abs`).
- The symbols are `+ - * / % ( ) , = ;`.
- Any other character fails with the error `L:C unexpected character X`, where `X` is the character.

The whole source is tokenized before parsing, so an unexpected character wins over any parse error.

## Grammar

```
program = { stmt }
stmt    = "let" NAME "=" expr ";" | "print" expr ";"
expr    = sum
sum     = product { ( "+" | "-" ) product }
product = unary { ( "*" | "/" | "%" ) unary }
unary   = "-" unary | primary
primary = NUMBER | NAME | NAME "(" [ expr { "," expr } ] ")" | "(" expr ")"
```

Binary operators are left-associative. A name directly followed by `(` is a call. When a token is found where the
grammar does not allow it, parsing fails with `L:C unexpected token` at that token; when the tokens run out where the
grammar needs one more, it fails with `unexpected end`. A failed tokenize or parse reports only that one error.

## Report

`run(source)` returns a report with four lists of strings: `errors`, `warnings`, `optimized` and `output`.

### Errors

After parsing, the statements are checked in order. Each `let` defines its name after its value is checked, so
`let x = x;` reads an undefined `x` unless an earlier `let` defined it.

- `L:C unknown variable x`: a name read before any `let` defined it, at the name.
- `L:C unknown function f`: a call to a name other than `min`, `max` and `abs`, at the called name.
- `L:C wrong arity f`: a call to `min` or `max` without exactly 2 arguments, or to `abs` without exactly 1, at the
  called name.

The arguments of every call are checked too. All errors are reported, sorted by position. If there is any error
(tokenize, parse or check), the report holds only the errors: `warnings`, `optimized` and `output` are empty.

### Warnings

Warnings are sorted by position.

- `L:C unused variable x`: a `let` binding whose name is not read before the next `let` of the same name or before the
  end of the program, at the position of the name in that `let`. Reads in the value of a `let` count for the earlier
  binding of that name (in `let x = x + 1;`, the `x` read is the previous binding).
- `L:C division by zero`: in the optimized program, a `/` or `%` whose right operand is the number `0`, at the
  operator.

### Optimized

Every statement after constant folding, printed as `let x = e;` or `print e;`. Folding goes through the statements in
order and keeps the constant value of each variable whose latest `let` folded to a number (a later `let` of the name
whose value does not fold to a number forgets it). Within an expression:

- a variable with a known constant value becomes that number;
- `-` applied to a number becomes the negated number;
- a binary operation on two numbers becomes its value, except `/` and `%` with a right operand of `0`, which stay;
- a call to `min`, `max` or `abs` whose arguments are all numbers becomes its value;
- everything else keeps its shape with folded operands.

Printing: a number in decimal (a negative number with a leading `-`), a name as is, `-e`, `a op b` with one space on
each side of the operator, a call as `f(a, b)` (arguments separated by `, `). Parentheses appear only where needed:
the levels are `+ -` (lowest), then `* / %`, then unary `-`, then numbers, names and calls. The left operand of a
binary operator is parenthesized when its level is lower than the operator's, the right operand when it is lower or
equal, and the operand of unary `-` when it is a binary operation.

### Output

The original (not optimized) program runs in order. `let` sets the variable, `print` appends the value in decimal.
Integers are unbounded in Python and 64-bit in Zontan; the tests stay far from overflow. `/` truncates toward zero and
`%` has the sign of the left operand. `min`, `max` and `abs` give the usual values. A division or `%` by zero at
runtime appends `error L:C division by zero` (at the operator) and stops the program.

## Example

```
let a = 4;
let b = a * 2 + c0;
```

gives errors `["2:17 unknown variable c0"]` and nothing else, while

```
let a = 4;
let b = a * (2 + 1);
let a = 7;
let c = 2;
print b / (a - 7);
```

gives warnings `["4:5 unused variable c", "5:9 division by zero"]`, optimized
`["let a = 4;", "let b = 12;", "let a = 7;", "let c = 2;", "print 12 / 0;"]` and output
`["error 5:9 division by zero"]`.

## Interface (Zontan)

Module `calc`:

```
pub struct Report {
    errors: List[Str],
    warnings: List[Str],
    optimized: List[Str],
    output: List[Str],
}

pub fn run(source: Str) -> Report
```

## Interface (Python)

File `solution.py`:

```python
class Report:
    errors: list[str]
    warnings: list[str]
    optimized: list[str]
    output: list[str]

def run(source: str) -> Report: ...
```

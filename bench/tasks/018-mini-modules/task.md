# Mini: conditional expressions

The project in the working directory checks, analyzes, optimizes and runs programs written in Mini, a small
imperative language, and returns a report. Its modules are listed below. Add a conditional expression `c ? a : b` to
Mini. Keep the entry module's name and its public interface. Everything not listed under Changes behaves as before;
the existing code is the full definition of that behavior.

## Changes

- New symbols `?` and `:`.
- Grammar: `expr = or [ "?" expr ":" expr ]`, where `or` is the existing expression grammar (`||` and everything that
  binds tighter). The conditional is the lowest-precedence expression and groups to the right
  (`a ? b : c ? d : e` is `a ? b : (c ? d : e)`). The branch after `?` may be any expression; the condition is an
  `or` expression, so a conditional used as a condition needs parentheses: `(a ? b : c) ? d : e`. The position of a
  conditional is the position of its `?`.
- Value: evaluate the condition; if it is not zero, evaluate the expression after `?` and give its value, otherwise
  evaluate the expression after `:` and give its value. The branch that is not chosen is not evaluated at all (no
  output, no runtime error, no steps or calls from it).
- Optimization: fold the condition first. If the folded condition is a number, the conditional is replaced by the
  folded chosen branch; the other branch is dropped without being folded, and the warning `L:C constant condition` is
  reported at the position of the `?`. Otherwise the result is a conditional of the folded condition and both folded
  branches. A dropped branch reports no warnings from folding.
- Printing: `c ? a : b` with a single space around `?` and `:`. The condition is in parentheses when it is itself a
  conditional; the branches never are. A conditional that is the operand of a unary or binary operator is in
  parentheses; a conditional that is a call argument, an `if` or `while` condition or a statement's value is not.
- Every other analysis treats a conditional as an expression with three subexpressions (condition, then-branch,
  else-branch): checks, warnings and statistics look into all three, whatever the condition's value.

## Mini

A program is a sequence of function declarations and statements. Functions are visible everywhere (they may be
called before they are declared), have their own scope holding their parameters, and cannot see the variables of the
top level. Blocks `{ ... }` open a new scope. Statements: `let x = e;`, `x = e;`, `print e;`, a call `f(a, b);`,
`return e;` (functions only), `if e { ... }` with optional `else { ... }` or `else if`, and `while e { ... }`. Values
are integers; a condition is true when it is not zero. Operators from lowest to highest precedence: `||`, `&&`,
`== !=`, `< <= > >=`, `+ -`, `* / %`, unary `- !`. `min`, `max` and `abs` are built-in functions. Comments start with
`#`. Positions are `L:C`, the 1-based line and column of a token's first character.

`run(source)` returns a report with five lists of strings:

- `errors`: a tokenize or parse error alone, or else every check error sorted by position. When there are errors,
  the other lists are empty.
- `warnings`: sorted by position (and message): unused variables, parameters and functions, recursive functions,
  unreachable code, `same operands`, `constant condition` and `division by zero` (found in the optimized program).
- `optimized`: the program after constant folding and simplification, printed with minimal parentheses and four-space
  indentation.
- `output`: the printed values of the original program, ending with `error ...` when it stops on a runtime error
  (division by zero, step limit, call depth).
- `stats`: counts of functions, statements, expressions and calls, the maximum expression depth and statement
  nesting, and the pure functions.

The existing code defines every detail of these. Integers are unbounded in Python and 64-bit in Zontan; the tests stay
far from overflow.

## Example

```
fn sign(x) {
    return x > 0 ? 1 : x < 0 ? -1 : 0;
}
let a = 3;
print sign(a) + sign(1 - 2 ? -a : a);
print (a ? 1 : 2) * 0;
```

gives errors `[]`, warnings `["5:28 constant condition"]`, optimized
`["fn sign(x) {", "    return x > 0 ? 1 : x < 0 ? -1 : 0;", "}", "let a = 3;", "print sign(a) + sign(-a);", "print 0;"]`,
output `["0", "0"]` and stats `["functions 1", "statements 4", "expressions 30", "calls 2", "max depth 5",
"max nesting 1", "pure sign"]`.

## Interface (Zontan)

Entry module `mini` (`mini.zt`):

```
pub struct Report {
    errors: List[Str],
    warnings: List[Str],
    optimized: List[Str],
    output: List[Str],
    stats: List[Str],
}

pub fn run(source: Str) -> Report
```

## Interface (Python)

Entry file `solution.py`:

```python
class Report:
    errors: list[str]
    warnings: list[str]
    optimized: list[str]
    output: list[str]
    stats: list[str]

def run(source: str) -> Report: ...
```

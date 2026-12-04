# Calculator: conditionals

The existing calculator module below evaluates integer expressions with variables and `let` bindings. Extend it with
remainder, comparisons and `if` expressions. Keep the module name and the public interface; everything not listed under
Changes behaves as before.

## Changes

- New symbols `%`, `<` and `>`. New keywords `if`, `then` and `else`.
- `%` is a remainder at the same level as `*` and `/`.
- `<` and `>` compare two sums and give `1` when true, `0` when false. They do not chain.
- `if c then a else b` evaluates `c`, then only the branch it selects.

## Tokens

Positions are 0-based character indices into the text.

- Spaces are skipped.
- A number is a run of digits `0-9`.
- A word starts with a character in `a-z` or `_`, followed by any of `a-z`, `0-9`, `_`. The words `let`, `in`, `if`,
  `then` and `else` are keywords; every other word is a variable name.
- The symbols are `+ - * / % < > ( ) =`.
- Any other character fails as an unexpected character, reporting its position and the character.

Tokenize the whole text before parsing, so an unexpected character wins over any parse error.

## Grammar

```
expr    = "let" NAME "=" expr "in" expr | "if" expr "then" expr "else" expr | compare
compare = sum [ ("<" | ">") sum ]
sum     = product { ("+" | "-") product }
product = factor { ("*" | "/" | "%") factor }
factor  = NUMBER | NAME | "-" factor | "(" expr ")"
```

`+ - * / %` are left-associative. A comparison has at most one operator, so in `1 < 2 < 3` the second `<` is a leftover
token. The body of a `let` and the `else` branch of an `if` extend as far to the right as possible. All tokens must be
used.

- When a token is found where the grammar does not allow it (including a keyword used as a name, and a leftover token
  after a complete expression), parsing fails as an unexpected token, reporting the token's start position.
- When the tokens run out where the grammar needs one more, parsing fails as an unexpected end.

## Evaluation

- A name is looked up in the innermost enclosing `let` that binds it, otherwise in `variables`; if neither has it, the
  evaluation fails as an unknown variable, reporting the name.
- `let x = v in body` evaluates `v` first, then `body` with `x` bound to its value. An inner `let` may rebind a name.
- `if c then a else b` evaluates `c`; when it is not `0` the result is `a`, otherwise `b`. The branch that is not
  selected is not evaluated, so its errors are not reported.
- `/` divides integers, truncating toward zero. `%` is the remainder of that division, so it has the sign of the left
  operand: `-7 % 2` is `-1` and `7 % -2` is `1`. Dividing or taking the remainder by zero fails as division by zero.
- `a < b` and `a > b` are `1` when the comparison holds and `0` otherwise.
- Operands are evaluated left to right, so the first failure in that order is reported.
- Numbers in the tests stay far from 64-bit overflow.

## Interface (Zontan)

Module `calc` (unchanged):

```
pub enum CalcError {
    UnexpectedChar { pos: Int, ch: Str },
    UnexpectedToken { pos: Int },
    UnexpectedEnd,
    UnknownVariable(Str),
    DivisionByZero,
}

pub fn evaluate(text: Str, variables: Map[Str, Int]) -> Result[Int, CalcError]
```

## Interface (Python)

File `solution.py` (unchanged):

```python
class CalcError(Exception): ...

class UnexpectedChar(CalcError):
    def __init__(self, pos: int, ch: str): ...  # same-named attributes

class UnexpectedToken(CalcError):
    def __init__(self, pos: int): ...  # same-named attribute

class UnexpectedEnd(CalcError):
    def __init__(self): ...

class UnknownVariable(CalcError):
    def __init__(self, name: str): ...  # same-named attribute

class DivisionByZero(CalcError):
    def __init__(self): ...

def evaluate(text: str, variables: dict[str, int]) -> int: ...  # raises CalcError
```

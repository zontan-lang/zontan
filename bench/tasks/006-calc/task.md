# Calculator

Evaluate an integer expression with variables and `let` bindings.

## Tokens

Positions are 0-based character indices into the text.

- Spaces are skipped.
- A number is a run of digits `0-9`.
- A word starts with a character in `a-z` or `_`, followed by any of `a-z`, `0-9`, `_`. The words `let` and `in` are
  keywords; every other word is a variable name.
- The symbols are `+ - * / ( ) =`.
- Any other character fails as an unexpected character, reporting its position and the character.

Tokenize the whole text before parsing, so an unexpected character wins over any parse error.

## Grammar

```
expr    = "let" NAME "=" expr "in" expr | sum
sum     = product { ("+" | "-") product }
product = factor { ("*" | "/") factor }
factor  = NUMBER | NAME | "-" factor | "(" expr ")"
```

`+ - * /` are left-associative. The body of a `let` extends as far to the right as possible. All tokens must be used.

- When a token is found where the grammar does not allow it (including a keyword used as a name, and a leftover token
  after a complete expression), parsing fails as an unexpected token, reporting the token's start position.
- When the tokens run out where the grammar needs one more, parsing fails as an unexpected end.

## Evaluation

- A name is looked up in the innermost enclosing `let` that binds it, otherwise in `variables`; if neither has it, the
  evaluation fails as an unknown variable, reporting the name.
- `let x = v in body` evaluates `v` first, then `body` with `x` bound to its value. An inner `let` may rebind a name.
- `/` divides integers, truncating toward zero. Dividing by zero fails as division by zero.
- Operands are evaluated left to right, so the first failure in that order is reported.
- Numbers in the tests stay far from 64-bit overflow.

## Interface (Zontan)

Module `calc`:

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

File `solution.py`:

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

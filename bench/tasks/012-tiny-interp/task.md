# Tiny interpreter

Run a program written in Tiny, a small imperative language, and return what it printed.

## Tokens

Positions are 0-based character indices into the source.

- Spaces, tabs (`\t`) and newlines (`\n`) are skipped. A `#` starts a comment that runs to the end of the line.
- A number is a run of digits `0-9`.
- A name starts with a character in `a-z`, `A-Z` or `_`, followed by any of `a-z`, `A-Z`, `0-9`, `_`. The words
  `let if else while fn return print true false` are keywords; every other name is an identifier.
- The symbols are `== != <= >= && ||` (two characters, matched first) and `+ - * / % < > ! = ( ) { } , ;`.
- Any other character (including a lone `&` or `|`) fails as an unexpected character, reporting its position and the
  character.

Tokenize the whole source before parsing, so an unexpected character wins over any parse error.

## Grammar

```
program   = { item }
item      = function | stmt
function  = "fn" IDENT "(" [ IDENT { "," IDENT } ] ")" block
block     = "{" { stmt } "}"
stmt      = "let" IDENT "=" expr ";"
          | IDENT "=" expr ";"
          | "print" expr ";"
          | "if" expr block [ "else" ( block | if_stmt ) ]
          | "while" expr block
          | "return" expr ";"
          | expr ";"
expr      = and { "||" and }
and       = compare { "&&" compare }
compare   = sum [ ( "==" | "!=" | "<" | "<=" | ">" | ">=" ) sum ]
sum       = product { ( "+" | "-" ) product }
product   = unary { ( "*" | "/" | "%" ) unary }
unary     = ( "-" | "!" ) unary | primary
primary   = NUMBER | "true" | "false" | IDENT | IDENT "(" [ expr { "," expr } ] ")" | "(" expr ")"
```

`if_stmt` is the `"if"` form of `stmt`, so `else if` chains. A statement that starts with an identifier followed by
`=` is an assignment; any other statement starting with an identifier is an expression statement. Binary operators of
the same level are left-associative, and comparisons do not chain (`1 < 2 < 3` fails at the second `<`).

- `fn` may appear only at the top level of the program, and `return` only inside a function body (at any depth of
  blocks). Elsewhere each is an unexpected token.
- When a token is found where the grammar does not allow it, parsing fails as an unexpected token, reporting the
  token's start position. When the tokens run out where the grammar needs one more, parsing fails as an unexpected end.
- After parsing, two functions with the same name fail as a duplicate function, reporting the name and the position of
  the second definition's name. A failed parse runs nothing and prints nothing.

## Values and scopes

A value is an integer (64-bit; numbers in the tests stay far from overflow) or a boolean.

- Every function of the program is defined before the first statement runs, so a function may be called above its
  definition. Functions and variables have separate names: a variable may share a function's name.
- The top-level statements run in order, in a global scope. A block (the body of an `if`, `else` or `while`) opens a
  new scope inside the current one, closed at the end of the block.
- `let x = e` evaluates `e` and then creates `x` in the current scope. If `x` already exists in that same scope, it is
  replaced. A variable in an outer scope with the same name is hidden until the block ends.
- `x = e` evaluates `e` and then changes the innermost visible `x`. If no `x` is visible, it fails as an unknown
  variable.
- Reading a name looks it up from the innermost scope outwards; if it is not found it fails as an unknown variable.
- A function call runs the function body in a fresh scope that holds only the parameters, bound in order. The body
  cannot see the global scope or the caller's variables. `return e` ends the call with the value of `e`; a body that
  finishes without `return` returns `0`.

## Evaluation

- `+ - * / %` take integers and give an integer. `/` truncates toward zero, and `%` has the sign of the left operand.
  `/` or `%` by zero fails as division by zero.
- `< <= > >=` take integers and give a boolean. `==` and `!=` take two integers or two booleans.
- `&&` and `||` take booleans and short-circuit: the right operand is not evaluated when the left one decides.
  `!` takes a boolean, unary `-` an integer.
- An operand of the wrong type fails as a type mismatch at the operator's position. For a binary operator, both
  operands are evaluated (left first, unless short-circuited) before the types are checked.
- The condition of an `if` or `while` must be a boolean, otherwise it fails as a type mismatch at the position of the
  `if` or `while` keyword.
- `print e` appends one line: an integer in decimal (`-5`), a boolean as `true` or `false`.
- An expression statement evaluates the expression and discards its value.
- A call first looks up the function (unknown function, at the position of the called name), then compares the number
  of arguments with the number of parameters (wrong arity, at the called name, with the expected and the given count),
  then evaluates the arguments left to right, and only then, if the call would make more than 50 calls active at the
  same time, fails as a stack overflow at the called name. The top level is not a call, so calls may nest 50 deep.
- An unknown variable reports the name and the position of that name (in `x = e`, the position of `x`).
- Every statement counts as one step when it starts to run, including `if` and `while` statements themselves and every
  statement inside a block or a function body each time it runs. The `if` after an `else` is a statement of its own.
  Starting a statement when 10,000 steps have already
  run fails as the step limit.

## Result

The lines printed, in order, and the error that stopped the program, if any. A runtime error stops the program but
keeps the lines printed before it.

## Interface (Zontan)

Module `tiny`:

```
pub enum TinyError {
    UnexpectedChar { pos: Int, ch: Str },
    UnexpectedToken { pos: Int },
    UnexpectedEnd,
    DuplicateFunction { pos: Int, name: Str },
    UnknownVariable { pos: Int, name: Str },
    UnknownFunction { pos: Int, name: Str },
    WrongArity { pos: Int, expected: Int, given: Int },
    TypeMismatch { pos: Int },
    DivisionByZero { pos: Int },
    StackOverflow { pos: Int },
    StepLimit,
}

pub struct Outcome {
    output: List[Str],
    error: Option[TinyError],
}

pub fn run(source: Str) -> Outcome
```

## Interface (Python)

File `solution.py`:

```python
class TinyError(Exception): ...

class UnexpectedChar(TinyError):
    def __init__(self, pos: int, ch: str): ...  # same-named attributes

class UnexpectedToken(TinyError):
    def __init__(self, pos: int): ...

class UnexpectedEnd(TinyError):
    def __init__(self): ...

class DuplicateFunction(TinyError):
    def __init__(self, pos: int, name: str): ...

class UnknownVariable(TinyError):
    def __init__(self, pos: int, name: str): ...

class UnknownFunction(TinyError):
    def __init__(self, pos: int, name: str): ...

class WrongArity(TinyError):
    def __init__(self, pos: int, expected: int, given: int): ...

class TypeMismatch(TinyError):
    def __init__(self, pos: int): ...

class DivisionByZero(TinyError):
    def __init__(self, pos: int): ...

class StackOverflow(TinyError):
    def __init__(self, pos: int): ...

class StepLimit(TinyError):
    def __init__(self): ...

def run(source: str) -> tuple[list[str], TinyError | None]: ...  # returns the error, never raises it
```

Every attribute has the same name as its constructor parameter.

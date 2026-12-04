# Python 3.11 Reference

This reference summarizes the parts of Python 3.11 and its standard library that small programs usually need. It
adds no rules: everything Python allows is allowed, including features this document does not mention.

## 1. Files and modules

- One file is one module. A module's name is its file name without `.py`. Code at the top level runs when the
  module is first imported; guard script code with `if __name__ == "__main__":`.
- Imports:
  ```
  import json
  from pathlib import Path
  from billing import Invoice, total
  import collections as col
  ```
  `from billing import ...` loads `billing.py` from the directories on `sys.path`, which starts with the directory of
  the script being run (or the current directory for `python -m`).
- Names starting with `_` are private by convention; `from m import *` skips them and honours `__all__` when it is
  defined. Nothing enforces privacy.
- Circular imports work only when neither module needs the other's names while it is still being executed; move the
  import into a function or restructure the modules otherwise.
- A failing import raises `ImportError` (or `ModuleNotFoundError`) at the import statement.

## 2. Lexical structure

- Comments: `#` to end of line. Docstrings are string literals that start a module, class or function body.
- Indentation delimits blocks: use 4 spaces. Mixing tabs and spaces in one block is an error.
- Naming conventions (PEP 8): `snake_case` for functions and variables, `PascalCase` for classes, `UPPER_SNAKE` for
  constants. They are conventions, not rules.
- Keywords: `False None True and as assert async await break class continue def del elif else except finally for
  from global if import in is lambda nonlocal not or pass raise return try while with yield`; soft keywords `match`,
  `case`, `_`, `type`.
- Literals:
  - `int`: `42`, `1_000_000`, `0x2A`, `0o52`, `0b101010` (arbitrary precision).
  - `float`: `3.14`, `.5`, `1e-3`, `float("inf")`, `float("nan")`.
  - `bool`: `True`, `False` (a subclass of `int`).
  - `str`: `"text"` or `'text'`; escapes `\n \t \r \\ \" \' \x41 é`. Raw strings `r"\d+"` keep backslashes.
    Triple quotes `"""..."""` span lines. f-strings interpolate: `f"total: {price * qty}"`, `f"{x!r}"`,
    `f"{value:>8.2f}"`, `f"{n:05d}"`; write `{{` and `}}` for literal braces.
  - `bytes`: `b"raw"`.
  - `None`: the single value of `NoneType`.
- A statement ends at the end of the line. Lines continue inside `()`, `[]` and `{}`, or after a trailing `\`.
  Several statements may share a line with `;`, but one per line is the norm.

## 3. Types

| Type | Meaning |
|---|---|
| `int`, `float`, `bool`, `str`, `None` | Primitives; `int` never overflows |
| `list[T]` | Mutable ordered sequence. Literal: `[1, 2, 3]`, `[]` |
| `tuple[A, B]`, `tuple[T, ...]` | Immutable sequence. Literal: `(1, "a")`, `()`, `(x,)` |
| `dict[K, V]` | Mutable mapping; keys must be hashable; iteration follows insertion order. Literal: `{"a": 1}`, `{}` |
| `set[T]`, `frozenset[T]` | Unordered unique items. Literal: `{1, 2}`; the empty set is `set()` |
| `T \| None`, `Optional[T]` | A value or `None` |
| `Callable[[A, B], R]` | Function type (from `collections.abc` or `typing`) |

- Variables are references to objects. Assignment and argument passing never copy: `b = a` makes `b` and `a` name
  the same list, and a function that calls `xs.append(1)` changes the caller's list. Copy explicitly with `xs[:]`,
  `list(xs)`, `dict(d)`, `copy.copy(x)` or `copy.deepcopy(x)`.
- `int`, `float`, `str`, `tuple`, `frozenset`, `bytes` and `None` are immutable; `list`, `dict`, `set` and ordinary
  class instances are mutable.
- Type annotations are optional and not checked at run time: `def f(x: int) -> str:`. `from __future__ import
  annotations` delays their evaluation.
- `==` compares values (calling `__eq__`); `is` compares identity and is the right test for `None`. `<`, `<=`, `>`,
  `>=` work on numbers, strings, and lists and tuples (lexicographically); mixing `int` and `str` raises `TypeError`.
- Truthiness: `0`, `0.0`, `""`, `[]`, `()`, `{}`, `set()` and `None` are false; most other values are true.
- Conversions: `int("42")`, `int(3.9) == 3`, `float("2.5")`, `str(x)`, `repr(x)`, `bool(x)`, `list(iterable)`,
  `tuple(iterable)`, `dict(pairs)`, `set(iterable)`. `int("x")` raises `ValueError`.

User-defined types:

```
from dataclasses import dataclass, field
from enum import Enum


@dataclass
class Item:
    name: str
    price: int
    qty: int = 1


@dataclass(frozen=True)
class Point:
    x: float
    y: float


@dataclass
class Basket:
    items: list[Item] = field(default_factory=list)


class Color(Enum):
    RED = 1
    GREEN = 2
```

- `@dataclass` generates `__init__`, `__repr__` and `__eq__`; `frozen=True` makes instances immutable and hashable;
  `order=True` adds comparisons. Mutable defaults need `field(default_factory=...)`.
- Plain classes define `__init__(self, ...)` and methods taking `self`; `@staticmethod`, `@classmethod` and
  `@property` decorate methods. Inheritance: `class Circle(Shape):`, `super().__init__(...)`.
- A sum type is usually a base class with dataclass subclasses, or a union alias:
  `Shape = Circle | Rect`. Recursive types refer to themselves by name in annotations, e.g. a syntax tree
  `@dataclass class Add: left: "Expr"; right: "Expr"`.
- `typing.NamedTuple` gives an immutable record that is also a tuple.

## 4. Functions and variables

```
def total(items: list[Item]) -> int:
    return sum(i.price * i.qty for i in items)


def first(xs: list[T]) -> T | None:
    return xs[0] if xs else None


MAX_RETRIES = 3
```

- Parameters may have defaults (`def f(x, n=1)`), be keyword-only (after `*`), positional-only (before `/`), or
  collect extra arguments (`*args`, `**kwargs`). Never use a mutable default such as `def f(xs=[])`: it is shared
  between calls; use `None` and create the list inside.
- A function without `return` returns `None`. Several values are returned as a tuple: `return lo, hi`, unpacked with
  `lo, hi = bounds(xs)`.
- Variables need no declaration; the first assignment creates them. Assigning to a name inside a function makes it
  local to that function; `global name` and `nonlocal name` rebind outer variables instead.
- Functions are values: pass them, store them, return them. Closures capture variables by reference, so a lambda
  created in a loop sees the loop variable's final value unless it is bound as a default (`lambda i=i: i`).
- `lambda x: x * 2` is a one-expression function. Use `def` for anything longer.
- Generic code needs no declarations; `TypeVar` and `typing.Generic` exist for annotations: `T = TypeVar("T")`.
- Generators: a function containing `yield` returns an iterator; `yield from it` delegates.
- Decorators: `@functools.cache` memoizes a function, `@functools.lru_cache(maxsize=None)` too.
- Recursion is limited to about 1000 nested calls by default (`sys.setrecursionlimit` raises it; deep recursion can
  still crash the interpreter). There is no tail-call optimization.

## 5. Expressions and statements

- Conditionals: `if cond:` / `elif cond:` / `else:`; the expression form is `a if cond else b`.
- `match` (structural pattern matching):
  ```
  match shape:
      case Circle(r=r):
          return PI * r * r
      case Rect(w=w, h=h):
          return w * h
      case _:
          raise ValueError(shape)
  ```
  Patterns are literals, `_`, capture names, `Class(pos, key=p)` (positional patterns use `__match_args__`, which
  dataclasses define), sequences `[a, b]`, `[first, *rest]`, mappings `{"k": v, **rest}`, alternatives `p | q`,
  `p as name`, and guards `case n if n > 0:`. A dotted name such as `Color.RED` is a value pattern; a bare name always
  captures. `match` is not exhaustive: when no case matches, nothing happens.
- Loops: `for x in xs:`, `for i in range(n):`, `for i, x in enumerate(xs):`, `for a, b in zip(xs, ys):`,
  `for k, v in d.items():`, `while cond:`, with `break` and `continue`. A loop's `else:` runs when it ends without
  `break`.
- Assignment: `x = e`, augmented `x += e` (also `-= *= /= //= %= **=`), unpacking `a, b = b, a`,
  `first, *rest = xs`, item and attribute targets `xs[i] = e`, `d[k] = e`, `obj.field = e`, chained `a = b = 0`, and
  the walrus `if (m := pattern.match(s)) is not None:`. `del xs[i]`, `del d[k]` remove items.
- `return e` exits a function; `pass` is an empty statement.
- Calls: `f(a, b)`, `f(a, key=1)`, `f(*args, **kwargs)`. Methods: `obj.method(a)` passes `obj` as `self`.
- Indexing and slicing: `xs[i]`, `xs[-1]` (from the end), `xs[a:b]`, `xs[::-1]`, `s[1:]`. An index out of range
  raises `IndexError`; slices clamp instead. `d[k]` raises `KeyError` when `k` is missing; `d.get(k, default)` does
  not.
- Comprehensions: `[f(x) for x in xs if p(x)]`, `{k: v for k, v in pairs}`, `{x for x in xs}`, and generator
  expressions `(x * x for x in xs)`, which can be passed directly: `sum(x * x for x in xs)`.
- Context managers: `with open(path) as f:` closes the file at the end of the block.
- Strings concatenate with `+` and repeat with `*`; `"".join(parts)` builds a string from many pieces in linear time.

Operator precedence, from highest to lowest:

| Level | Operators |
|---|---|
| 1 | call `f()`, attribute `.x`, subscription `[i]`, slicing `[a:b]` |
| 2 | `**` (right-associative) |
| 3 | unary `+x`, `-x`, `~x` |
| 4 | `*` `@` `/` `//` `%` |
| 5 | `+` `-` |
| 6 | `<<` `>>` |
| 7 | `&` |
| 8 | `^` |
| 9 | `\|` |
| 10 | comparisons `in`, `not in`, `is`, `is not`, `<`, `<=`, `>`, `>=`, `!=`, `==` |
| 11 | `not` |
| 12 | `and` |
| 13 | `or` |
| 14 | `a if c else b` |
| 15 | `lambda` |
| 16 | `:=` |

Comparisons chain: `a < b < c` means `a < b and b < c`. `and` and `or` short-circuit and return one of their operands:
`name or "anonymous"`. `/` always returns a `float`; `//` floors (`-7 // 2 == -4`) and `%` takes the sign of the
divisor (`-7 % 2 == 1`). Use `int(a / b)` or `math.trunc` to truncate toward zero. `divmod(a, b)` returns both.

## 6. Errors

- Errors are exceptions. `raise ValueError("bad input")` raises one; `try:` / `except ValueError as e:` /
  `except (KeyError, IndexError):` / `else:` / `finally:` handle them. A bare `except:` also catches
  `KeyboardInterrupt` and `SystemExit`; catch `Exception` instead.
- Define your own: `class ParseError(Exception): pass`, or with fields:
  ```
  class BadDuration(Exception):
      def __init__(self, line: int, text: str):
          super().__init__(f"line {line}: bad duration {text!r}")
          self.line = line
          self.text = text
  ```
- `raise NewError(...) from err` chains the cause. `raise` alone re-raises inside `except`.
- Built-in exceptions that programs raise or catch most: `ValueError`, `TypeError`, `KeyError`, `IndexError`,
  `ZeroDivisionError`, `RuntimeError`, `NotImplementedError`, `AssertionError`, `RecursionError`, `StopIteration`,
  `FileNotFoundError`, `PermissionError`, `OSError`.
- An uncaught exception ends the program with a traceback on stderr, listing the call sites outermost first and the
  failing line last, and exit status 1.
- Returning `None` (or a sentinel) for "not found" is common for lookups; exceptions are common for invalid input.

## 7. Input and output

```
import sys

def main() -> None:
    for line in sys.stdin:
        print(line.rstrip("\n").upper())

if __name__ == "__main__":
    main()
```

- `print(*values, sep=" ", end="\n", file=sys.stdout)` writes text; `input()` reads one line without its newline and
  raises `EOFError` at end of input; `sys.stdin.read()` reads everything.
- Files: `open(path, encoding="utf-8")` for reading, `open(path, "w", encoding="utf-8")` for writing, inside `with`.
  `pathlib.Path(path).read_text()` and `.write_text(text)` are shorter. Paths are relative to the working directory.
- `sys.argv` holds the command line; `sys.exit(code)` ends the program; `os.environ.get("NAME")` reads the environment.
- `time.time()`, `time.monotonic()`, `random.randint(a, b)`, `random.choice(xs)` cover time and randomness.

## 8. Assertions and tests

- `assert cond, "message"` raises `AssertionError` when `cond` is false (and is skipped under `python -O`).
- pytest discovers files `test_*.py` and functions `test_*`; a test passes when it returns without raising:
  ```
  from billing import Item, total

  def test_total_multiplies_price_by_qty():
      assert total([Item("pen", 2, 3)]) == 6

  def test_rejects_empty():
      with pytest.raises(ValueError):
          total([])
  ```
  pytest rewrites `assert` so a failed comparison shows both sides. `pytest.mark.parametrize` runs one test over
  several inputs; `tmp_path` is a fixture with a fresh directory.

## 9. Standard library

Built-in functions (always available):

| Group | Functions |
|---|---|
| Sequences | `len`, `sorted(xs, key=f, reverse=False)` (stable), `reversed`, `enumerate(xs, start=0)`, `zip(*its, strict=False)`, `range(start, stop, step)`, `min`, `max` (with `key=` and `default=`), `sum(xs, start=0)`, `any`, `all`, `map`, `filter`, `iter`, `next(it, default)` |
| Numbers | `abs`, `round(x, ndigits)` (half to even), `divmod`, `pow(base, exp, mod)`, `int`, `float`, `bool`, `hex`, `bin` |
| Text | `str`, `repr`, `chr`, `ord`, `format(value, spec)` |
| Objects | `isinstance(x, T)`, `type`, `id`, `hash`, `getattr`, `setattr`, `hasattr`, `vars`, `dir` |

`str` methods: `split(sep=None, maxsplit=-1)` (no argument splits on runs of whitespace), `rsplit`, `splitlines`,
`join`, `strip`, `lstrip`, `rstrip` (all take an optional set of characters), `lower`, `upper`, `title`,
`startswith`, `endswith` (accept a tuple), `find` (`-1` when absent), `index` (raises), `count`, `replace`,
`partition`, `isdigit`, `isalpha`, `isalnum`, `isspace`, `isidentifier`, `zfill`, `ljust`, `rjust`, `center`,
`encode`. `s[i]` is a one-character string; `in` tests substrings.

`list` methods: `append`, `extend`, `insert(i, x)`, `pop(i=-1)`, `remove(x)`, `index(x)` (raises `ValueError`),
`count`, `sort(key=f, reverse=False)` (in place, returns `None`), `reverse`, `copy`, `clear`. `+` concatenates,
`*` repeats, `in` tests membership.

`dict` methods: `get(k, default=None)`, `setdefault(k, default)`, `pop(k, default)`, `keys`, `values`, `items`,
`update`, `copy`, `clear`; `k in d` tests keys; `d1 | d2` merges.

`set` methods: `add`, `discard`, `remove`, `pop`, `union` / `|`, `intersection` / `&`, `difference` / `-`,
`symmetric_difference` / `^`, `issubset` / `<=`.

Modules:

| Module | Commonly used |
|---|---|
| `collections` | `Counter` (`most_common(n)`, `+`, `update`), `defaultdict(list)`, `deque` (`appendleft`, `popleft`, `rotate`), `OrderedDict`, `namedtuple`, `ChainMap` |
| `itertools` | `chain`, `groupby` (groups consecutive equal keys; sort first), `accumulate`, `product`, `permutations`, `combinations`, `islice`, `count`, `cycle`, `pairwise`, `zip_longest`, `takewhile`, `dropwhile` |
| `functools` | `reduce`, `cache`, `lru_cache`, `partial`, `cmp_to_key`, `total_ordering` |
| `heapq` | `heappush`, `heappop`, `heapify`, `nsmallest`, `nlargest` (min-heap on lists) |
| `bisect` | `bisect_left`, `bisect_right`, `insort` |
| `math` | `sqrt`, `floor`, `ceil`, `trunc`, `isclose`, `inf`, `nan`, `isnan`, `pi`, `gcd`, `lcm`, `prod`, `fsum`, `log`, `exp` |
| `re` | `match` (at the start), `fullmatch`, `search`, `findall`, `finditer`, `sub`, `split`, `compile`; match objects have `group`, `groups`, `start`, `end`, `span` |
| `string` | `ascii_letters`, `digits`, `whitespace`, `punctuation` |
| `json` | `loads`, `dumps(indent=2, sort_keys=True)`, `load`, `dump` |
| `csv` | `reader`, `writer`, `DictReader`, `DictWriter` (work on any iterable of lines, e.g. `io.StringIO(text)`) |
| `dataclasses` | `dataclass`, `field`, `replace(obj, **changes)`, `asdict`, `astuple`, `fields` |
| `enum` | `Enum`, `IntEnum`, `auto` |
| `typing` | `Optional`, `Union`, `Callable`, `TypeVar`, `Generic`, `NamedTuple`, `Protocol`, `Literal`, `Iterator` |
| `decimal`, `fractions` | `Decimal("1.10")` exact decimal arithmetic with `quantize`; `Fraction(1, 3)` |
| `datetime` | `date`, `datetime`, `timedelta`, `date.fromisoformat`, `strftime`, `strptime` |
| `copy` | `copy`, `deepcopy` |
| `io` | `StringIO` |
| `pathlib`, `os`, `sys` | `Path`, `os.environ`, `os.path.join`, `sys.argv`, `sys.stdin`, `sys.exit` |

Semantics worth knowing:

- `int` has no overflow. `float` follows IEEE 754 but `1 / 0` and `1.0 / 0` raise `ZeroDivisionError`;
  `float("inf")` and `math.inf` exist. `round(2.5) == 2` (banker's rounding); `round(-0.5) == 0`.
- `str.split(",")` on an empty string returns `[""]`; `"".split()` returns `[]`.
- `sorted` and `list.sort` compare items with `<`; give `key=` for records, e.g. `key=lambda t: (-t.seconds, t.name)`
  to sort by one field descending and another ascending.
- `str(x)` and f-strings show `True`, `None`, `[1, 2]`, `{'a': 1}`, `3.0`; dataclasses print as
  `Item(name='pen', price=2, qty=3)`.
- `dict` keeps insertion order; `sorted(d)` or `sorted(d.items())` gives key order.
- `int(s)` accepts surrounding whitespace, a sign and underscores between digits (`int(" -1_000 ") == -1000`);
  `"²".isdigit()` is true, so test `c in "0123456789"` or `c.isascii() and c.isdigit()` for ASCII digits.

## 10. Tooling

| Command | Meaning |
|---|---|
| `python file.py` | Run a script |
| `python -m module` | Run a module as a script |
| `python -m py_compile file.py` | Check the syntax only (names and types are not checked) |
| `python -m pytest -q` | Run tests |
| `python -m pdb file.py` | Debug |

Exit status: `0` on success, `1` for an uncaught exception, the value passed to `sys.exit` otherwise, `2` for a
command-line usage error.

`py_compile` reports the first syntax error as `File "a.py", line 3` followed by the line, a caret and a message such
as `SyntaxError: invalid syntax` or `IndentationError: expected an indented block`. A misspelled name or a wrong
argument count only shows when the line runs, as `NameError` or `TypeError`.

pytest prints one character per test (`.` passed, `F` failed, `E` error), then for each failure the test's source with
the failing line marked `>`, the values of both sides of a failed comparison (`assert 5 == 6`), the exception, and a
summary line such as `1 failed, 3 passed in 0.12s`. `--tb=short` shortens the tracebacks; `-x` stops at the first
failure; `-k name` selects tests.

A traceback looks like:

```
Traceback (most recent call last):
  File "billing.py", line 12, in total
    return items[3].price
IndexError: list index out of range
```

Tracebacks list call sites from outermost to innermost; the last line names the exception and its message.

Style (PEP 8): 4-space indentation, lines up to 79 characters (99 is common), two blank lines between top-level
definitions, `snake_case` names, imports at the top grouped as standard library, third-party, local.

## 11. Grammar summary

```
file        = { statement }
statement   = simple { ";" simple } NEWLINE | compound
simple      = expression | assignment | "pass" | "break" | "continue" | "return" [ expressions ]
            | "raise" [ expression [ "from" expression ] ] | "assert" expression [ "," expression ]
            | "import" dotted [ "as" NAME ] | "from" dotted "import" names | "global" names
            | "nonlocal" names | "del" targets
assignment  = targets "=" expressions | target augop expression | target ":" type [ "=" expression ]
compound    = if_stmt | while_stmt | for_stmt | try_stmt | with_stmt | match_stmt | funcdef | classdef
if_stmt     = "if" expression ":" block { "elif" expression ":" block } [ "else" ":" block ]
while_stmt  = "while" expression ":" block [ "else" ":" block ]
for_stmt    = "for" targets "in" expressions ":" block [ "else" ":" block ]
try_stmt    = "try" ":" block { "except" [ expression [ "as" NAME ] ] ":" block } [ "else" ":" block ]
              [ "finally" ":" block ]
with_stmt   = "with" item { "," item } ":" block
match_stmt  = "match" expression ":" NEWLINE INDENT { "case" pattern [ "if" expression ] ":" block } DEDENT
funcdef     = { decorator } "def" NAME "(" [ params ] ")" [ "->" expression ] ":" block
classdef    = { decorator } "class" NAME [ "(" [ arguments ] ")" ] ":" block
decorator   = "@" expression NEWLINE
block       = simple_stmts | NEWLINE INDENT { statement } DEDENT
params      = param { "," param } [ "," ] (with optional "/", "*", "*args", "**kwargs")
param       = NAME [ ":" expression ] [ "=" expression ]
```

## 12. Performance

- `list.append`, `dict` and `set` insertion and lookup are amortized constant time; `list.insert(0, x)`,
  `list.pop(0)` and `x in list` are linear (use `collections.deque` or a `set`).
- Building a string with `+=` in a loop can be quadratic; collect pieces in a list and `"".join` them.
- Slicing copies: `xs[1:]` in a recursive function makes it quadratic; pass an index instead.
- Recursion is slower than a loop and limited in depth; convert deep recursion to a loop with an explicit stack.
- Function calls and attribute lookups are relatively expensive in tight loops; local variables are fastest.

## 13. Example

A complete module that uses the common idioms:

```
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    title: str
    artist: str
    seconds: int


class PlaylistError(Exception):
    pass


class MissingField(PlaylistError):
    def __init__(self, line: int):
        super().__init__(f"line {line}: expected `title - artist - m:ss`")
        self.line = line


class BadDuration(PlaylistError):
    def __init__(self, line: int, text: str):
        super().__init__(f'line {line}: bad duration "{text}"')
        self.line = line
        self.text = text


@dataclass(frozen=True)
class ArtistTime:
    artist: str
    seconds: int


def parse_duration(text: str) -> int | None:
    parts = text.split(":")
    if len(parts) != 2 or not all(p.isascii() and p.isdigit() for p in parts):
        return None
    minutes, secs = int(parts[0]), int(parts[1])
    if secs >= 60:
        return None
    return minutes * 60 + secs


def parse_line(line: str, number: int) -> Track:
    fields = [f.strip() for f in line.split(" - ")]
    if len(fields) != 3:
        raise MissingField(number)
    title, artist, time = fields
    seconds = parse_duration(time)
    if seconds is None:
        raise BadDuration(number, time)
    return Track(title, artist, seconds)


def parse_playlist(text: str) -> list[Track]:
    tracks = []
    for number, raw in enumerate(text.split("\n"), start=1):
        line = raw.strip()
        if line == "" or line.startswith("#"):
            continue
        tracks.append(parse_line(line, number))
    return tracks


def time_per_artist(tracks: list[Track]) -> list[ArtistTime]:
    totals: dict[str, int] = {}
    for t in tracks:
        totals[t.artist] = totals.get(t.artist, 0) + t.seconds
    rows = [ArtistTime(artist, seconds) for artist, seconds in totals.items()]
    return sorted(rows, key=lambda r: (-r.seconds, r.artist))


def format_duration(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


@dataclass(frozen=True)
class Node:
    left: Tree
    key: str
    right: Tree


Tree = Node | None


def insert_key(tree: Tree, key: str) -> Tree:
    if tree is None:
        return Node(None, key, None)
    if key < tree.key:
        return Node(insert_key(tree.left, key), tree.key, tree.right)
    if key > tree.key:
        return Node(tree.left, tree.key, insert_key(tree.right, key))
    return tree


def in_order(tree: Tree) -> list[str]:
    if tree is None:
        return []
    return in_order(tree.left) + [tree.key] + in_order(tree.right)


def test_parses_and_totals_a_playlist():
    text = "# road trip\nIntro - Ana - 1:05\n\nSong - Bo - 3:30\nOutro - Ana - 0:55\n"
    tracks = parse_playlist(text)
    assert len(tracks) == 3
    assert time_per_artist(tracks) == [ArtistTime("Bo", 210), ArtistTime("Ana", 120)]
    try:
        parse_playlist("A - B - 1:75")
        assert False
    except BadDuration as e:
        assert (e.line, e.text) == (1, "1:75")
    try:
        parse_playlist("A - B")
        assert False
    except MissingField as e:
        assert str(e) == "line 1: expected `title - artist - m:ss`"
    assert format_duration(65) == "1:05"
    tree = None
    for key in ["m", "c", "x", "c"]:
        tree = insert_key(tree, key)
    assert in_order(tree) == ["c", "m", "x"]
```

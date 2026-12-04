# Pysub

Pysub is Python 3.11 with extra rules. A pysub file is an ordinary Python module: everything not ruled out below
behaves exactly as in Python. Use only the standard library modules `dataclasses`, `typing`, `math`, `sys` and
`collections.abc`.

## Prelude

Every file starts with this prelude, copied verbatim (imports needed by the rest of the file may be added to it):

```python
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable, Generic, TypeVar, assert_never

T = TypeVar("T")
E = TypeVar("E")
F = TypeVar("F", bound=Callable)


def uses(*effects: str) -> Callable[[F], F]:
    def mark(function: F) -> F:
        return function
    return mark


class Mut(Generic[T]):
    pass


def unreachable(reason: str) -> None:
    raise AssertionError(reason)
```

## Types and declarations

- Every function, including nested ones, annotates every parameter and its return type (`-> None` too). Lambdas are
  allowed where the expected function type is clear. No default parameter values, `*args` or `**kwargs`.
- Value types: `int`, `float`, `bool`, `str`, `None`, `list[T]`, `dict[K, V]` (`K` is `int` or `str`), `T | None`
  for an optional value, `Callable[[A, B], R]`, and the dataclasses and unions you declare.
- A struct is a `@dataclass(frozen=True)` with annotated fields and no methods (a `Mut` state is the one non-frozen
  dataclass, see Values). Make a changed copy with
  `replace(item, qty=3)`.
- An enum is one frozen dataclass per variant plus a union alias: `Shape = Circle | Rect`. Recursive types are
  fine: `Expr = Num | Neg | Add` where `Add` has fields `left: Expr` and `right: Expr`.
- Classes exist only as these dataclasses: no methods, no inheritance, no properties. All behaviour is in free
  functions. The exceptions are exception classes (below) and the public interface of the task.
- Module-level names are functions, dataclasses, type aliases and `UPPER_CASE` constants that are never changed.
  No `global` or `nonlocal`.

## Values

- All values have value semantics. Never change a list, dict or dataclass that a parameter, a field, another
  variable or a returned value can see. A function may change a list or dict only if it created it itself and nothing
  else refers to it yet (`out = []` then `out.append(x)` is fine; `xs.append(x)` on a parameter is not). To "update"
  a parameter, build a new value: `xs + [x]`, `{**m, k: v}`, `sorted(xs)`.
- The one exception is a `mut` parameter, for state that a group of functions shares (a parser's position, an
  interpreter's environment and output). Declare the state as a plain `@dataclass` (not frozen) and annotate the
  parameter `Mut[State]`. The function may then assign the parameter's fields and change the lists and dicts they
  hold (`p.pos += 1`, `st.out.append(line)`), and its caller sees the change. Pass it on with `parse_sum(p)`; a
  caller must hold the state in a variable it created or in its own `Mut` parameter.
- Compare with `==` and `!=`; `is` is only for `is None` and `is not None`.

## Control flow and errors

- `match` over an enum lists every variant and ends with `case other: assert_never(other)`. `match` on `int`, `str`
  and `list` patterns is fine.
- Recoverable errors are exceptions: declare a class per error that subclasses `Exception` (or another
  of your error classes), `raise` it, and handle it with `try`/`except` where the caller can recover.
- Unrecoverable errors (a bug, an impossible case) abort: `unreachable("reason")` or a failed `assert`.
- No generators (`yield`), `async`, `with`, `del`, `exec`, `eval` or `import` inside functions.

## Effects

- A function that touches the outside world declares it with `@uses(...)`: `"io"` for `print`, `input` and `sys.stdin`/
  `sys.stdout`, `"fs"` for `open` and files, plus `"net"`, `"time"`, `"rand"` and `"env"`.
- A function may call only functions whose effects are all in its own `@uses` list. A function without `@uses` is
  pure. A lambda or nested function may use the effects of the function it is in.

## Contracts

- A precondition is an `assert` at the very start of the function: `assert len(items) > 0, "requires"`.
- A postcondition is an `assert` on the value just before each `return`: `assert result >= 0, "ensures"`, after
  `result = ...`.

## Public interface

The task's "Interface (Python)" section is the boundary that the hidden tests call, and it wins over the rules above:
define its exception classes, dataclasses and functions exactly as stated, with the given constructor parameters,
attributes and return or raise behaviour. Keep the boundary thin: the public function converts to and from the rules
above (for example, it translates the core's exceptions into the interface's exceptions).

## Example

```python
@dataclass(frozen=True)
class Item:
    name: str
    price: int
    qty: int


class OrderError(Exception):
    pass


class UnknownItem(OrderError):
    def __init__(self, name: str) -> None:
        super().__init__(f"unknown item {name}")
        self.name = name


class BadQty(OrderError):
    def __init__(self, qty: int) -> None:
        super().__init__(f"bad quantity {qty}")
        self.qty = qty


def line_total(prices: dict[str, int], name: str, qty: int) -> Item:
    if qty <= 0:
        raise BadQty(qty)
    price = prices.get(name)
    if price is None:
        raise UnknownItem(name)
    return Item(name, price, qty)


def total(items: list[Item]) -> int:
    assert len(items) > 0, "requires"
    result = sum(i.price * i.qty for i in items)
    assert result >= 0, "ensures"
    return result


@uses("io")
def report(items: list[Item]) -> None:
    print(f"total: {total(items)}")
```

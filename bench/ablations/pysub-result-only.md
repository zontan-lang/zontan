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


@dataclass(frozen=True)
class Ok(Generic[T]):
    value: T


@dataclass(frozen=True)
class Err(Generic[E]):
    error: E


Result = Ok[T] | Err[E]


def unreachable(reason: str) -> None:
    raise AssertionError(reason)
```

## Types and declarations

- Type annotations are optional: annotate what helps you. Lambdas are allowed. No default parameter values,
  `*args` or `**kwargs`.
- Value types: `int`, `float`, `bool`, `str`, `None`, `list[T]`, `dict[K, V]` (`K` is `int` or `str`), `T | None`
  for an optional value, `Result[T, E]`, `Callable[[A, B], R]`, and the classes and unions you declare.
- Classes are ordinary Python classes: plain or dataclass, with methods, properties and inheritance as you see
  fit. Model alternatives however you like (a class hierarchy, a tag field, or a union alias).
- Module-level names are functions, dataclasses, type aliases and `UPPER_CASE` constants that are never changed.
  No `global` or `nonlocal`.

## Values

- Lists and dicts are ordinary Python references: any function may change any list or dict it can reach, including
  parameters and fields (`xs.append(x)`, `m[k] = v`, `xs.sort()`).
- Compare with `==` and `!=`; `is` is only for `is None` and `is not None`.

## Control flow and errors

- `match`, `if`/`elif` chains and `isinstance` are all fine; they need not be exhaustive.
- Recoverable errors are values: return `Ok(value)` or `Err(error)` and branch on them with `match` or
  `isinstance`. No `raise`, `try`, `except` or `finally`, except at the public interface.
- Unrecoverable errors (a bug, an impossible case) abort: `unreachable("reason")` or a failed `assert`.
- No generators (`yield`), `async`, `with`, `del`, `exec`, `eval` or `import` inside functions.

## Public interface

The task's "Interface (Python)" section is the boundary that the hidden tests call, and it wins over the rules above:
define its exception classes, dataclasses and functions exactly as stated, with the given constructor parameters,
attributes and return or raise behaviour. Keep the boundary thin: the public function converts to and from the rules
above (for example, it raises or returns the interface's exception for an `Err` that the pure core returned).

## Example

```python
@dataclass(frozen=True)
class Item:
    name: str
    price: int
    qty: int


@dataclass(frozen=True)
class UnknownItem:
    name: str


@dataclass(frozen=True)
class BadQty:
    qty: int


OrderError = UnknownItem | BadQty


def line_total(prices: dict[str, int], name: str, qty: int) -> Result[Item, OrderError]:
    if qty <= 0:
        return Err(BadQty(qty))
    price = prices.get(name)
    if price is None:
        return Err(UnknownItem(name))
    return Ok(Item(name, price, qty))


def total(items: list[Item]) -> int:
    return sum(i.price * i.qty for i in items)


def describe(error: OrderError) -> str:
    match error:
        case UnknownItem(name):
            return f"unknown item {name}"
        case BadQty(qty):
            return f"bad quantity {qty}"
        case other:
            assert_never(other)


def report(items: list[Item]) -> None:
    print(f"total: {total(items)}")
```

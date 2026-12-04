# Build order

Read build rules and compute the order to build targets in.

## Rules text

- Split the text into lines on `"\n"`; line numbers are 1-based. Trim each line; skip empty lines and lines starting
  with `#`.
- Every other line is `target: dependency dependency ...`. Split it at its first `:`. The target is the trimmed part
  before it. The dependencies are the pieces of the part after it split on `" "`, ignoring empty pieces; a
  dependency listed twice counts once. A target may have no dependencies (`docs:`).
- A name (target or dependency) is non-empty and uses only `a-z`, `0-9`, `_` and `-`. A line without `:` or with an
  invalid name is a bad line (report its line number).
- A target declared twice is a duplicate target (report the name and the line of the second declaration).
- Stop at the first failing line. When every line is fine, check the dependencies, targets in file order and each
  target's dependencies in listed order: a dependency that is not a declared target is an unknown dependency (report
  the target and the dependency).

## `build_order`

Build one target at a time: at each step, pick the alphabetically smallest target that is not built yet and whose
dependencies are all built. When targets remain but none can be picked, fail with a cycle, reporting the names of all
targets not built, sorted alphabetically. Empty rules give an empty order.

## `affected`

When the targets in `changed` change, return those targets plus every target that depends on one of them directly or
through other targets, in build order. First compute the build order (its errors are reported first), then a name in
`changed` that is not a target is an unknown target (report the first such name in list order).

## Interface (Zontan)

Module `build`:

```
pub enum BuildError {
    BadLine(Int),
    DuplicateTarget { name: Str, line: Int },
    UnknownDependency { target: Str, dependency: Str },
    Cycle(List[Str]),
    UnknownTarget(Str),
}

pub fn build_order(text: Str) -> Result[List[Str], BuildError]
pub fn affected(text: Str, changed: List[Str]) -> Result[List[Str], BuildError]
```

## Interface (Python)

File `solution.py`:

```python
class BuildError(Exception): ...

class BadLine(BuildError):
    def __init__(self, line: int): ...  # same-named attribute

class DuplicateTarget(BuildError):
    def __init__(self, name: str, line: int): ...  # same-named attributes

class UnknownDependency(BuildError):
    def __init__(self, target: str, dependency: str): ...  # same-named attributes

class Cycle(BuildError):
    def __init__(self, names: list[str]): ...  # same-named attribute

class UnknownTarget(BuildError):
    def __init__(self, name: str): ...  # same-named attribute

def build_order(text: str) -> list[str]: ...  # raises BuildError
def affected(text: str, changed: list[str]) -> list[str]: ...  # raises BuildError
```

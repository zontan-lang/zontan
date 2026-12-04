# Shapes

Compute areas of geometric shapes.

- `Circle` holds a radius. `Rect` holds a width and a height. `Triangle` holds three side lengths: use Heron's formula.
- `total_area` is the sum of all areas, and `0.0` for an empty list.
- `largest` returns the shape with the greatest area, choosing the first one when areas tie, and nothing for an empty
  list.

## Interface (Zontan)

Module `shapes`:

```
pub enum Shape {
    Circle(Float),
    Rect { w: Float, h: Float },
    Triangle { a: Float, b: Float, c: Float },
}

pub fn area(shape: Shape) -> Float
pub fn total_area(shapes: List[Shape]) -> Float
pub fn largest(shapes: List[Shape]) -> Option[Shape]
```

## Interface (Python)

File `solution.py`:

```python
@dataclass(frozen=True)
class Circle:
    r: float

@dataclass(frozen=True)
class Rect:
    w: float
    h: float

@dataclass(frozen=True)
class Triangle:
    a: float
    b: float
    c: float

Shape = Union[Circle, Rect, Triangle]

def area(shape: Shape) -> float: ...
def total_area(shapes: list[Shape]) -> float: ...
def largest(shapes: list[Shape]) -> Optional[Shape]: ...
```

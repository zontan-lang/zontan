import math
from dataclasses import dataclass
from typing import Optional, Union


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


def area(shape: Shape) -> float:
    if isinstance(shape, Circle):
        return math.pi * shape.r * shape.r
    if isinstance(shape, Rect):
        return shape.w * shape.h
    s = (shape.a + shape.b + shape.c) / 2
    return math.sqrt(s * (s - shape.a) * (s - shape.b) * (s - shape.c))


def total_area(shapes: list) -> float:
    return sum((area(shape) for shape in shapes), 0.0)


def largest(shapes: list) -> Optional[Shape]:
    return max(shapes, key=area, default=None)

import math

from solution import Circle, Rect, Triangle, area, largest, total_area


def close(actual, expected):
    return math.isclose(actual, expected, abs_tol=1e-9)


def test_circle_area():
    assert close(area(Circle(1.0)), math.pi)
    assert close(area(Circle(0.0)), 0.0)


def test_rect_area():
    assert close(area(Rect(2.0, 3.5)), 7.0)


def test_triangle_area_uses_heron():
    assert close(area(Triangle(3.0, 4.0, 5.0)), 6.0)


def test_total_area():
    assert close(total_area([]), 0.0)
    assert close(total_area([Rect(1.0, 2.0), Triangle(3.0, 4.0, 5.0)]), 8.0)


def test_largest():
    assert largest([]) is None
    assert largest([Rect(1.0, 1.0), Circle(1.0), Rect(2.0, 1.0)]) == Circle(1.0)


def test_largest_keeps_first_on_tie():
    assert largest([Rect(1.0, 4.0), Rect(2.0, 2.0)]) == Rect(1.0, 4.0)

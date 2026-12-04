from typing import List


def truth(value: int) -> int:
    return 1 if value != 0 else 0



def divide(op: str, a: int, b: int) -> int:
    quotient = abs(a) // abs(b)
    if (a < 0) != (b < 0):
        quotient = -quotient
    return quotient if op == "/" else a - b * quotient



def apply_binary(op: str, a: int, b: int) -> int:
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op in ("/", "%"):
        return divide(op, a, b)
    if op == "==":
        return truth(a == b)
    if op == "!=":
        return truth(a != b)
    if op == "<":
        return truth(a < b)
    if op == "<=":
        return truth(a <= b)
    if op == ">":
        return truth(a > b)
    if op == ">=":
        return truth(a >= b)
    if op == "&&":
        return truth(a != 0 and b != 0)
    return truth(a != 0 or b != 0)



def apply_unary(op: str, value: int) -> int:
    return -value if op == "-" else truth(value == 0)



def apply_builtin(name: str, args: List[int]) -> int:
    if name == "min":
        return min(args)
    if name == "max":
        return max(args)
    return abs(args[0])


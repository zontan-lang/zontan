import sys

sys.setrecursionlimit(10000)

MODULUS = 1000003


def rem(a, m):
    r = abs(a) % m
    return -r if a < 0 else r


class Rng:
    def __init__(self):
        self.state = 42

    def next(self, bound):
        self.state = (self.state * 1103515245 + 12345) % 2147483648
        return (self.state // 65536) % bound


def build(depth, rng):
    if depth == 0:
        return ("num", rng.next(100)) if rng.next(2) == 0 else ("var", rng.next(3))
    op = rng.next(6)
    if op == 0:
        return ("add", build(depth - 1, rng), build(depth - 1, rng))
    if op == 1:
        return ("sub", build(depth - 1, rng), build(depth - 1, rng))
    if op == 2:
        return ("mul", build(depth - 1, rng), build(depth - 1, rng))
    if op == 3:
        return ("neg", build(depth - 1, rng))
    if op == 4:
        return ("cond", build(depth - 1, rng), build(depth - 1, rng), build(depth - 1, rng))
    return ("num", rng.next(100))


def evaluate(e, env):
    tag = e[0]
    if tag == "num":
        return e[1]
    if tag == "var":
        return env[e[1]]
    if tag == "add":
        return rem(evaluate(e[1], env) + evaluate(e[2], env), MODULUS)
    if tag == "sub":
        return rem(evaluate(e[1], env) - evaluate(e[2], env), MODULUS)
    if tag == "mul":
        return rem(evaluate(e[1], env) * evaluate(e[2], env), MODULUS)
    if tag == "neg":
        return -evaluate(e[1], env)
    return evaluate(e[2], env) if evaluate(e[1], env) > 0 else evaluate(e[3], env)


def simplify(e):
    tag = e[0]
    if tag in ("add", "mul"):
        left, right = simplify(e[1]), simplify(e[2])
        unit = 0 if tag == "add" else 1
        if left[0] == "num" and left[1] == unit:
            return right
        if left[0] == "num" and right[0] == "num":
            value = left[1] + right[1] if tag == "add" else left[1] * right[1]
            return ("num", rem(value, MODULUS))
        return (tag, left, right)
    if tag == "sub":
        return ("sub", simplify(e[1]), simplify(e[2]))
    if tag == "neg":
        inner = simplify(e[1])
        return ("num", -inner[1]) if inner[0] == "num" else ("neg", inner)
    if tag == "cond":
        return ("cond", simplify(e[1]), simplify(e[2]), simplify(e[3]))
    return e


def size(e):
    if e[0] in ("num", "var"):
        return 1
    return 1 + sum(size(child) for child in e[1:])


def main():
    trees = int(sys.stdin.readline())
    rng = Rng()
    total = 0
    nodes = 0
    for k in range(trees):
        tree = simplify(build(10, rng))
        nodes += size(tree)
        for x in range(20):
            total = rem(total + evaluate(tree, [x, x * 7 - 50, k % 13]), MODULUS)
    print("%d %d" % (nodes, total))


main()

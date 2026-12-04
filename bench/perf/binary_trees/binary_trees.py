import sys

sys.setrecursionlimit(10000)


def make(depth):
    if depth == 0:
        return (None, None)
    return (make(depth - 1), make(depth - 1))


def count(tree):
    if tree is None:
        return 0
    return 1 + count(tree[0]) + count(tree[1])


def main():
    max_depth = max(6, int(sys.stdin.readline()))
    print("stretch %d %d" % (max_depth + 1, count(make(max_depth + 1))))
    long_lived = make(max_depth)
    for depth in range(4, max_depth + 1, 2):
        iterations = 2 ** (max_depth - depth + 4)
        total = 0
        for _ in range(iterations):
            total += count(make(depth))
        print("%d trees of depth %d: %d" % (iterations, depth, total))
    print("long lived %d %d" % (max_depth, count(long_lived)))


main()

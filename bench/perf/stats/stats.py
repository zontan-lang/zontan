import sys

ROUNDS = 100


def numbers(n):
    state = 12345
    xs = []
    for _ in range(n):
        state = (state * 1103515245 + 12345) % 2147483648
        xs.append(state % 100000)
    return xs


def main():
    n = int(sys.stdin.readline())
    xs = numbers(n)
    fs = [x * 0.001 for x in xs]
    gs = fs[::-1]
    total = 0
    ftotal = 0.0
    for r in range(ROUNDS):
        total += sum(xs)
        total += sum(x * x for x in xs)
        total += max(xs) + r
        total += sum(1 for x in xs if x % 2 == 0)
        limit = r * 997 % 90000
        picked = [x for x in xs if x > limit]
        total += len(picked) + picked[r % len(picked)]
        dot = 0.0
        for f, g in zip(fs, gs):
            dot += f * g
        ftotal += dot
        a = r * 0.5
        zs = [f * a + g for f, g in zip(fs, gs)]
        ftotal += zs[r % len(zs)]
        scaled = [f * a + 1.0 for f in fs]
        ftotal += scaled[(r * 7) % len(scaled)]
    print(total, repr(ftotal))


main()

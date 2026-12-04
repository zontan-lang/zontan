import sys

ACCOUNTS = 20000


class Rng:
    def __init__(self, state):
        self.state = state

    def next(self, bound):
        self.state = (self.state * 1103515245 + 12345) % 2147483648
        return (self.state // 65536) % bound


def generate(count):
    rng = Rng(3)
    txns = []
    for _ in range(count):
        kind = rng.next(3)
        source = "acct-%d" % rng.next(ACCOUNTS)
        target = "acct-%d" % rng.next(ACCOUNTS)
        amount = 1 + rng.next(500)
        txns.append((source, target, kind, amount))
    return txns


def main():
    n = int(sys.stdin.readline())
    txns = generate(n)
    accounts = {}
    rejected = 0
    for source, target, kind, amount in txns:
        if kind == 0:
            a = accounts.setdefault(source, [0, 0, 0, 0])
            a[0] += amount
            a[1] += 1
            continue
        a = accounts.get(source)
        if a is None or a[0] < amount:
            rejected += 1
            continue
        a[0] -= amount
        if kind == 1:
            a[2] += 1
            continue
        a[3] += 1
        accounts.setdefault(target, [0, 0, 0, 0])[0] += amount
    rows = [(name, a[0], a[1] + a[2] + a[3]) for name, a in accounts.items()]
    active = sorted((r for r in rows if r[2] >= 40), key=lambda r: (-r[1], r[0]))
    total = sum(r[1] for r in rows)
    busiest = max((r[2] for r in rows), default=0)
    requested = sum(t[3] for t in txns if t[2] == 1)
    top = ",".join("%s=%d" % (r[0], r[1]) for r in active[:3])
    print(len(accounts), rejected, total, requested, len(active), busiest, top)


main()

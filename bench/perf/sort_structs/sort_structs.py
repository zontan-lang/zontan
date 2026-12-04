import sys


class Rng:
    def __init__(self):
        self.state = 11

    def next(self, bound):
        self.state = (self.state * 1103515245 + 12345) % 2147483648
        return (self.state // 65536) % bound


def people(count):
    rng = Rng()
    result = []
    for _ in range(count):
        name = "p%d" % rng.next(5000)
        age = 18 + rng.next(60)
        result.append((name, age, rng.next(1000)))
    return result


def checksum(xs):
    acc = 0
    for i, x in enumerate(xs):
        acc = (acc + (i + 1) * x) % 1000000007
    return acc


def main():
    n = int(sys.stdin.readline())
    everyone = people(n)
    ranked = sorted(everyone, key=lambda p: (p[1], -p[2]))
    by_name = sorted(everyone, key=lambda p: (p[0], p[1]))
    adults = [p for p in ranked if 30 <= p[1] < 65]
    bonus = [p[2] * 2 + p[1] for p in adults]
    top = [len(p[0]) for p in by_name if p[2] > 900]
    print("%d %d %d" % (len(adults), checksum(bonus), checksum([p[2] for p in ranked])))
    print("%d %d %s %s" % (len(top), checksum(top), by_name[0][0], by_name[n - 1][0]))


main()

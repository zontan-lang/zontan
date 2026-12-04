import sys

SERVICES = 50


class Rng:
    def __init__(self):
        self.state = 7

    def next(self, bound):
        self.state = (self.state * 1103515245 + 12345) % 2147483648
        return (self.state // 65536) % bound


def generate(count):
    rng = Rng()
    lines = []
    for _ in range(count):
        service = "svc-%d" % rng.next(SERVICES)
        level = "ERROR" if rng.next(10) == 0 else "INFO"
        millis = 1 + rng.next(1000)
        lines.append("%s %s %d" % (service, level, millis))
    return lines


def main():
    n = int(sys.stdin.readline())
    groups = {}
    for line in generate(n):
        service, level, millis = line.split(" ")
        stats = groups.setdefault(service, [[], 0])
        stats[0].append(int(millis))
        if level == "ERROR":
            stats[1] += 1
    checksum = 0
    for name in sorted(groups):
        millis, errors = groups[name]
        ordered = sorted(millis)
        count = len(ordered)
        p50 = ordered[count // 2]
        p95 = ordered[min(count - 1, count * 95 // 100)]
        checksum += p50 * 7 + p95 * 3 + errors
        if name in ("svc-0", "svc-49"):
            print(name, count, errors, p50, p95)
    print(len(groups), checksum)


main()

import sys

MODULUS = 1000000007
LETTERS = "abcdefghijklmnopqrstuvwxyz"
CATEGORIES = ["tools", "garden", "kitchen", "toys", "books", "audio", "office", "sports"]


class Rng:
    def __init__(self, state):
        self.state = state

    def next(self, bound):
        self.state = (self.state * 1103515245 + 12345) % 2147483648
        return (self.state // 65536) % bound


def word(k):
    text = ""
    while True:
        text += LETTERS[k % 26]
        k //= 26
        if k == 0:
            return text


def generate(count):
    rng = Rng(5)
    items = []
    for _ in range(count):
        name = word(rng.next(50000))
        category = CATEGORIES[rng.next(len(CATEGORIES))]
        qty = 1 + rng.next(1000)
        cents = 100 + rng.next(100000)
        items.append((name, category, qty, cents))
    return items


def money(cents):
    return "%d.%02d" % (cents // 100, cents % 100)


def format_line(item):
    name, category, qty, cents = item
    return "%-6s %-8s%6d%10s%12s %r" % (name, category, qty, money(cents), money(qty * cents), qty / 8.0)


def parse_csv(csv):
    totals = {}
    for line in csv.split("\n"):
        fields = line.split(",")
        if len(fields) != 4:
            raise ValueError("bad line: " + line)
        qty, cents = int(fields[2]), int(fields[3])
        t = totals.setdefault(fields[1], [0, 0, 0])
        t[0] += 1
        t[1] += qty
        t[2] += qty * cents
    return totals


def main():
    n = int(sys.stdin.readline())
    items = generate(n)
    lines = [format_line(item) for item in items]
    text = "\n".join(lines)
    checksum = 0
    for line in lines:
        checksum = (checksum * 31 + len(line)) % MODULUS
    totals = parse_csv("\n".join("%s,%s,%d,%d" % item for item in items))
    summary = " ".join("%s:%d:%d:%s" % (k, t[0], t[1], money(t[2])) for k, t in sorted(totals.items()))
    print(len(text.encode()), checksum, lines[0])
    print(summary)


main()

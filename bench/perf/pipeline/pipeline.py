import sys

REGIONS = 8


class Rng:
    def __init__(self, state):
        self.state = state

    def next(self, bound):
        self.state = (self.state * 1103515245 + 12345) % 2147483648
        return (self.state // 65536) % bound


def generate(count):
    rng = Rng(7)
    orders = []
    for order_id in range(count):
        region = rng.next(REGIONS)
        status = rng.next(3)
        qty = 1 + rng.next(100)
        price = 1 + rng.next(10000)
        orders.append((order_id, region, status, qty, price))
    return orders


def main():
    n = int(sys.stdin.readline())
    orders = generate(n)
    revenue = sum(o[3] * o[4] for o in orders if o[2] == 1)
    by_region = [sum(o[3] for o in orders if o[1] == r) for r in range(REGIONS)]
    bulk = sum(1 for o in orders if o[3] >= 50 and o[4] >= 5000)
    peak = max((p for p in (o[4] * 9 // 10 for o in orders) if p % 7 == 3), default=0)
    dollars = sum(x for x in (o[4] / 100.0 for o in orders) if x > 50.0)
    last = max((o[0] for o in orders if o[2] == 2), default=0)
    print(revenue, bulk, peak, repr(dollars), last, ",".join(str(q) for q in by_region))


main()

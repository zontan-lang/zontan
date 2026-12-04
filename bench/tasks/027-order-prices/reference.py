import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

LINE = re.compile(r"^([A-Za-z0-9_-]+) ([0-9]+)$")
MAX_QTY = 1_000_000


def fail(message, code=1):
    print(message, file=sys.stderr)
    sys.exit(code)


def read_orders(directory):
    totals = {}
    for path in sorted(directory.iterdir(), key=lambda p: p.name.encode()):
        if not path.name.endswith(".txt") or not path.is_file():
            continue
        for number, line in enumerate(path.read_text().split("\n"), 1):
            if line == "":
                continue
            found = LINE.match(line)
            if not found or not 1 <= int(found.group(2)) <= MAX_QTY:
                fail(f"error: {path.name}:{number}: malformed line")
            totals[found.group(1)] = totals.get(found.group(1), 0) + int(found.group(2))
    return totals


def price(base, sku):
    try:
        with urllib.request.urlopen(f"{base}/price/{sku}") as response:
            body = response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        fail(f"error: GET /price/{sku}: status {error.code}")
    except (urllib.error.URLError, OSError) as error:
        fail(f"error: GET /price/{sku}: {error}")
    try:
        cents = json.loads(body)["cents"]
    except (ValueError, KeyError, TypeError):
        fail(f"error: GET /price/{sku}: bad body")
    if type(cents) is not int:
        fail(f"error: GET /price/{sku}: cents is not an integer")
    return cents


def main():
    if len(sys.argv) != 2:
        fail("usage: orders <base_url>", 2)
    directory = Path("in")
    if not directory.is_dir():
        fail("error: in is not a directory")
    totals = read_orders(directory)
    skus = sorted(totals, key=lambda s: s.encode())
    prices = {sku: price(sys.argv[1], sku) for sku in skus}
    known = [sku for sku in skus if prices[sku] is not None]
    unknown = [sku for sku in skus if prices[sku] is None]
    Path("out").mkdir(exist_ok=True)
    rows = ["sku,qty,unit_cents,total_cents"] + [f"{s},{totals[s]},{prices[s]},{totals[s] * prices[s]}" for s in known]
    Path("out/report.csv").write_text("".join(row + "\n" for row in rows))
    if unknown:
        Path("out/unknown.txt").write_text("".join(sku + "\n" for sku in unknown))
    total = sum(totals[s] * prices[s] for s in known)
    print(f"{len(skus)} skus, {len(unknown)} unknown, total {total}")
    sys.exit(3 if unknown else 0)


main()

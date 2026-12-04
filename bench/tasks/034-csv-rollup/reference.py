import csv
import re
import sys

NUMBER = re.compile(r"[0-9]+")
PRICE = re.compile(r"([0-9]+)\.([0-9]{2})")
COLUMNS = ["region", "product", "qty", "price"]


def fail(message, code=1):
    print(f"error: {message}", file=sys.stderr)
    sys.exit(code)


def read_rows(path):
    try:
        with open(path, newline="", encoding="utf-8") as handle:
            return [row for row in csv.reader(handle, strict=True) if row]
    except (OSError, UnicodeDecodeError) as error:
        fail(f"cannot read {path}: {error}")
    except csv.Error as error:
        fail(f"malformed CSV: {error}")


def money(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def sale_fields(row, positions, number):
    if len(row) != len(positions[1]):
        fail(f"record {number}: expected {len(positions[1])} fields, got {len(row)}")
    qty = row[positions[0]["qty"]]
    price = PRICE.fullmatch(row[positions[0]["price"]])
    if not NUMBER.fullmatch(qty) or not price:
        fail(f"record {number}: bad qty or price")
    return int(qty), int(price.group(1)) * 100 + int(price.group(2))


def main():
    if len(sys.argv) != 2:
        fail("usage: rollup <file>", 2)
    rows = read_rows(sys.argv[1])
    if not rows:
        fail("no records")
    header = rows[0]
    index = {}
    for position, name in enumerate(header):
        index.setdefault(name, position)
    missing = [name for name in COLUMNS if name not in index]
    if missing:
        fail(f"missing column {missing[0]}")
    groups = {}
    for number, row in enumerate(rows[1:], start=2):
        qty, price = sale_fields(row, (index, header), number)
        key = (row[index["region"]], row[index["product"]])
        orders, quantity, revenue = groups.get(key, (0, 0, 0))
        groups[key] = (orders + 1, quantity + qty, revenue + qty * price)
    ordered = sorted(groups.items(), key=lambda item: (-item[1][2], item[0][0], item[0][1]))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["region", "product", "orders", "quantity", "revenue"])
    for (region, product), (orders, quantity, revenue) in ordered:
        writer.writerow([region, product, orders, quantity, money(revenue)])


main()

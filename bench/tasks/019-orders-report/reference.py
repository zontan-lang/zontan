import json
import os
import sys


def usage():
    print("usage: orders <dir> [--top N]", file=sys.stderr)
    sys.exit(2)


def parse_arguments(arguments):
    directory = None
    top = None
    index = 0
    while index < len(arguments):
        argument = arguments[index]
        if argument == "--top":
            if top is not None or index + 1 >= len(arguments):
                usage()
            value = arguments[index + 1]
            if not (value.isascii() and value.isdigit()) or int(value) < 1:
                usage()
            top = int(value)
            index += 2
        elif argument.startswith("-"):
            usage()
        else:
            if directory is not None:
                usage()
            directory = argument
            index += 1
    if directory is None:
        usage()
    return directory, 3 if top is None else top


def is_integer(value):
    return type(value) is int


def is_name(value):
    return isinstance(value, str) and value != ""


def parse_order(path):
    try:
        with open(path, "rb") as handle:
            root = json.loads(handle.read().decode("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(root, dict) or not is_name(root.get("id")) or not is_name(root.get("customer")):
        return None
    items = root.get("items")
    if not isinstance(items, list) or not items:
        return None
    parsed = []
    for item in items:
        if not isinstance(item, dict):
            return None
        sku, qty, price = item.get("sku"), item.get("qty"), item.get("price")
        if not is_name(sku) or not is_integer(qty) or qty < 1 or not is_integer(price) or price < 0:
            return None
        parsed.append((sku, qty, price))
    return root["id"], root["customer"], parsed


def main():
    directory, top = parse_arguments(sys.argv[1:])
    if not os.path.isdir(directory):
        print(f"error: {directory}: not a directory", file=sys.stderr)
        sys.exit(1)
    names = sorted((n for n in os.listdir(directory) if n.endswith(".json")), key=os.fsencode)
    seen = set()
    invalid = []
    customers = {}
    sku_totals = {}
    orders = 0
    revenue = 0
    for name in names:
        path = os.path.join(directory, name)
        if not os.path.isfile(path):
            continue
        order = parse_order(path)
        if order is None or order[0] in seen:
            invalid.append(name)
            continue
        order_id, customer, items = order
        seen.add(order_id)
        total = sum(qty * price for _, qty, price in items)
        for sku, qty, _ in items:
            sku_totals[sku] = sku_totals.get(sku, 0) + qty
        entry = customers.setdefault(customer, {"orders": 0, "revenue": 0})
        entry["orders"] += 1
        entry["revenue"] += total
        orders += 1
        revenue += total
    ranked = sorted(sku_totals.items(), key=lambda pair: (-pair[1], os.fsencode(pair[0])))
    report = {
        "orders": orders,
        "revenue": revenue,
        "customers": customers,
        "top_skus": [{"sku": sku, "qty": qty} for sku, qty in ranked[:top]],
        "invalid": invalid,
    }
    print(json.dumps(report))
    sys.exit(1 if invalid else 0)


main()

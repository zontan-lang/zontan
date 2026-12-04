import re
import sys
from datetime import datetime

import psycopg

DIGITS = re.compile(r"[0-9]+")
RFC3339 = re.compile(r"\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(\.\d+)?([Zz]|[+-]\d{2}:\d{2})")
PRICE_UPDATE = ("update products set stock = stock - %s, last_sale = greatest(last_sale, %s::timestamptz) "
                "where sku = %s and stock >= %s returning price::text")
LOW_STOCK = ("select sku, name, stock::text, reorder_level::text, coalesce(to_char(last_sale at time zone 'UTC', "
             "'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"'), '') from products where stock < reorder_level "
             "and warehouse = any(%s) order by sku collate \"C\"")


class Rejected(Exception):
    pass


def fail(code, message):
    print(f"error: {message}", file=sys.stderr)
    sys.exit(code)


def parse_orders(text):
    orders = {}
    for number, raw in enumerate(text.split("\n"), 1):
        if raw == "":
            continue
        fields = raw.split(",")
        if len(fields) != 4 or not DIGITS.fullmatch(fields[0]) or not DIGITS.fullmatch(fields[2]):
            raise ValueError(f"line {number}: expected order id, sku, quantity, time")
        if int(fields[2]) < 1 or not RFC3339.fullmatch(fields[3]):
            raise ValueError(f"line {number}: quantity is at least 1 and the time is RFC 3339")
        orders.setdefault(int(fields[0]), []).append((fields[1], int(fields[2]), fields[3]))
    return orders


def money(cents):
    return f"{cents // 100}.{cents % 100:02d}"


def ship(db, order_id, lines):
    cents = 0
    with db.transaction():
        for sku, qty, sold_at in lines:
            found = db.execute(PRICE_UPDATE, (qty, sold_at, sku, qty)).fetchone()
            if found is None:
                raise Rejected()
            whole, fraction = found[0].split(".")
            cents += (int(whole) * 100 + int(fraction)) * qty
        db.execute("insert into orders (id, total, placed_at) values (%s, %s::numeric, %s::timestamptz)",
                   (order_id, money(cents), lines[0][2]))
    return cents


def csv_field(text):
    if any(c in text for c in ',"\r\n'):
        return '"' + text.replace('"', '""') + '"'
    return text


def main():
    if len(sys.argv) < 3:
        fail(2, "usage: restock <orders-file> <warehouse>...")
    import os
    url = os.environ.get("DATABASE_URL")
    if not url:
        fail(1, "DATABASE_URL is not set")
    try:
        with open(sys.argv[1], encoding="utf-8") as source:
            orders = parse_orders(source.read())
    except (OSError, ValueError) as error:
        fail(1, str(error))
    try:
        db = psycopg.connect(url, autocommit=True)
    except psycopg.Error as error:
        fail(1, str(error).strip())
    for order_id, lines in orders.items():
        try:
            print(f"order {order_id} shipped {money(ship(db, order_id, lines))}")
        except (Rejected, psycopg.errors.IntegrityError):
            print(f"order {order_id} rejected")
        except psycopg.Error as error:
            fail(1, str(error).strip())
    rows = db.execute(LOW_STOCK, (sys.argv[2:],)).fetchall()
    print()
    print("sku,name,stock,reorder_level,last_sale")
    for row in rows:
        print(",".join(csv_field(field) for field in row))


main()

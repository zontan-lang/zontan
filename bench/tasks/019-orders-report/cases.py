import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from blackbox import Case

LARGE_FILES = 20000
LARGE_CUSTOMERS = 500
LARGE_SKUS = 2000


def order(order_id, customer, items, **extra):
    body = {"id": order_id, "customer": customer,
            "items": [{"sku": sku, "qty": qty, "price": price} for sku, qty, price in items]}
    body.update(extra)
    return json.dumps(body)


def is_name(value):
    return isinstance(value, str) and value != ""


def is_integer(value):
    return type(value) is int


def valid_order(text):
    try:
        root = json.loads(text)
    except ValueError:
        return None
    if not isinstance(root, dict) or not is_name(root.get("id")) or not is_name(root.get("customer")):
        return None
    items = root.get("items")
    if not isinstance(items, list) or not items:
        return None
    for item in items:
        if not isinstance(item, dict) or not is_name(item.get("sku")):
            return None
        if not is_integer(item.get("qty")) or item["qty"] < 1:
            return None
        if not is_integer(item.get("price")) or item["price"] < 0:
            return None
    return root


def expected(files, top=3):
    names = sorted((name for name in files if name.endswith(".json") and "/" not in name), key=lambda name: name.encode())
    seen = set()
    invalid = []
    customers = {}
    skus = {}
    for name in names:
        root = valid_order(files[name])
        if root is None or root["id"] in seen:
            invalid.append(name)
            continue
        seen.add(root["id"])
        entry = customers.setdefault(root["customer"], {"orders": 0, "revenue": 0})
        entry["orders"] += 1
        for item in root["items"]:
            entry["revenue"] += item["qty"] * item["price"]
            skus[item["sku"]] = skus.get(item["sku"], 0) + item["qty"]
    ranked = sorted(skus.items(), key=lambda pair: (-pair[1], pair[0].encode()))
    return {
        "orders": sum(entry["orders"] for entry in customers.values()),
        "revenue": sum(entry["revenue"] for entry in customers.values()),
        "customers": customers,
        "top_skus": [{"sku": sku, "qty": qty} for sku, qty in ranked[:top]],
        "invalid": invalid,
    }


def report_case(name, files, args=None, top=3, dirs=()):
    prefixed = {f"orders/{file_name}": text for file_name, text in files.items()}
    result = expected(files, top)
    return Case(name, args=args or ["orders"], files=prefixed, dirs=list(dirs), stdout_json=result,
                exit_code=1 if result["invalid"] else 0)


def usage_case(name, args):
    return Case(name, args=args, dirs=["orders"], stdout="", stderr_has=["usage:"], exit_code=2)


def random_files(seed, count, customers, skus):
    rng = random.Random(seed)
    files = {}
    for index in range(count):
        file_name = f"{rng.randrange(10 ** 6):06d}-{index}.json"
        order_id = f"id-{rng.randrange(count)}"
        lines = [(f"sku-{rng.randrange(skus)}", rng.randint(1, 9), rng.randint(0, 5000))
                 for _ in range(rng.randint(1, 4))]
        text = order(order_id, f"cust-{rng.randrange(customers)}", lines)
        roll = rng.random()
        if roll < 0.06:
            text = text[: len(text) // 2]
        elif roll < 0.10:
            text = text.replace('"qty": ', '"qty": 0, "x": ', 1)
        elif roll < 0.13:
            text = text.replace('"price": ', '"price": 1.5, "x": ', 1)
        files[file_name] = text
    return files


BASIC = {
    "o-1.json": order("o-1", "alice", [("pen", 2, 150), ("ink", 1, 900)], note="ignored"),
    "o-2.json": order("o-2", "bob", [("pen", 3, 150)]),
    "o-3.json": order("o-3", "alice", [("cap", 1, 0), ("pen", 1, 150)]),
}

INVALID_VARIANTS = {
    "malformed": '{"id": "x", "customer": "c", "items": [',
    "empty file": "",
    "trailing garbage": order("x", "c", [("a", 1, 1)]) + " }",
    "top-level array": "[1, 2]",
    "top-level string": '"hello"',
    "price fraction": '{"id":"x","customer":"c","items":[{"sku":"a","qty":1,"price":2.5}]}',
    "price whole float": '{"id":"x","customer":"c","items":[{"sku":"a","qty":1,"price":2.0}]}',
    "price string": '{"id":"x","customer":"c","items":[{"sku":"a","qty":1,"price":"5"}]}',
    "price negative": '{"id":"x","customer":"c","items":[{"sku":"a","qty":1,"price":-1}]}',
    "price missing": '{"id":"x","customer":"c","items":[{"sku":"a","qty":1}]}',
    "price null": '{"id":"x","customer":"c","items":[{"sku":"a","qty":1,"price":null}]}',
    "qty zero": '{"id":"x","customer":"c","items":[{"sku":"a","qty":0,"price":1}]}',
    "qty negative": '{"id":"x","customer":"c","items":[{"sku":"a","qty":-3,"price":1}]}',
    "qty float": '{"id":"x","customer":"c","items":[{"sku":"a","qty":2.0,"price":1}]}',
    "qty exponent": '{"id":"x","customer":"c","items":[{"sku":"a","qty":1e2,"price":1}]}',
    "qty bool": '{"id":"x","customer":"c","items":[{"sku":"a","qty":true,"price":1}]}',
    "qty string": '{"id":"x","customer":"c","items":[{"sku":"a","qty":"2","price":1}]}',
    "items empty": '{"id":"x","customer":"c","items":[]}',
    "items missing": '{"id":"x","customer":"c"}',
    "items object": '{"id":"x","customer":"c","items":{"sku":"a","qty":1,"price":1}}',
    "item not object": '{"id":"x","customer":"c","items":[["a",1,1]]}',
    "one bad item": '{"id":"x","customer":"c","items":[{"sku":"a","qty":1,"price":1},{"sku":"","qty":1,"price":1}]}',
    "sku number": '{"id":"x","customer":"c","items":[{"sku":7,"qty":1,"price":1}]}',
    "id empty": '{"id":"","customer":"c","items":[{"sku":"a","qty":1,"price":1}]}',
    "id number": '{"id":5,"customer":"c","items":[{"sku":"a","qty":1,"price":1}]}',
    "id missing": '{"customer":"c","items":[{"sku":"a","qty":1,"price":1}]}',
    "customer empty": '{"id":"x","customer":"","items":[{"sku":"a","qty":1,"price":1}]}',
    "customer missing": '{"id":"x","items":[{"sku":"a","qty":1,"price":1}]}',
}


def variant_cases():
    found = []
    for label, text in INVALID_VARIANTS.items():
        files = {"a-good.json": order("good", "zed", [("a", 1, 10)]), "b-bad.json": text}
        found.append(report_case(f"invalid: {label}", files))
    return found


def usage_cases():
    return [
        usage_case("usage: no arguments", []),
        usage_case("usage: only --top", ["--top", "2"]),
        usage_case("usage: two dirs", ["orders", "orders"]),
        usage_case("usage: two dirs around --top", ["orders", "--top", "2", "other"]),
        usage_case("usage: --top without value", ["orders", "--top"]),
        usage_case("usage: --top 0", ["orders", "--top", "0"]),
        usage_case("usage: --top negative", ["orders", "--top", "-1"]),
        usage_case("usage: --top word", ["orders", "--top", "abc"]),
        usage_case("usage: --top float", ["orders", "--top", "2.5"]),
        usage_case("usage: --top empty", ["orders", "--top", ""]),
        usage_case("usage: --top value is an option", ["orders", "--top", "--top"]),
        usage_case("usage: --top twice", ["orders", "--top", "2", "--top", "3"]),
        usage_case("usage: unknown long option", ["orders", "--verbose"]),
        usage_case("usage: unknown short option", ["-x", "orders"]),
        usage_case("usage: --top=2", ["orders", "--top=2"]),
        Case("usage before missing dir", args=["no-such-dir", "--top", "0"], stdout="", stderr_has=["usage:"],
             exit_code=2),
    ]


def many_skus_files():
    items = [("kiwi", 5, 1), ("apple", 5, 1), ("Zebra", 5, 1), ("fig", 7, 1), ("date", 2, 1), ("plum", 5, 1)]
    return {"a.json": order("a", "c", items[:3]), "b.json": order("b", "c", items[3:])}


def cases():
    found = [
        report_case("example", BASIC),
        report_case("top before dir", BASIC, args=["--top", "1", "orders"], top=1),
        report_case("top after dir", BASIC, args=["orders", "--top", "2"], top=2),
        report_case("top larger than skus", BASIC, args=["orders", "--top", "50"], top=50),
        report_case("top exactly the skus", BASIC, args=["orders", "--top", "3"], top=3),
        report_case("ties by sku ascending, default top", many_skus_files()),
        report_case("ties by sku ascending, top 5", many_skus_files(), args=["orders", "--top", "5"], top=5),
        report_case("same sku adds up across items and orders", {
            "a.json": order("a", "c", [("x", 1, 5), ("x", 2, 5), ("y", 3, 1)]),
            "b.json": order("b", "c", [("y", 1, 1), ("z", 3, 1)]),
        }),
        report_case("empty directory", {}, dirs=["orders"]),
        report_case("only ignored entries", {"notes.txt": "hi", "README": "x", "a.JSON": BASIC["o-1.json"],
                                             "a.json.bak": BASIC["o-1.json"], "json": BASIC["o-1.json"]}),
        report_case("subdirectories are ignored", {
            "keep.json": BASIC["o-2.json"],
            "x.json/inner.json": BASIC["o-1.json"],
            "sub/deeper.json": BASIC["o-3.json"],
        }, dirs=["orders/empty.json"]),
        report_case("duplicate id: later file is invalid", {
            "a.json": order("same", "alice", [("pen", 1, 100)]),
            "b.json": order("same", "bob", [("ink", 5, 100)]),
            "c.json": order("other", "bob", [("ink", 1, 100)]),
        }),
        report_case("invalid file does not claim its id", {
            "a.json": order("same", "alice", [("pen", 0, 100)]),
            "b.json": order("same", "bob", [("ink", 1, 100)]),
        }),
        report_case("duplicate id decided by byte order of names", {
            "a.json": order("same", "alice", [("pen", 1, 100)]),
            "B.json": order("same", "bob", [("ink", 1, 100)]),
            "10.json": order("ten", "bob", [("ink", 1, 1)]),
            "9.json": order("nine", "bob", [("ink", 1, 1)]),
        }),
        report_case("invalid names are sorted", {
            "z.json": "{", "b.json": "[]", "m.json": order("m", "c", [("a", 1, 1)]), "a.json": "",
        }),
        report_case("extra fields and zero price", {
            "a.json": order("a", "alice", [("free", 4, 0)], coupon="X", total=999, tags=["a", "b"]),
            "b.json": '{"id":"b","customer":"alice","items":[{"sku":"gift","qty":1,"price":100,"color":"red"}],'
                      '"meta":{"id":"ignored","items":[]}}',
        }),
        report_case("customer names are exact and may be unicode", {
            "a.json": order("a", "Alice", [("p", 1, 10)]),
            "b.json": order("b", "alice", [("p", 1, 20)]),
            "c.json": order("c", "Zoë ☃", [("pé", 2, 30)]),
            "d.json": order("d", "Zoë ☃", [("pé", 1, 30)]),
        }),
        report_case("whitespace and escapes in JSON", {
            "a.json": ' \n{ "id" : "a\\u0062" ,\n "customer":"c" , "items" : [ { "sku":"s\\n1","qty":1,"price":5 } ] }\n',
            "b.json": order("ab", "c", [("t", 1, 1)]),
        }),
        report_case("large numbers", {
            "a.json": order("a", "c", [("s", 1000000, 4000000)]),
            "b.json": order("b", "c", [("s", 3, 7)]),
        }),
        report_case("many orders from one customer", {
            f"o{i:03d}.json": order(f"id{i}", "solo", [("s", i + 1, 2)]) for i in range(120)
        }),
        Case("missing directory", args=["no-such-dir"], stdout="", stderr_has=["error:"], exit_code=1),
        Case("path is a file", args=["orders"], files={"orders": "not a directory"}, stdout="",
             stderr_has=["error:"], exit_code=1),
        *usage_cases(),
        *variant_cases(),
    ]
    for seed, (count, customers, skus, top) in enumerate([(40, 5, 8, 3), (150, 12, 30, 7), (300, 3, 400, 20)]):
        found.append(report_case(f"random {seed}", random_files(seed, count, customers, skus),
                                 args=["--top", str(top), "orders"], top=top))
    return found


def large(workdir):
    directory = Path(workdir) / "orders"
    directory.mkdir(parents=True, exist_ok=True)
    rng = random.Random(2026)
    for index in range(LARGE_FILES):
        order_id = f"order-{index if rng.random() > 0.01 else rng.randrange(index + 1)}"
        lines = [(f"sku-{rng.randrange(LARGE_SKUS)}", rng.randint(1, 20), rng.randint(0, 20000))
                 for _ in range(rng.randint(1, 6))]
        text = order(order_id, f"customer-{rng.randrange(LARGE_CUSTOMERS)}", lines, placed="2026-01-01",
                     note="x" * rng.randint(0, 80))
        if rng.random() < 0.02:
            text = text[:-5]
        (directory / f"{index:06d}.json").write_text(text)
    return [str(directory), "--top", "10"], None

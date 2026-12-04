import json
import sys
from http.client import HTTPConnection
from urllib.parse import urlparse

MAX_ATTEMPTS = 3


class Failure(Exception):
    pass


def get(base, path):
    parts = urlparse(base)
    try:
        connection = HTTPConnection(parts.hostname, parts.port or 80, timeout=10)
        connection.request("GET", path, headers={"Connection": "close"})
        response = connection.getresponse()
        return response.status, response.read().decode("utf-8", "replace")
    except OSError as error:
        raise Failure(f"GET {path}: {error}")


def get_with_retry(base, path):
    for attempt in range(MAX_ATTEMPTS):
        status, body = get(base, path)
        if status != 503:
            return status, body
    raise Failure(f"GET {path}: unavailable after {MAX_ATTEMPTS} attempts")


def parse(body, what):
    try:
        return json.loads(body)
    except ValueError:
        raise Failure(f"{what}: bad JSON")


def integer(document, key, what):
    value = document.get(key) if isinstance(document, dict) else None
    if isinstance(value, bool) or not isinstance(value, int):
        raise Failure(f"{what}: {key} is not an integer")
    return value


def manifest(base):
    status, body = get(base, "/manifest")
    if status != 200:
        raise Failure(f"GET /manifest: status {status}")
    ids = parse(body, "manifest").get("items") if isinstance(parse(body, "manifest"), dict) else None
    if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
        raise Failure("manifest: items is not a list of strings")
    return ids


def fetch_item(base, item_id):
    path = f"/items/{item_id}"
    status, body = get_with_retry(base, path)
    if status == 404:
        return None
    if status != 200:
        raise Failure(f"GET {path}: status {status}")
    document = parse(body, path)
    return integer(document, "stock", path), integer(document, "price", path)


def run(base):
    lines, missing, total = [], [], 0
    for item_id in manifest(base):
        found = fetch_item(base, item_id)
        if found is None:
            missing.append(item_id)
            continue
        stock, price = found
        lines.append(f"{item_id} {stock} {price * stock}")
        total += price * stock
    if missing:
        lines.append("missing: " + ",".join(missing))
    lines.append(f"total: {total}")
    return lines, 3 if missing else 0


def main():
    if len(sys.argv) != 2:
        print("usage: fetch <base_url>", file=sys.stderr)
        return 2
    try:
        lines, code = run(sys.argv[1])
    except Failure as failure:
        print(f"error: {failure}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return code


sys.exit(main())

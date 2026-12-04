import hashlib
import sys
import urllib.error
import urllib.request
from pathlib import Path


def fetch(url):
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, b""


def outcome(url, wanted, directory):
    name = url.rsplit("/", 1)[-1]
    try:
        status, body = fetch(url)
    except Exception as error:
        return f"failed {name}: {error}".replace("\n", " "), False
    if status != 200:
        return f"failed {name}: status {status}", False
    if hashlib.sha256(body).hexdigest() != wanted.lower():
        return f"mismatch {name}", False
    (directory / name).write_bytes(body)
    return f"ok {name} {len(body)}", True


def main():
    if len(sys.argv) != 3:
        print("usage: getfiles <list> <dir>", file=sys.stderr)
        return 2
    try:
        lines = Path(sys.argv[1]).read_text().splitlines()
    except OSError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    all_ok = True
    for line in lines:
        if not line.strip():
            continue
        url, wanted = line.split(" ")
        text, good = outcome(url, wanted, Path(sys.argv[2]))
        print(text, flush=True)
        all_ok = all_ok and good
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())

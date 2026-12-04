import gzip
import sys
import zlib
from collections import Counter


def fail(message, code=1):
    print(f"error: {message}", file=sys.stderr)
    sys.exit(code)


def decompressed(path):
    try:
        with open(path, "rb") as handle:
            packed = handle.read()
    except OSError as error:
        fail(f"cannot read {path}: {error}")
    if not packed:
        fail(f"{path}: not valid gzip data: empty file")
    try:
        return gzip.decompress(packed)
    except (OSError, EOFError, zlib.error) as error:
        fail(f"{path}: not valid gzip data: {error}")


def main():
    if len(sys.argv) != 2:
        fail("usage: logsum <file.gz>", 2)
    data = decompressed(sys.argv[1])
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        fail("the text is not UTF-8")
    counts = Counter()
    for line in text.split("\n"):
        if line == "":
            continue
        fields = line.split(" ")
        counts[fields[1] if len(fields) > 1 and fields[1] != "" else "-"] += 1
    out = [f"lines {sum(counts.values())}", f"bytes {len(data)}"]
    for level, count in sorted(counts.items(), key=lambda item: (-item[1], item[0].encode())):
        out.append(f"{level} {count}")
    print("\n".join(out))


main()

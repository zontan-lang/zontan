import base64
import hashlib
import hmac
import os
import sys

USAGE = "usage: manifest build <dir> | manifest check <dir> <manifest_file>"
CHUNK = 1 << 20
SIGNATURE_PREFIX = "signature: "


class Usage(Exception):
    pass


class DataError(Exception):
    pass


def file_digest(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def list_files(root):
    found = []
    for directory, _, names in os.walk(root):
        for name in names:
            path = os.path.join(directory, name)
            if os.path.isfile(path) and not os.path.islink(path):
                found.append(os.path.relpath(path, root).replace(os.sep, "/"))
    return sorted(found, key=lambda p: p.encode())


def sign(key, lines):
    message = "".join(line + "\n" for line in lines).encode()
    return hmac.new(key, message, hashlib.sha256).digest()


def build(root, key):
    lines = [f"{file_digest(os.path.join(root, path))}  {path}" for path in list_files(root)]
    lines.append(SIGNATURE_PREFIX + base64.b64encode(sign(key, lines)).decode())
    return "\n".join(lines) + "\n", 0


def decode_signature(text):
    try:
        return base64.b64decode(text + "=" * (-len(text) % 4), validate=True)
    except ValueError:
        return None


def check(root, manifest_path, key):
    try:
        with open(manifest_path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise DataError(f"cannot read {manifest_path}: {error}")
    if not lines or not lines[-1].startswith(SIGNATURE_PREFIX):
        raise Usage("bad signature")
    claimed = decode_signature(lines[-1][len(SIGNATURE_PREFIX):])
    entries = lines[:-1]
    if claimed is None or not hmac.compare_digest(claimed, sign(key, entries)):
        raise Usage("bad signature")
    listed = set()
    out = []
    problems = 0
    good = 0
    for line in entries:
        digest, _, path = line.partition("  ")
        listed.add(path)
        full = os.path.join(root, path)
        if not os.path.isfile(full):
            out.append(f"MISSING {path}")
            problems += 1
        elif file_digest(full) == digest:
            out.append(f"OK {path}")
            good += 1
        else:
            out.append(f"CHANGED {path}")
            problems += 1
    for path in list_files(root):
        if path not in listed:
            out.append(f"NEW {path}")
            problems += 1
    out.append(f"{good} ok, {problems} problems")
    return "\n".join(out) + "\n", 0 if problems == 0 else 1


def main(argv):
    key = os.environ.get("MANIFEST_KEY", "").encode()
    if len(argv) == 2 and argv[0] == "build":
        command = "build"
    elif len(argv) == 3 and argv[0] == "check":
        command = "check"
    else:
        raise Usage(USAGE)
    if not key:
        raise Usage(USAGE + " (MANIFEST_KEY is not set)")
    if not os.path.isdir(argv[1]):
        raise DataError(f"{argv[1]} is not a directory")
    if command == "build":
        return build(argv[1], key)
    return check(argv[1], argv[2], key)


if __name__ == "__main__":
    try:
        text, code = main(sys.argv[1:])
    except Usage as error:
        print(error if str(error) == "bad signature" else f"{error}", file=sys.stderr)
        sys.exit(2)
    except DataError as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(2)
    sys.stdout.write(text)
    sys.exit(code)

import random
import re
import sys

NUMBER = re.compile(r"[0-9]+")


def fail(message, code):
    print(f"error: {message}", file=sys.stderr)
    sys.exit(code)


def options(rest):
    values = {}
    for at in range(0, len(rest), 2):
        name = rest[at]
        value = rest[at + 1] if at + 1 < len(rest) else ""
        if name not in ("--count", "--seed") or name in values or not NUMBER.fullmatch(value):
            fail("bad option", 2)
        values[name] = int(value)
    return values


def escaped(text):
    return "".join(c if ord(c) < 128 else f"<U+{ord(c):04X}>" for c in text)


def excerpts(line, number, word):
    at = line.find(word)
    while at >= 0:
        context = line[max(at - 20, 0):at + len(word) + 20]
        yield f"{number}:{at + 1}: {escaped(context)}"
        at = line.find(word, at + len(word))


def picked(lines, count, generator):
    kept = sorted(generator.sample(range(len(lines)), min(count, len(lines))))
    return [lines[index] for index in kept]


def main():
    argv = sys.argv[1:]
    if len(argv) < 2 or not argv[1]:
        fail("usage: excerpt <file> <word> [--count K] [--seed N]", 2)
    values = options(argv[2:])
    try:
        with open(argv[0], newline="", encoding="utf-8") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as error:
        fail(f"cannot read {argv[0]}: {error}", 1)
    found = []
    for number, line in enumerate(text.replace("\r\n", "\n").split("\n"), start=1):
        found.extend(excerpts(line, number, argv[1]))
    if "--count" in values:
        found = picked(found, values["--count"], random.Random(values.get("--seed")))
    for line in found:
        sys.stdout.write(line + "\n")


main()

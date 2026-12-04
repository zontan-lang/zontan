import re
import sys

FLAGS = {"-i", "-v", "-c", "-o", "-n"}


def fail(message):
    print(f"error: {message}", file=sys.stderr)
    sys.exit(2)


def parse(argv):
    options, template, position = set(), None, 0
    while position < len(argv) and argv[position].startswith("-"):
        argument = argv[position]
        if argument in FLAGS:
            options.add(argument)
        elif argument == "--replace":
            position += 1
            if position == len(argv):
                fail("--replace needs a template")
            template = argv[position]
        else:
            fail(f"unknown option {argument}")
        position += 1
    if position == len(argv):
        fail("usage: rgrep [options] PATTERN [file ...]")
    return options, template, argv[position], argv[position + 1:]


def expand(template, match):
    parts, position = [], 0
    while position < len(template):
        char = template[position]
        following = template[position + 1:position + 2]
        if char == "$" and following == "$":
            parts.append("$")
            position += 2
        elif char == "$" and following.isdigit() and following != "0":
            parts.append(match.group(int(following)) or "")
            position += 2
        else:
            parts.append(char)
            position += 1
    return "".join(parts)


def read_lines(path):
    try:
        if path is None:
            text = sys.stdin.buffer.read().decode("utf-8")
        else:
            with open(path, "rb") as handle:
                text = handle.read().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        fail(f"cannot read {path or 'standard input'}: {error}")
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines


def main():
    options, template, pattern, files = parse(sys.argv[1:])
    try:
        regex = re.compile(pattern, re.ASCII | (re.IGNORECASE if "-i" in options else 0))
    except re.error as error:
        fail(f"invalid pattern: {error}")
    sources = files or [None]
    texts = [read_lines(path) for path in sources]
    named = len(files) > 1
    out, selected = [], 0
    for path, lines in zip(sources, texts):
        count = 0
        for number, line in enumerate(lines, 1):
            if (regex.search(line) is None) != ("-v" in options):
                continue
            count += 1
            if "-c" in options:
                continue
            prefix = (f"{path}:" if named else "") + (f"{number}:" if "-n" in options else "")
            if "-o" in options:
                out.extend(prefix + m.group(0) for m in regex.finditer(line) if m.group(0))
            elif template is not None:
                out.append(prefix + regex.sub(lambda m: expand(template, m), line))
            else:
                out.append(prefix + line)
        selected += count
        if "-c" in options:
            out.append((f"{path}:" if named else "") + str(count))
    sys.stdout.write("".join(line + "\n" for line in out))
    sys.exit(0 if selected > 0 else 1)


main()

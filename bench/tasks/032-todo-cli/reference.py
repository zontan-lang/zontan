import sys

USAGE = "usage: todo [--file PATH] <command> [options] [arguments]\ncommands: add, list, done"
OPTIONS = {
    "": {"file": "f"},
    "add": {"file": "f", "tag": "t"},
    "list": {"file": "f", "all": "a", "limit": "n"},
    "done": {"file": "f"},
}
SWITCHES = {"all"}
ARGUMENT_COUNT = {"add": 1, "list": 0, "done": 1}


class UsageError(Exception):
    pass


def parse(argv):
    command = ""
    values = {"file": "todo.txt", "tag": [], "all": False, "limit": None}
    arguments = []
    i = 0
    only_arguments = False

    def option_named(name):
        for long_name, letter in OPTIONS[command].items():
            if name in (long_name, letter):
                return long_name
        return None

    def set_value(name, text):
        if name == "tag":
            values["tag"].append(text)
        elif name == "limit":
            try:
                number = int(text)
            except ValueError:
                raise UsageError(f"`--limit` needs an integer, got `{text}`")
            if number < 1:
                raise UsageError("`--limit` must be at least 1")
            values["limit"] = number
        else:
            values[name] = text

    while i < len(argv):
        a = argv[i]
        i += 1
        if only_arguments or a == "-" or not a.startswith("-"):
            if command == "":
                if a not in ARGUMENT_COUNT:
                    raise UsageError(f"unknown command `{a}`")
                command = a
            else:
                arguments.append(a)
            continue
        if a == "--":
            only_arguments = True
        elif a in ("-h", "--help"):
            return None
        elif a.startswith("--"):
            name, equals, text = a[2:].partition("=")
            long_name = option_named(name) if len(name) > 1 else None
            if long_name is None:
                raise UsageError(f"unknown option `--{name}`")
            if long_name in SWITCHES:
                if equals:
                    raise UsageError(f"`--{name}` takes no value")
                values[long_name] = True
            else:
                if not equals:
                    if i == len(argv):
                        raise UsageError(f"`--{name}` needs a value")
                    text = argv[i]
                    i += 1
                set_value(long_name, text)
        else:
            j = 1
            while j < len(a):
                letter = a[j]
                j += 1
                if letter == "h":
                    return None
                long_name = option_named(letter)
                if long_name is None:
                    raise UsageError(f"unknown option `-{letter}`")
                if long_name in SWITCHES:
                    values[long_name] = True
                    continue
                text = a[j:]
                if text == "":
                    if i == len(argv):
                        raise UsageError(f"`-{letter}` needs a value")
                    text = argv[i]
                    i += 1
                set_value(long_name, text)
                break
    if command == "":
        raise UsageError("missing <command>: one of add, list, done")
    if len(arguments) < ARGUMENT_COUNT[command]:
        raise UsageError("missing <text>" if command == "add" else "missing <id>")
    if len(arguments) > ARGUMENT_COUNT[command]:
        raise UsageError(f"unexpected argument `{arguments[ARGUMENT_COUNT[command]]}`")
    return command, values, arguments


def read_items(path):
    try:
        with open(path) as f:
            return f.read().splitlines()
    except FileNotFoundError:
        return []


def write_items(path, items):
    with open(path, "w") as f:
        f.write("".join(item + "\n" for item in items))


def main():
    try:
        parsed = parse(sys.argv[1:])
    except UsageError as error:
        print(f"error: {error}\n{USAGE}", file=sys.stderr)
        sys.exit(2)
    if parsed is None:
        print(USAGE)
        return
    command, values, arguments = parsed
    path = values["file"]
    items = read_items(path)
    if command == "add":
        items.append("[ ] " + arguments[0] + "".join(f" #{tag}" for tag in values["tag"]))
        write_items(path, items)
        print(f"added {len(items)}: {arguments[0]}")
    elif command == "list":
        shown = 0
        for number, item in enumerate(items, 1):
            if item.startswith("[x]") and not values["all"]:
                continue
            if values["limit"] is not None and shown == values["limit"]:
                break
            print(f"{number} {item}")
            shown += 1
    else:
        try:
            number = int(arguments[0])
        except ValueError:
            print(f"error: `<id>` needs an integer, got `{arguments[0]}`\n{USAGE}", file=sys.stderr)
            sys.exit(2)
        if number < 1 or number > len(items):
            print(f"error: no item {number}", file=sys.stderr)
            sys.exit(1)
        items[number - 1] = "[x]" + items[number - 1][3:]
        write_items(path, items)
        print(f"done {number}: {items[number - 1][4:]}")


main()

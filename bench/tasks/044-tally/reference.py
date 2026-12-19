import re
import sys

COMMANDS = {
    "repeat": {"summary": "print a text several times", "arguments": [("text", False, "the text to repeat")],
               "options": [("times", "n", "int", 2, "how many copies"), ("sep", None, "text", " ", "put between the copies")]},
    "join": {"summary": "join the parts into one line", "arguments": [("part", True, "the parts to join")],
             "options": [("sep", None, "text", ",", "put between the parts"),
                         ("upper", "u", "switch", False, "turn ASCII letters to upper case")]},
    "sum": {"summary": "add up integers", "arguments": [("number", True, "the integers to add")],
            "options": [("scale", "s", "int", 1, "multiply the total by this")]},
}
VERBOSE = ("verbose", "v", "switch", False, "print the command word first")
HELP = ("help", "h", "switch", False, "show this help")
ONE_OF = "one of " + ", ".join(COMMANDS)


class Usage(Exception):
    pass


def usage_line(command):
    if command is None:
        return "usage: tally [options] <command>"
    words = [f"[<{name}>...]" if many else f"<{name}>" for name, many, _ in COMMANDS[command]["arguments"]]
    return " ".join(["usage: tally", command, "[options]", *words])


def option_label(option):
    name, letter, kind = option[0], option[1], option[2]
    label = f"--{name}" + {"int": " N", "text": " TEXT", "switch": ""}[kind]
    return f"-{letter}, {label}" if letter else label


def default_note(option):
    default = option[3]
    if option[2] == "switch" or default in ("", 0):
        return ""
    return f' (default {default})' if option[2] == "int" else f' (default "{default}")'


def help_text(command):
    entries = {}
    if command is None:
        entries["commands"] = [(word, spec["summary"]) for word, spec in COMMANDS.items()]
        options = [VERBOSE, HELP]
    else:
        spec = COMMANDS[command]
        entries["arguments"] = [(f"<{name}>..." if many else f"<{name}>", text) for name, many, text in spec["arguments"]]
        options = [VERBOSE, *spec["options"], HELP]
    entries["options"] = [(option_label(o), o[4] + default_note(o)) for o in options]
    width = max(len(left) for rows in entries.values() for left, _ in rows)
    lines = [usage_line(command)]
    for section in ("arguments", "commands", "options"):
        if section in entries:
            lines += ["", f"{section}:"] + [f"  {left.ljust(width)}  {text}" for left, text in entries[section]]
    if command is None:
        lines += ["", "run `tally <command> --help` for the options of a command"]
    return "\n".join(lines) + "\n"


def to_int(text):
    if not re.fullmatch(r"[+-]?[0-9]+", text):
        return None
    return int(text)


def parse(argv):
    command = None
    values = {"verbose": False}
    positionals = []
    only_positional = False
    index = 0

    def options():
        return [VERBOSE] + (COMMANDS[command]["options"] if command else [])

    def take_value(option, spelled, given):
        nonlocal index
        if option[2] == "switch":
            if given is not None:
                raise Usage(f"`{spelled}` takes no value")
            values[option[0]] = True
            return
        if given is None:
            if index >= len(argv):
                raise Usage(f"`{spelled}` needs a value")
            given = argv[index]
            index += 1
        if option[2] == "int":
            number = to_int(given)
            if number is None:
                raise Usage(f"`{spelled}` needs an integer, got `{given}`")
            given = number
        values[option[0]] = given

    while index < len(argv):
        word = argv[index]
        index += 1
        if only_positional or word == "-" or word == "" or not word.startswith("-"):
            if command is None:
                if word not in COMMANDS:
                    raise Usage(f"unknown command `{word}`: {ONE_OF}")
                command = word
                REACHED[0] = word
                values = {o[0]: o[3] for o in options()} | {"verbose": values["verbose"]}
            else:
                spec = COMMANDS[command]["arguments"][0]
                if len(positionals) >= 1 and not spec[1]:
                    raise Usage(f"unexpected argument `{word}`")
                positionals.append(word)
        elif word == "--":
            only_positional = True
        elif word.startswith("--"):
            name, equals, given = word[2:].partition("=")
            given = given if equals else None
            if name == "help":
                if given is not None:
                    raise Usage("`--help` takes no value")
                return "help", command
            option = next((o for o in options() if o[0] == name), None)
            if option is None:
                raise Usage(f"unknown option `--{name}`")
            take_value(option, f"--{name}", given)
        else:
            position = 1
            while position < len(word):
                letter = word[position]
                position += 1
                option = next((o for o in options() if o[1] == letter), None)
                if option is None and letter == "h":
                    return "help", command
                if option is None:
                    cluster = word[1:].split("=")[0]
                    if len(cluster) > 1 and any(o[0] == cluster for o in options()):
                        raise Usage(f"unknown option `-{cluster}`; long options take two dashes: `--{cluster}`")
                    raise Usage(f"unknown option `-{letter}`")
                if option[2] == "switch":
                    values[option[0]] = True
                    continue
                rest = word[position:]
                take_value(option, f"-{letter}", rest if rest else None)
                break
    if command is None:
        raise Usage(f"missing <command>: {ONE_OF}")
    spec = COMMANDS[command]["arguments"][0]
    if not spec[1] and not positionals:
        raise Usage(f"missing <{spec[0]}>")
    return command, values, positionals


def result(command, values, positionals):
    if command == "repeat":
        if values["times"] < 1:
            raise Usage("`--times` must be at least 1")
        return values["sep"].join([positionals[0]] * values["times"])
    if command == "join":
        line = values["sep"].join(positionals)
        return "".join(c.upper() if "a" <= c <= "z" else c for c in line) if values["upper"] else line
    numbers = []
    for word in positionals:
        number = to_int(word)
        if number is None:
            raise Usage(f"`{word}` is not an integer")
        numbers.append(number)
    return str(sum(numbers) * values["scale"])


def main():
    try:
        parsed = parse(sys.argv[1:])
        if parsed[0] == "help":
            sys.stdout.write(help_text(parsed[1]))
            return 0
        line = result(*parsed)
    except Usage as problem:
        sys.stderr.write(f"error: {problem.args[0]}\n{usage_line(REACHED[0])}\n")
        return 2
    if parsed[1]["verbose"]:
        print(f"[{parsed[0]}]")
    print(line)
    return 0


REACHED = [None]

if __name__ == "__main__":
    sys.exit(main())

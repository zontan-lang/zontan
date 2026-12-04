import sys

USAGE = "usage: logstats [--since TIMESTAMP]"


def normalize(path):
    path = path.split("?", 1)[0]
    return "/".join(":id" if segment.isascii() and segment.isdigit() else segment for segment in path.split("/"))


def is_number(text):
    return text.isascii() and text.isdigit()


def parse(line):
    fields = line.split(" ")
    if len(fields) != 5 or not is_number(fields[3]) or not is_number(fields[4]):
        return None
    status = int(fields[3])
    if not 100 <= status <= 599:
        return None
    return fields[0], normalize(fields[2]), status, int(fields[4])


def nearest_rank(sorted_values, percent):
    return sorted_values[(percent * len(sorted_values) + 99) // 100 - 1]


def main():
    arguments = sys.argv[1:]
    if arguments and arguments[0] == "--since" and len(arguments) == 2:
        since = arguments[1]
    elif not arguments:
        since = ""
    else:
        print(USAGE, file=sys.stderr)
        return 2
    groups = {}
    errors = {}
    counted = 0
    malformed = 0
    for raw in sys.stdin:
        line = raw[:-1] if raw.endswith("\n") else raw
        if line == "":
            continue
        record = parse(line)
        if record is None:
            malformed += 1
            continue
        timestamp, path, status, millis = record
        if timestamp < since:
            continue
        counted += 1
        groups.setdefault(path, []).append(millis)
        if status >= 500:
            errors[path] = errors.get(path, 0) + 1
    out = []
    for path in sorted(groups, key=lambda p: (-len(groups[p]), p)):
        values = sorted(groups[path])
        out.append(f"{path} count={len(values)} errors={errors.get(path, 0)} "
                   f"p50={nearest_rank(values, 50)} p95={nearest_rank(values, 95)} max={values[-1]}")
    out.append(f"total={counted} malformed={malformed}")
    sys.stdout.write("\n".join(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

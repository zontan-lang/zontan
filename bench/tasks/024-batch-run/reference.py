import subprocess
import sys

DEFAULT_TIMEOUT_MS = 1000


class Usage(Exception):
    pass


class DataError(Exception):
    pass


def is_decimal(text):
    return text.isascii() and text.isdigit()


def parse_args(args):
    path = None
    timeout = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--timeout-ms":
            if timeout is not None or i + 1 >= len(args):
                raise Usage("--timeout-ms needs exactly one value")
            if not is_decimal(args[i + 1]) or int(args[i + 1]) < 1:
                raise Usage("--timeout-ms needs a positive integer")
            timeout = int(args[i + 1])
            i += 2
            continue
        if arg.startswith("-"):
            raise Usage(f"unknown option {arg}")
        if path is not None:
            raise Usage("only one jobs file is allowed")
        path = arg
        i += 1
    if path is None:
        raise Usage("missing jobs file")
    return path, timeout if timeout is not None else DEFAULT_TIMEOUT_MS


def parse_job(line, number):
    fields = line.split(" ")
    if len(fields) < 2 or "" in fields:
        raise DataError(f"line {number}: expected <name> <program> [<arg> ...]")
    return fields[0], fields[1:]


def read_jobs(path):
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as error:
        raise DataError(f"cannot read {path}: {error}")
    return [parse_job(line, number) for number, line in enumerate(text.split("\n"), start=1) if line != ""]


def run_job(command, timeout_ms):
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=timeout_ms / 1000)
    except subprocess.TimeoutExpired:
        return "timeout", None
    except OSError:
        return "not started", None
    if done.returncode == 0:
        return "ok", len(done.stdout)
    return "failed", 128 - done.returncode if done.returncode < 0 else done.returncode


def main():
    try:
        path, timeout_ms = parse_args(sys.argv[1:])
    except Usage as error:
        print(f"usage: runjobs <jobs_file> [--timeout-ms N] ({error})", file=sys.stderr)
        return 2
    try:
        jobs = read_jobs(path)
    except DataError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    counts = {"ok": 0, "failed": 0, "timeout": 0, "not started": 0}
    for name, command in jobs:
        kind, detail = run_job(command, timeout_ms)
        counts[kind] += 1
        print(f"{name} {kind}" + ("" if detail is None else f" {detail}"))
    print(f"summary: {counts['ok']} ok, {counts['failed']} failed, {counts['timeout']} timeout, {counts['not started']} not started")
    return 0 if counts["ok"] == len(jobs) else 1


sys.exit(main())

import sys
from concurrent.futures import ProcessPoolExecutor

MODULUS = 2147483648
DEFAULT_WORKERS = 4


class Usage(Exception):
    pass


class DataError(Exception):
    pass


def walk(job):
    x, steps = job
    pos = 0
    peak = 0
    for _ in range(steps):
        x = (x * 1103515245 + 12345) % MODULUS
        pos += 1 if (x // 65536) % 2 == 0 else -1
        peak = max(peak, abs(pos))
    return pos, peak


def is_decimal(text):
    return text.isascii() and text.isdigit()


def parse_args(args):
    path = None
    workers = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--workers":
            if workers is not None or i + 1 >= len(args):
                raise Usage("--workers needs exactly one value")
            value = args[i + 1]
            if not is_decimal(value) or int(value) < 1:
                raise Usage("--workers needs a positive integer")
            workers = int(value)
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
    return path, workers if workers is not None else DEFAULT_WORKERS


def parse_job(line, number):
    fields = line.split(" ")
    if len(fields) != 3:
        raise DataError(f"line {number}: expected <name> <seed> <steps>")
    name, seed, steps = fields
    if name == "":
        raise DataError(f"line {number}: empty name")
    if not is_decimal(seed) or int(seed) >= MODULUS:
        raise DataError(f"line {number}: bad seed {seed!r}")
    if not is_decimal(steps):
        raise DataError(f"line {number}: bad steps {steps!r}")
    return name, int(seed), int(steps)


def read_jobs(path):
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as error:
        raise DataError(f"cannot read {path}: {error}")
    jobs = []
    for number, line in enumerate(text.split("\n"), start=1):
        if line != "":
            jobs.append(parse_job(line, number))
    return jobs


def main(args):
    try:
        path, workers = parse_args(args)
    except Usage as error:
        print(f"usage: batch <jobs_file> [--workers N] ({error})", file=sys.stderr)
        return 2
    try:
        jobs = read_jobs(path)
    except DataError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(walk, [(seed, steps) for _, seed, steps in jobs]))
    sys.stdout.write("".join(f"{name} {pos} {peak}\n" for (name, _, _), (pos, peak) in zip(jobs, results)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

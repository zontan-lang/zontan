import random

from blackbox import Case

MODULUS = 2147483648
JOB_HINT = "<name> <seed> <steps>"


def walk(seed, steps):
    x = seed
    pos = 0
    peak = 0
    for _ in range(steps):
        x = (x * 1103515245 + 12345) % MODULUS
        pos += 1 if (x // 65536) % 2 == 0 else -1
        peak = max(peak, abs(pos))
    return pos, peak


def expected_output(jobs):
    return "".join(f"{name} {pos} {peak}\n" for name, seed, steps in jobs for pos, peak in [walk(seed, steps)])


def jobs_text(jobs):
    return "".join(f"{name} {seed} {steps}\n" for name, seed, steps in jobs)


def random_jobs(rng, count, max_steps):
    return [(f"job{rng.randrange(1000)}-{i}", rng.randrange(MODULUS), rng.randrange(max_steps + 1))
            for i in range(count)]


def ok_case(name, args, jobs, text=None):
    return Case(name, args, files={"jobs.txt": text if text is not None else jobs_text(jobs)},
                stdout=expected_output(jobs))


def error_case(name, text, line):
    return Case(name, ["jobs.txt"], files={"jobs.txt": text}, stdout="", exit_code=1,
                stderr_has=[f"error: line {line}:"])


def usage_case(name, args, files=None):
    return Case(name, args, files=files if files is not None else {"jobs.txt": "a 1 1\n"}, stdout="",
                exit_code=2, stderr_has=["usage:"])


def worked_example():
    return Case("worked example", ["jobs.txt"],
                files={"jobs.txt": "alpha 1 3\nbeta 5 0\n\ngamma 42 6\n"},
                stdout="alpha 1 2\nbeta 0 0\ngamma -4 4\n")


def oracle_agrees_with_worked_example():
    return walk(1, 3) == (1, 2) and walk(5, 0) == (0, 0) and walk(42, 6) == (-4, 4)


def cases():
    assert oracle_agrees_with_worked_example()
    rng = random.Random(23)
    found = [worked_example()]

    found.append(ok_case("default workers", ["jobs.txt"], [("a", 7, 10), ("b", 99, 1000)]))
    found.append(ok_case("workers after file", ["jobs.txt", "--workers", "2"], random_jobs(rng, 6, 500)))
    found.append(ok_case("workers before file", ["--workers", "3", "jobs.txt"], random_jobs(rng, 7, 500)))
    found.append(ok_case("one worker", ["--workers", "1", "jobs.txt"], random_jobs(rng, 5, 400)))
    found.append(ok_case("more workers than jobs", ["jobs.txt", "--workers", "16"], random_jobs(rng, 3, 800)))
    found.append(ok_case("many jobs", ["jobs.txt", "--workers", "4"], random_jobs(rng, 40, 2000)))
    found.append(ok_case("bigger walks", ["jobs.txt", "--workers", "4"], random_jobs(rng, 5, 30000)))
    found.append(ok_case("zero steps", ["jobs.txt"], [("z", 0, 0), ("y", 2147483647, 0)]))
    found.append(ok_case("seed extremes", ["jobs.txt"], [("lo", 0, 300), ("hi", 2147483647, 300)]))
    found.append(ok_case("repeated names", ["jobs.txt"], [("same", 1, 50), ("same", 2, 50), ("same", 1, 50)]))
    found.append(ok_case("no jobs", ["jobs.txt"], []))
    found.append(Case("only empty lines", ["jobs.txt"], files={"jobs.txt": "\n\n\n"}, stdout=""))
    found.append(ok_case("no trailing newline", ["jobs.txt"], [("p", 3, 20), ("q", 4, 20)],
                         text="p 3 20\nq 4 20"))
    found.append(ok_case("empty lines between jobs", ["jobs.txt"], [("p", 3, 20), ("q", 4, 20)],
                         text="\n\np 3 20\n\n\nq 4 20\n\n"))
    found.append(ok_case("leading zeros", ["jobs.txt"], [("p", 12, 25)], text="p 0012 025\n"))
    found.append(ok_case("job order is file order", ["jobs.txt", "--workers", "4"],
                         [("slow", 5, 20000), ("fast1", 6, 1), ("fast2", 7, 1), ("fast3", 8, 1), ("fast4", 9, 1)]))
    found.append(ok_case("non-ascii name", ["jobs.txt"], [("naïve-é", 11, 30)]))

    found.append(error_case("two fields", "a 1 2\nb 3\n", 2))
    found.append(error_case("four fields", "a 1 2\nb 3 4 5\n", 2))
    found.append(error_case("one field", "lonely\n", 1))
    found.append(error_case("empty name", "a 1 2\n 1 2\n", 2))
    found.append(error_case("double space", "a 1 2\nb  3 4\n", 2))
    found.append(error_case("trailing space", "a 1 2 \n", 1))
    found.append(error_case("line number counts empty lines", "\n\na 1 2\n\nb x 3\n", 5))
    found.append(error_case("first of two bad lines", "a 1 2\nb 1\nc 2\n", 2))
    found.append(error_case("seed not a number", "a abc 2\n", 1))
    found.append(error_case("seed negative", "a -1 2\n", 1))
    found.append(error_case("seed too large", "a 2147483648 2\n", 1))
    found.append(error_case("seed fraction", "a 1.5 2\n", 1))
    found.append(error_case("seed plus sign", "a +1 2\n", 1))
    found.append(error_case("steps negative", "ok 1 1\na 1 -1\n", 2))
    found.append(error_case("steps not a number", "a 1 many\n", 1))
    found.append(error_case("steps plus sign", "a 1 +5\n", 1))
    found.append(error_case("steps fraction", "a 1 2.0\n", 1))
    found.append(error_case("bad line after valid jobs", jobs_text(random_jobs(rng, 5, 50)) + "oops\n", 6))

    found.append(Case("missing file", ["nope.txt"], stdout="", exit_code=1, stderr_has=["error:"]))

    found.append(usage_case("no arguments", []))
    found.append(usage_case("only workers option", ["--workers", "2"]))
    found.append(usage_case("two files", ["jobs.txt", "other.txt"]))
    found.append(usage_case("workers without value", ["jobs.txt", "--workers"]))
    found.append(usage_case("workers zero", ["jobs.txt", "--workers", "0"]))
    found.append(usage_case("workers negative", ["jobs.txt", "--workers", "-1"]))
    found.append(usage_case("workers word", ["jobs.txt", "--workers", "many"]))
    found.append(usage_case("workers fraction", ["--workers", "2.5", "jobs.txt"]))
    found.append(usage_case("workers twice", ["jobs.txt", "--workers", "2", "--workers", "3"]))
    found.append(usage_case("unknown option", ["jobs.txt", "--verbose"]))
    found.append(usage_case("short option", ["-w", "2", "jobs.txt"]))
    found.append(usage_case("usage before missing file", ["nope.txt", "--workers", "0"], files={}))
    found.append(usage_case("usage before bad line", ["jobs.txt", "--bogus"], files={"jobs.txt": "bad\n"}))
    return found


def large(workdir):
    rng = random.Random(2300)
    jobs = [(f"sim{i:02d}", rng.randrange(MODULUS), 2_000_000) for i in range(16)]
    path = workdir / "jobs.txt"
    path.write_text(jobs_text(jobs))
    return ["jobs.txt", "--workers", "4"], None

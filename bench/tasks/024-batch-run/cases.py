from blackbox import Case

SUMMARY = "summary: {} ok, {} failed, {} timeout, {} not started\n"
TIMEOUT_ARGS = ["--timeout-ms", "300"]


def summary(ok=0, failed=0, timeout=0, not_started=0):
    return SUMMARY.format(ok, failed, timeout, not_started)


def run_case(name, jobs, lines, counts, args=None, files=None, exit_code=None, dirs=None):
    text = "".join(job + "\n" for job in jobs)
    code = exit_code if exit_code is not None else (0 if counts == (counts[0], 0, 0, 0) else 1)
    return Case(name, (args or []) + ["jobs.txt"] + ([] if args else TIMEOUT_ARGS),
                files={"jobs.txt": text, **(files or {})}, dirs=dirs or [],
                stdout="".join(line + "\n" for line in lines) + summary(*counts), exit_code=code)


def error_case(name, text, line):
    return Case(name, ["jobs.txt"], files={"jobs.txt": text}, stdout="", exit_code=2,
                stderr_has=[f"error: line {line}:"])


def usage_case(name, args, files=None):
    return Case(name, args, files=files if files is not None else {"jobs.txt": "a true\n"}, stdout="",
                exit_code=2, stderr_has=["usage:"])


def cases():
    found = [
        run_case("worked example", ["list echo hello", "bad false", "slow sleep 5", "ghost no-such-program"],
                 ["list ok 6", "bad failed 1", "slow timeout", "ghost not started"], (1, 1, 1, 1)),
        run_case("true and false", ["t true", "f false"], ["t ok 0", "f failed 1"], (1, 1, 0, 0)),
        run_case("all ok", ["a true", "b echo x", "c echo -n abc"], ["a ok 0", "b ok 2", "c ok 3"], (3, 0, 0, 0)),
        run_case("output size", ["data cat data.txt"], ["data ok 5000"], (1, 0, 0, 0),
                 files={"data.txt": "0123456789" * 500}),
        run_case("empty output file", ["data cat empty.txt"], ["data ok 0"], (1, 0, 0, 0), files={"empty.txt": ""}),
        run_case("exit status", ["three sh exit3.sh", "zero sh exit0.sh"], ["three failed 3", "zero ok 0"], (1, 1, 0, 0),
                 files={"exit3.sh": "exit 3\n", "exit0.sh": "exit 0\n"}),
        run_case("high exit status", ["big sh exit200.sh"], ["big failed 200"], (0, 1, 0, 0),
                 files={"exit200.sh": "exit 200\n"}),
        run_case("killed by signal", ["die sh kill.sh"], ["die failed 137"], (0, 1, 0, 0),
                 files={"kill.sh": "kill -9 $$\n"}),
        run_case("stderr does not count", ["noisy sh noisy.sh"], ["noisy ok 3"], (1, 0, 0, 0),
                 files={"noisy.sh": "echo error text >&2\necho ab\n"}),
        run_case("arguments reach the program", ["args sh show.sh one two"], ["args ok 8"], (1, 0, 0, 0),
                 files={"show.sh": "echo \"$1-$2\"\n"}),
        run_case("no shell", ["star echo *"], ["star ok 2"], (1, 0, 0, 0), files={"a.txt": "x"}),
        run_case("empty stdin", ["in cat"], ["in ok 0"], (1, 0, 0, 0)),
        run_case("timeout", ["slow sleep 5"], ["slow timeout"], (0, 0, 1, 0)),
        run_case("timeout then more jobs", ["slow sleep 5", "after echo done"], ["slow timeout", "after ok 5"],
                 (1, 0, 1, 0)),
        run_case("timeout is a parameter", ["quick sleep 0.1", "long sleep 5"], ["quick ok 0", "long timeout"],
                 (1, 0, 1, 0), args=["--timeout-ms", "1500"], exit_code=1),
        run_case("script that hangs", ["hang sh hang.sh"], ["hang timeout"], (0, 0, 1, 0),
                 files={"hang.sh": "exec sleep 5\n"}),
        run_case("missing program", ["ghost no-such-program-xyz"], ["ghost not started"], (0, 0, 0, 1)),
        run_case("missing path", ["ghost ./nope.sh"], ["ghost not started"], (0, 0, 0, 1)),
        run_case("not executable", ["plain ./plain.txt"], ["plain not started"], (0, 0, 0, 1),
                 files={"plain.txt": "just text\n"}),
        run_case("directory as program", ["dir ./sub"], ["dir not started"], (0, 0, 0, 1), dirs=["sub"]),
        run_case("repeated names", ["same true", "same false", "same echo x"], ["same ok 0", "same failed 1", "same ok 2"],
                 (2, 1, 0, 0)),
        run_case("no jobs", [], [], (0, 0, 0, 0)),
        Case("only empty lines", ["jobs.txt"], files={"jobs.txt": "\n\n\n"}, stdout=summary()),
        Case("no trailing newline", ["jobs.txt"], files={"jobs.txt": "a true\nb false"},
             stdout="a ok 0\nb failed 1\n" + summary(1, 1), exit_code=1),
        Case("empty lines between jobs", ["jobs.txt"], files={"jobs.txt": "\n\na true\n\n\nb echo y\n\n"},
             stdout="a ok 0\nb ok 2\n" + summary(2)),
        Case("timeout before file", ["--timeout-ms", "300", "jobs.txt"], files={"jobs.txt": "s sleep 5\n"},
             stdout="s timeout\n" + summary(timeout=1), exit_code=1),
        Case("default timeout lets a short job finish", ["jobs.txt"], files={"jobs.txt": "s sleep 0.2\n"},
             stdout="s ok 0\n" + summary(1)),
        Case("non-ascii name", ["jobs.txt"], files={"jobs.txt": "naïve-é echo e\n"},
             stdout="naïve-é ok 2\n" + summary(1)),
        Case("working directory", ["jobs.txt"], files={"jobs.txt": "w cat sub/data.txt\n", "sub/data.txt": "abc"},
             stdout="w ok 3\n" + summary(1)),

        error_case("one field", "a true\nlonely\n", 2),
        error_case("empty name", "a true\n  true\n", 2),
        error_case("double space", "a true\nb  echo\n", 2),
        error_case("trailing space", "a true \n", 1),
        error_case("leading space", " a true\n", 1),
        error_case("line number counts empty lines", "\n\na true\n\nbad\n", 5),
        error_case("first of two bad lines", "a true\nb\nc\n", 2),
        error_case("nothing runs before a bad line", "a echo started\nb\n", 2),
        Case("missing file", ["nope.txt"], stdout="", exit_code=2, stderr_has=["error:"]),

        usage_case("no arguments", []),
        usage_case("only timeout option", ["--timeout-ms", "100"]),
        usage_case("two files", ["jobs.txt", "other.txt"]),
        usage_case("timeout without value", ["jobs.txt", "--timeout-ms"]),
        usage_case("timeout zero", ["jobs.txt", "--timeout-ms", "0"]),
        usage_case("timeout negative", ["jobs.txt", "--timeout-ms", "-5"]),
        usage_case("timeout word", ["jobs.txt", "--timeout-ms", "soon"]),
        usage_case("timeout fraction", ["--timeout-ms", "1.5", "jobs.txt"]),
        usage_case("timeout twice", ["jobs.txt", "--timeout-ms", "100", "--timeout-ms", "200"]),
        usage_case("unknown option", ["jobs.txt", "--verbose"]),
        usage_case("usage before missing file", ["nope.txt", "--timeout-ms", "0"], files={}),
        usage_case("usage before bad line", ["jobs.txt", "--bogus"], files={"jobs.txt": "bad\n"}),
    ]
    return found

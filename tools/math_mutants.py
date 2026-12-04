"""Mutation adequacy for the runtime math (docs/notes/s7-runtime.md section 7 item 5).

Families:
  routines  one change at a time in lib/runtime.zt from `fn exponent_field` to the end of `fn atan2_rare` (exp, log, sin, cos,
            atan2 and their rare paths; the pow code before it is older and not checked by these suites)
  tables    --count random single-line changes in lib/runtime_math.zt (--seed)

A mutant runs through ZONTAN_RUNTIME_DIR against, in this order: tests/native/math_specials.zt and math_bits.zt (stdout against
tests/native/expected), then tools/math_accuracy.py (--accuracy-count inputs per set). Each ends as
killed (a check fails or times out), stillborn (does not compile) or survived. Results append to --log (TSV); a rerun
skips mutants already logged.

Usage: python3 tools/math_mutants.py [--family routines|tables|all] [--count 300] [--seed 1] [--accuracy-count 1000]
       [--log FILE] [--workers N] [--limit N] [--list]
Run under nice -n 10.
"""

import argparse
import concurrent.futures
import os
import random
import signal
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ec_mutants import line_mutants, read_lines, read_text, write_text  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZONTAN = os.path.join(REPO, "bin", "zontan")
RUNTIME = os.path.join(REPO, "lib", "runtime.zt")
TABLES = os.path.join(REPO, "lib", "runtime_math.zt")
ACCURACY = os.path.join(REPO, "tools", "math_accuracy.py")
DRIVER_SOURCE = os.path.join(REPO, "tools", "math_driver.zt")
EXPECTED = os.path.join(REPO, "tests", "native", "expected")
STDOUT_PROGRAMS = ["math_specials", "math_bits"]
FIRST_ROUTINE_LINE = "fn exponent_field("
LAST_ROUTINE_LINE = "fn atan2_rare("
TIMEOUT_SECONDS = 240


def routine_range(lines):
    start = next(i for i, line in enumerate(lines) if line.startswith(FIRST_ROUTINE_LINE))
    rare = next(i for i, line in enumerate(lines) if line.startswith(LAST_ROUTINE_LINE))
    stop = next(i for i in range(rare, len(lines)) if lines[i] == "}")
    return range(start, stop + 1)


def mutants_in(path, family, indices):
    lines = read_lines(path)
    for index in indices(lines):
        for number, (operator, new) in enumerate(line_mutants(lines[index])):
            if new != lines[index]:
                yield {"family": family, "path": path, "line": index + 1, "number": number, "operator": operator,
                       "new": new}


def routine_mutants():
    return list(mutants_in(RUNTIME, "routines", routine_range))


def table_mutants(count, seed):
    candidates = list(mutants_in(TABLES, "tables", lambda lines: range(len(lines))))
    chosen = random.Random(seed).sample(candidates, min(count, len(candidates)))
    return sorted(chosen, key=lambda m: (m["line"], m["number"]))


def key_of(mutant):
    return "%s:%d:%d" % (mutant["family"], mutant["line"], mutant["number"])


def run(command, env, cwd=REPO, stdin=None):
    process = subprocess.Popen(["nice", "-n", "10"] + command, cwd=cwd, env=env, stdin=stdin,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    try:
        output, _ = process.communicate(timeout=TIMEOUT_SECONDS)
        return process.returncode, output
    except subprocess.TimeoutExpired:
        return None, "timeout"
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        process.wait()


class Judge:
    def __init__(self, work, accuracy_count):
        self.work = work
        self.accuracy_count = accuracy_count
        self.runtime_dir = os.path.join(work, "runtime")
        os.makedirs(self.runtime_dir)
        self.env = dict(os.environ, ZONTAN_RUNTIME_DIR=self.runtime_dir, ZONTAN_CACHE=os.path.join(work, "cache"))

    def stage(self, runtime_text, tables_text):
        write_text(os.path.join(self.runtime_dir, "runtime.zt"), runtime_text)
        write_text(os.path.join(self.runtime_dir, "runtime_math.zt"), tables_text)

    def build(self, source, name):
        out = os.path.join(self.work, name)
        code, output = run([ZONTAN, "build", source, "-o", out], self.env)
        if code is None:
            return None, "timeout building " + name
        if code != 0:
            return None, output.strip().split("\n")[-1][:160]
        return out, ""

    def judged(self):
        for name in STDOUT_PROGRAMS:
            program, failure = self.build(os.path.join(REPO, "tests", "native", name + ".zt"), name)
            if program is None:
                return ("killed", failure) if failure.startswith("timeout") else ("stillborn", failure)
            code, output = run([program], self.env)
            if code != 0 or output != read_text(os.path.join(EXPECTED, name + ".stdout")):
                return "killed", name
        driver, failure = self.build(DRIVER_SOURCE, "math_driver")
        if driver is None:
            return ("killed", failure) if failure.startswith("timeout") else ("stillborn", failure)
        code, output = run([sys.executable, ACCURACY, "--driver", driver, "--count", str(self.accuracy_count)],
                           self.env)
        if code != 0:
            return "killed", "accuracy: " + (output.strip().split("\n")[-1][:120] if code else output)
        return "survived", ""

    def outcome(self, mutant):
        runtime, tables = read_text(RUNTIME), read_text(TABLES)
        lines = read_lines(mutant["path"])
        lines[mutant["line"] - 1] = mutant["new"]
        mutated = "\n".join(lines)
        if mutant["path"] == RUNTIME:
            self.stage(mutated, tables)
        else:
            self.stage(runtime, mutated)
        return self.judged()


def sanity(judge):
    judge.stage(read_text(RUNTIME), read_text(TABLES))
    status, detail = judge.judged()
    if status != "survived":
        sys.exit("math_mutants: the unmutated runtime does not pass (%s %s)" % (status, detail))
    broken = read_text(TABLES).replace("const EXP_C3: Float = 0.16666666666665886", "const EXP_C3: Float = 0.1667", 1)
    if broken == read_text(TABLES):
        sys.exit("math_mutants: the sanity constant is gone from runtime_math.zt")
    judge.stage(read_text(RUNTIME), broken)
    if judge.judged()[0] != "killed":
        sys.exit("math_mutants: a wrong EXP_C3 survives: ZONTAN_RUNTIME_DIR is not in effect")


def logged(path):
    if not os.path.exists(path):
        return {}
    done = {}
    for line in read_lines(path):
        fields = line.split("\t")
        if len(fields) >= 3:
            done[fields[0]] = fields
    return done


def judge_one(args):
    mutant, accuracy_count = args
    with tempfile.TemporaryDirectory() as work:
        status, detail = Judge(work, accuracy_count).outcome(mutant)
    return mutant, status, detail


def main():
    parser = argparse.ArgumentParser(description="Mutation adequacy of the runtime math")
    parser.add_argument("--family", default="all", choices=["routines", "tables", "all"])
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--accuracy-count", type=int, default=1000)
    parser.add_argument("--log", default=os.path.join(tempfile.gettempdir(), "math_mutants.tsv"))
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--survivors-of", help="only mutants that survived in this earlier log")
    options = parser.parse_args()

    mutants = []
    if options.family in ("routines", "all"):
        mutants += routine_mutants()
    if options.family in ("tables", "all"):
        mutants += table_mutants(options.count, options.seed)
    if options.list:
        for mutant in mutants:
            print(key_of(mutant), mutant["operator"], mutant["new"].strip())
        print(len(mutants), "mutants")
        return

    with tempfile.TemporaryDirectory() as work:
        sanity(Judge(work, options.accuracy_count))
    done = logged(options.log)
    if options.survivors_of:
        survivors = {key for key, fields in logged(options.survivors_of).items() if fields[2] == "survived"}
        mutants = [m for m in mutants if key_of(m) in survivors]
    pending = [m for m in mutants if key_of(m) not in done][: options.limit]
    print("math_mutants: %d mutants, %d already logged, running %d" % (len(mutants), len(done), len(pending)),
          flush=True)
    with open(options.log, "a") as log, concurrent.futures.ThreadPoolExecutor(options.workers) as pool:
        futures = [pool.submit(judge_one, (m, options.accuracy_count)) for m in pending]
        for future in concurrent.futures.as_completed(futures):
            mutant, status, detail = future.result()
            log.write("\t".join([key_of(mutant), mutant["operator"], status, detail,
                                 mutant["new"].strip()]) + "\n")
            log.flush()
    counts = {}
    for fields in logged(options.log).values():
        counts[fields[2]] = counts.get(fields[2], 0) + 1
    print("math_mutants:", ", ".join("%s %d" % item for item in sorted(counts.items())))
    for fields in logged(options.log).values():
        if fields[2] == "survived":
            print("SURVIVED", fields[0], fields[1], fields[4])


if __name__ == "__main__":
    main()

"""Mutation adequacy for the runtime math (docs/notes/s7-runtime.md section 7 item 5): writes a spec for tools/mutants.zt.

Families:
  routines  one change at a time in lib/runtime.zt from `fn exponent_field` to the end of `fn atan2_rare` (exp, log, sin, cos,
            atan2 and their rare paths; the pow code before it is older and not checked by these suites)
  tables    --count random single-line changes in lib/runtime_math.zt (--seed)

The spec copies lib/runtime.zt and lib/runtime_math.zt and, through ZONTAN_RUNTIME_DIR, checks in this order:
tests/native/math_specials.zt and math_bits.zt (stdout and stderr against tests/native/expected), then
tools/math_accuracy.py (--accuracy-count inputs per set). Its first mutant, sanity:exp_c3, breaks EXP_C3 and must come
out killed: if it survives, ZONTAN_RUNTIME_DIR is not in effect. Mutant names are family:line:number.

Usage: python3 tools/math_mutants.py [--family routines|tables|all] [--count 300] [--seed 1] [--accuracy-count 1000]
       (--emit FILE | --list)
       nice -n 10 bin/zontan run tools/mutants.zt FILE [--jobs 2]
"""

import argparse
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ec_mutants import line_edit, line_mutants, read_lines, write_spec  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNTIME_FILE = "lib/runtime.zt"
TABLES_FILE = "lib/runtime_math.zt"
RUNTIME = os.path.join(REPO, RUNTIME_FILE)
TABLES = os.path.join(REPO, TABLES_FILE)
SANITY = ("const EXP_C3: Float = 0.16666666666665886", "const EXP_C3: Float = 0.1667")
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
                yield {"family": family, "file": os.path.relpath(path, REPO), "line": index + 1, "number": number, "operator": operator,
                       "new": new}


def routine_mutants():
    return list(mutants_in(RUNTIME, "routines", routine_range))


def table_mutants(count, seed):
    candidates = list(mutants_in(TABLES, "tables", lambda lines: range(len(lines))))
    chosen = random.Random(seed).sample(candidates, min(count, len(candidates)))
    return sorted(chosen, key=lambda m: (m["line"], m["number"]))


def key_of(mutant):
    return "%s:%d:%d" % (mutant["family"], mutant["line"], mutant["number"])


def build_check(name, source):
    return {"kind": "check", "name": "build-" + name, "argv": ["{zontan}", "build", source, "-o", "{work}/" + name],
            "env": ["ZONTAN_RUNTIME_DIR={work}/lib"], "role": "build", "seconds": TIMEOUT_SECONDS}


def checks(accuracy_count):
    records = [{"kind": "check", "name": "warm", "argv": ["{zontan}", "--version"], "role": "build"}]
    for name in STDOUT_PROGRAMS:
        records.append(build_check(name, "{repo}/tests/native/%s.zt" % name))
        records.append({"kind": "check", "name": name,
                        "argv": ["sh", "-c", '"$0" > "$0.out" 2>&1 && cmp -s "$0.out" "$1"', "{work}/" + name,
                                 "{repo}/tests/native/expected/%s.stdout" % name],
                        "seconds": TIMEOUT_SECONDS})
    records.append(build_check("math_driver", "{repo}/tools/math_driver.zt"))
    records.append({"kind": "check", "name": "accuracy",
                    "argv": ["python3", "{repo}/tools/math_accuracy.py", "--driver", "{work}/math_driver",
                             "--count", str(accuracy_count)],
                    "seconds": TIMEOUT_SECONDS})
    return records


def sanity_mutant():
    if read_lines(TABLES).count(SANITY[0]) != 1:
        sys.exit("math_mutants: the sanity constant is gone from runtime_math.zt")
    return {"kind": "mutant", "name": "sanity:exp_c3", "edits": [{"file": TABLES_FILE, "old": SANITY[0], "new": SANITY[1]}]}


def spec(mutants, accuracy_count):
    records = [{"kind": "copy", "paths": [RUNTIME_FILE, TABLES_FILE]}] + checks(accuracy_count) + [sanity_mutant()]
    lines = {}
    for mutant in mutants:
        source = lines.setdefault(mutant["file"], read_lines(os.path.join(REPO, mutant["file"])))
        edit = line_edit(mutant["file"], source, mutant["line"] - 1, mutant["new"])
        records.append({"kind": "mutant", "name": key_of(mutant), "edits": [edit]})
    return records


def main():
    parser = argparse.ArgumentParser(description="Mutation adequacy of the runtime math: a spec for tools/mutants.zt")
    parser.add_argument("--family", default="all", choices=["routines", "tables", "all"])
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--accuracy-count", type=int, default=1000)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--emit", metavar="FILE")
    options = parser.parse_args()
    if not options.list and not options.emit:
        parser.error("give --emit FILE or --list")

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
    write_spec(options.emit, spec(mutants, options.accuracy_count))


if __name__ == "__main__":
    main()

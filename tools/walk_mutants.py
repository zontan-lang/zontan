"""Mutation adequacy for the file-scope walk in lib/runtime.zt (docs/notes/s7-runtime.md section 8, W3).

Each mutant changes one line of a walk function (the operators of tools/ec_mutants.py), is spliced into the
runtime_source block of a copy of compiler/stdlib.zt, and that compiler is judged in order by:
  linux    the verdict matrix built for linux-arm64 and run in an alpine container, against expected/linux-arm64.txt
  macos    the verdict matrix built and run on this Mac, against expected/macos.txt
  bare     the same on this Mac with the kernel layer switched off (kernel_layer returns ""), against the unmutated
           compiler's bare output, so the walk is judged without Seatbelt behind it
  cmds     every tests/capabilities/*.cmd that runs on macOS, against tests/capabilities/expected
The first failing judge kills the mutant. Outcomes: killed (with the judge), stillborn (the runtime does not compile),
survived. Results append to --log (TSV); a rerun skips mutants already logged.

Usage: nice -n 10 python3 tools/walk_mutants.py [--list] [--workers N] [--log FILE] [--only KEY ...] [--self-test]
Needs macOS arm64 with docker and alpine:3.20.
"""

import argparse
import concurrent.futures
import os
import queue
import shutil
import signal
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ec_mutants import line_mutants, read_lines, top_level_items

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZONTAN = os.path.join(REPO, "bin", "zontan")
RUNTIME = os.path.join(REPO, "lib", "runtime.zt")
STDLIB = os.path.join(REPO, "compiler", "stdlib.zt")
CAPABILITIES = os.path.join(REPO, "tests", "capabilities")
MATRIX = os.path.join(CAPABILITIES, "matrix")
WORK_ROOT = os.path.join(os.path.expanduser("~"), ".cache", "zontan-native", "s7w-mut")
SINGLE_FUNCTIONS = ["opened_dir", "beneath_open", "darwin_resolves_beneath"]
FIRST_IN_RUN, LAST_IN_RUN = "quick_open_fits", "walk"
RUNTIME_BLOCK = "pub fn runtime_source() -> Str {"
KERNEL_LAYER = "fn kernel_layer(policy: Policy) -> Str {"
BARE_EXPECTED = os.path.join(WORK_ROOT, "bare-macos.txt")
BUILD_SECONDS, MATRIX_SECONDS, CMD_SECONDS = 120, 180, 120
PARALLEL_RUNS = 4


def walk_indices(lines):
    items = top_level_items(lines)
    names = list(items)
    run = names[names.index(FIRST_IN_RUN):names.index(LAST_IN_RUN) + 1]
    return sorted(index for name in SINGLE_FUNCTIONS + run for index in items[name])


def mutants():
    lines = read_lines(RUNTIME)
    for index in walk_indices(lines):
        for number, (operator, new) in enumerate(line_mutants(lines[index], False)):
            if new != lines[index]:
                yield {"key": "%d:%d" % (index + 1, number), "line": index + 1, "operator": operator, "new": new}


def string_literal(line):
    return "\"%s\"" % line.replace("\\", "\\\\").replace("\"", "\\\"").replace("$", "\\$")


def runtime_offset(stdlib_lines):
    return stdlib_lines.index(RUNTIME_BLOCK) + 2


def embedded_runtime_matches(runtime, stdlib):
    offset = runtime_offset(stdlib)
    return stdlib[offset:offset + len(runtime)] == ["        %s," % string_literal(line) for line in runtime]


def spliced(stdlib_lines, offset, line_number, new):
    lines = list(stdlib_lines)
    lines[offset + line_number - 1] = "        %s," % string_literal(new)
    return "\n".join(lines)


def without_kernel_layer(stdlib_lines, offset, runtime):
    first = runtime.index(KERNEL_LAYER) + 1
    assert runtime[first] == "    if policy.flags.darwin {" and runtime[first + 1] == "        return seatbelt_layer(policy)"
    lines = spliced(stdlib_lines, offset, first + 1, "    if true {").split("\n")
    return spliced(lines, offset, first + 2, "        return \"\"").split("\n")


def run(command, cwd=None, seconds=BUILD_SECONDS, env=None):
    process = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, start_new_session=True)
    try:
        out, err = process.communicate(timeout=seconds)
        return process.returncode, out, err
    except subprocess.TimeoutExpired:
        return None, b"", b"timeout"
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        process.wait()


def git_path():
    return subprocess.run(["xcrun", "-f", "git"], capture_output=True, text=True).stdout.strip()


def cmd_files():
    return sorted(name[:-4] for name in os.listdir(CAPABILITIES) if name.endswith(".cmd"))


def expected_of(name, suffix):
    path = os.path.join(CAPABILITIES, "expected", "%s.%s" % (name, suffix))
    if not os.path.exists(path):
        return b""
    with open(path, "rb") as handle:
        return handle.read()


class Judge:
    def __init__(self, number):
        self.work = os.path.join(WORK_ROOT, "w%d" % number)
        shutil.rmtree(self.work, ignore_errors=True)
        shutil.copytree(os.path.join(REPO, "compiler"), os.path.join(self.work, "compiler"))
        self.compiler = os.path.join(self.work, "zc")
        self.bare_compiler = os.path.join(self.work, "zc-bare")
        self.bare_text = None
        self.container = "walk-mutants-%d-%d" % (os.getpid(), number)
        self.git = git_path()

    def build_compiler(self, stdlib_text, output=None):
        with open(os.path.join(self.work, "compiler", "stdlib.zt"), "w") as handle:
            handle.write(stdlib_text)
        code, out, err = run(["nice", "-n", "10", ZONTAN, "build", os.path.join(self.work, "compiler", "zontan.zt"),
                              "-o", output or self.compiler])
        if code != 0:
            sys.exit("walk_mutants: the compiler did not build: %s" % (out + err).decode()[-400:])

    def build_matrix(self, out_dir, extra, compiler=None):
        shutil.rmtree(out_dir, ignore_errors=True)
        code, out, err = run(["nice", "-n", "10", "sh", os.path.join(MATRIX, "build.sh"), compiler or self.compiler, out_dir] + extra)
        if code == 0:
            return None
        text = (out + err).decode(errors="replace")
        line = next((row for row in text.split("\n") if "error[E" in row), text.strip().split("\n")[-1:][0] if text.strip() else "")
        return line[:160]

    def linux(self):
        out_dir = os.path.join(self.work, "linux")
        error = self.build_matrix(out_dir, ["--target", "linux-arm64"])
        if error is not None:
            return "stillborn", error
        code, out, err = run(["docker", "run", "--rm", "--name", self.container, "-v", "%s:/m" % out_dir,
                              "alpine:3.20", "sh", "/m/run.sh", "/m"], seconds=MATRIX_SECONDS)
        if code is None:
            run(["docker", "kill", self.container], seconds=30)
            return "killed", "linux timeout"
        return self.verdicts("linux", out, os.path.join(MATRIX, "expected", "linux-arm64.txt"))

    def macos_matrix(self, compiler, out_dir):
        error = self.build_matrix(out_dir, [], compiler)
        if error is not None:
            return ("stillborn", error), None
        with open(os.path.join(out_dir, "modes.txt")) as handle:
            modes = [row for row in handle.read().split("\n") if row]
        with concurrent.futures.ThreadPoolExecutor(PARALLEL_RUNS) as pool:
            parts = list(pool.map(lambda row: self.one_mode(out_dir, row), modes))
        if any(code is None for code, _ in parts):
            return ("killed", "%s timeout" % os.path.basename(out_dir)), None
        return None, b"".join(out for _, out in parts)

    def macos(self):
        problem, out = self.macos_matrix(self.compiler, os.path.join(self.work, "macos"))
        return problem or self.verdicts("macos", out, os.path.join(MATRIX, "expected", "macos.txt"))

    def bare(self):
        self.build_compiler(self.bare_text, self.bare_compiler)
        problem, out = self.macos_matrix(self.bare_compiler, os.path.join(self.work, "bare"))
        return problem or self.verdicts("bare", out, BARE_EXPECTED)

    def bless_bare(self, bare_text):
        self.build_compiler(bare_text, self.bare_compiler)
        problem, out = self.macos_matrix(self.bare_compiler, os.path.join(self.work, "bare"))
        if problem:
            sys.exit("walk_mutants: the unmutated bare matrix fails: %s %s" % problem)
        with open(BARE_EXPECTED, "wb") as handle:
            handle.write(out)

    def one_mode(self, out_dir, row):
        name = row.split("|")[0]
        mode_dir = os.path.join(out_dir, "mode-" + name)
        os.makedirs(mode_dir)
        for file in ("mktree.sh", "run.sh", "chain.sh", "cases.txt", "matrix-" + name):
            os.symlink(os.path.join(out_dir, file), os.path.join(mode_dir, file))
        with open(os.path.join(mode_dir, "modes.txt"), "w") as handle:
            handle.write(row + "\n")
        code, out, err = run(["nice", "-n", "10", "sh", os.path.join(mode_dir, "run.sh"), mode_dir], seconds=MATRIX_SECONDS)
        return code, out

    def verdicts(self, judge, out, expected_path):
        with open(expected_path, "rb") as handle:
            expected = handle.read()
        if out == expected:
            return None
        got, want = out.decode(errors="replace").split("\n"), expected.decode().split("\n")
        first = next((i for i in range(min(len(got), len(want))) if got[i] != want[i]), min(len(got), len(want)))
        shown = got[first] if first < len(got) else "<end>"
        return "killed", "%s: %s" % (judge, shown[:140])

    def cmd(self, name):
        scratch = tempfile.mkdtemp(prefix="walk_cmd.", dir=self.work)
        stdout, stderr, code = b"", b"", 0
        try:
            private = os.path.join(scratch, "capabilities")
            shutil.copytree(CAPABILITIES, private, symlinks=True, ignore=shutil.ignore_patterns("matrix", "scratch_*"))
            with open(os.path.join(CAPABILITIES, name + ".cmd")) as handle:
                rows = [row for row in handle.read().split("\n") if row]
            for row in rows:
                row = row.replace("{git}", self.git).replace("{work}", scratch).replace("{shell}", str(os.getpid()))
                code, out, err = run([self.compiler] + row.split(), cwd=private, seconds=CMD_SECONDS,
                                      env=dict(os.environ, PWD=private))
                if code is None:
                    return "timeout"
                stdout, stderr = stdout + out, stderr + err
                if code != 0:
                    break
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        want_code = int(expected_of(name, "exit").strip() or b"0")
        if stdout != expected_of(name, "stdout") or stderr != expected_of(name, "stderr") or code != want_code:
            return "differs"
        return None

    def cmds(self):
        names = cmd_files()
        with concurrent.futures.ThreadPoolExecutor(PARALLEL_RUNS) as pool:
            problems = list(pool.map(self.cmd, names))
        for name, problem in zip(names, problems):
            if problem:
                return "killed", "cmds: %s %s" % (name, problem)
        return None

    def judge(self, stdlib_text, bare_text):
        self.build_compiler(stdlib_text)
        self.bare_text = bare_text
        for stage in (self.linux, self.macos, self.bare, self.cmds):
            outcome = stage()
            if outcome:
                return outcome
        return "survived", ""


def logged(path):
    done = {}
    if os.path.exists(path):
        for row in read_lines(path):
            fields = row.split("\t")
            if len(fields) >= 4:
                done[fields[0]] = fields
    return done


def summary(rows):
    counts = {}
    for fields in rows:
        counts[fields[1]] = counts.get(fields[1], 0) + 1
    print(", ".join("%s %d" % (status, counts[status]) for status in sorted(counts)))
    for fields in rows:
        if fields[1] == "survived":
            print("  line %s %s: %s" % (fields[2], fields[3], fields[5]))


def self_test():
    runtime = read_lines(RUNTIME)
    stdlib = read_lines(STDLIB)
    offset = runtime_offset(stdlib)
    assert embedded_runtime_matches(runtime, stdlib), "stdlib.zt is not runtime.zt embedded"
    indices = walk_indices(runtime)
    assert runtime[indices[0]].startswith("fn opened_dir(")
    assert any(runtime[i].startswith("fn walk(") for i in indices)
    assert any(runtime[i].startswith("fn quick_base(") for i in indices)
    assert not any(runtime[i].startswith("fn outside(") for i in indices)
    bare = without_kernel_layer(stdlib, offset, runtime)
    assert sum(1 for a, b in zip(stdlib, bare) if a != b) == 2
    line = indices[1] + 1
    assert spliced(stdlib, offset, line, "x\"$").split("\n")[offset + line - 1] == "        \"x\\\"\\$\","
    print("walk_mutants self-test ok: %d lines, %d mutants" % (len(indices), len(list(mutants()))))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--log", default=os.path.join(WORK_ROOT, "walk_mutants.tsv"))
    parser.add_argument("--only", nargs="*", default=[])
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    chosen = [m for m in mutants() if not args.only or m["key"] in args.only]
    if args.list:
        for m in chosen:
            print("%s\t%s\t%s" % (m["key"], m["operator"], m["new"].strip()[:120]))
        print("%d mutants" % len(chosen), file=sys.stderr)
        return
    os.makedirs(WORK_ROOT, exist_ok=True)
    stdlib = read_lines(STDLIB)
    if not embedded_runtime_matches(read_lines(RUNTIME), stdlib):
        sys.exit("walk_mutants: compiler/stdlib.zt does not embed lib/runtime.zt; run bin/zontan run tools/embed.zt")
    offset = runtime_offset(stdlib)
    bare_stdlib = without_kernel_layer(stdlib, offset, read_lines(RUNTIME))
    judges = queue.Queue()
    for number in range(args.workers):
        judges.put(Judge(number))
    first = judges.queue[0]
    first.bless_bare("\n".join(bare_stdlib))
    baseline = first.judge("\n".join(stdlib), "\n".join(bare_stdlib))
    if baseline != ("survived", ""):
        sys.exit("walk_mutants: the unmutated compiler fails: %s %s" % baseline)
    done = logged(args.log)
    pending = [m for m in chosen if m["key"] not in done]
    lock = threading.Lock()
    with open(args.log, "a") as log:
        def record(m):
            judge = judges.get()
            try:
                status, detail = judge.judge(spliced(stdlib, offset, m["line"], m["new"]),
                                             spliced(bare_stdlib, offset, m["line"], m["new"]))
            finally:
                judges.put(judge)
            fields = [m["key"], status, str(m["line"]), m["operator"], detail.replace("\t", " "), m["new"].strip()[:200]]
            with lock:
                done[m["key"]] = fields
                log.write("\t".join(fields) + "\n")
                log.flush()
                print("%s %s %s" % (m["key"], status, detail[:100]), flush=True)
        with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
            list(pool.map(record, pending))
    summary([done[m["key"]] for m in chosen])


if __name__ == "__main__":
    main()

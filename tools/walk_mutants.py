"""Mutation adequacy for the file-scope walk in lib/runtime.zt (docs/notes/s7-runtime.md section 8, W3): writes a spec
for tools/mutants.zt, and judges one scratch copy for that spec's checks.

Each mutant changes one line of a walk function (the operators of tools/ec_mutants.py) inside the runtime_source block
of a copy of compiler/stdlib.zt; that compiler is built and judged in order by:
  linux    the verdict matrix built for linux-arm64 and run in an alpine container, against expected/linux-arm64.txt
  macos    the verdict matrix built and run on this Mac, against expected/macos.txt
  bare     the same on this Mac with the kernel layer switched off (kernel_layer returns ""), against the unmutated
           copy's bare output (the runner judges its base copy first, so base/bare.out blesses itself), so the walk is
           judged without Seatbelt behind it
  cmds     every tests/capabilities/*.cmd that runs on macOS, against tests/capabilities/expected
A matrix that does not build makes the mutant stillborn; the first failing judge kills it. Mutant names are LINE:NUMBER.

Usage: python3 tools/walk_mutants.py (--emit FILE | --list | --self-test)
       nice -n 10 bin/zontan run tools/mutants.zt FILE --work ~/.cache/zontan-native/walk-work [--jobs 2]
       (the work directory must be under the home directory, which Colima shares with its VM)
       python3 tools/walk_mutants.py --judge linux|macos|bare-compiler|bare|cmds WORK   (a check of that spec)
Needs macOS arm64 with docker and alpine:3.20.
"""

import argparse
import concurrent.futures
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ec_mutants import line_edit, line_mutants, read_lines, top_level_items, write_spec  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZONTAN = os.path.join(REPO, "bin", "zontan")
RUNTIME = os.path.join(REPO, "lib", "runtime.zt")
STDLIB_FILE = "compiler/stdlib.zt"
STDLIB = os.path.join(REPO, STDLIB_FILE)
CAPABILITIES = os.path.join(REPO, "tests", "capabilities")
MATRIX = os.path.join(CAPABILITIES, "matrix")
SINGLE_FUNCTIONS = ["opened_dir", "beneath_open", "darwin_resolves_beneath"]
FIRST_IN_RUN, LAST_IN_RUN = "quick_open_fits", "walk"
RUNTIME_BLOCK = "pub fn runtime_source() -> Str {"
KERNEL_LAYER = "fn kernel_layer(policy: Policy) -> Str {"
BUILD_SECONDS, MATRIX_SECONDS, CMD_SECONDS = 120, 180, 120
COMPILER_SECONDS = 600
PARALLEL_RUNS = 4
JUDGE_SECONDS = 1200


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


def embedded(line):
    return "        %s," % string_literal(line)


def runtime_offset(stdlib_lines):
    return stdlib_lines.index(RUNTIME_BLOCK) + 2


def embedded_runtime_matches(runtime, stdlib):
    offset = runtime_offset(stdlib)
    return stdlib[offset:offset + len(runtime)] == [embedded(line) for line in runtime]


def spliced(stdlib_lines, offset, line_number, new):
    lines = list(stdlib_lines)
    lines[offset + line_number - 1] = embedded(new)
    return "\n".join(lines)


def without_kernel_layer(stdlib_lines, offset, runtime):
    first = runtime.index(KERNEL_LAYER) + 1
    assert runtime[first] == "    if policy.flags.darwin {" and runtime[first + 1] == "        return seatbelt_layer(policy)"
    lines = spliced(stdlib_lines, offset, first + 1, "    if true {").split("\n")
    return spliced(lines, offset, first + 2, "        return \"\"").split("\n")


def check(name, argv, role="test", seconds=JUDGE_SECONDS):
    return {"kind": "check", "name": name, "argv": argv, "role": role, "seconds": seconds}


def judge_check(name, role="test"):
    return check(name, ["python3", "{repo}/tools/walk_mutants.py", "--judge", name, "{work}"], role)


def matrix_build(name, compiler, extra=()):
    return check(name, ["sh", "{repo}/tests/capabilities/matrix/build.sh", compiler, "{work}/" + name.split("-")[0]]
                 + list(extra), "build", BUILD_SECONDS)


def spec():
    stdlib = read_lines(STDLIB)
    runtime = read_lines(RUNTIME)
    if not embedded_runtime_matches(runtime, stdlib):
        sys.exit("walk_mutants: compiler/stdlib.zt does not embed lib/runtime.zt; run bin/zontan run tools/embed.zt")
    offset = runtime_offset(stdlib)
    records = [
        {"kind": "copy", "paths": ["compiler"]},
        check("compiler", ["{zontan}", "build", "{work}/compiler/zontan.zt", "-o", "{work}/zc"], "build", COMPILER_SECONDS),
        matrix_build("linux-build", "{work}/zc", ["--target", "linux-arm64"]),
        judge_check("linux"),
        matrix_build("macos-build", "{work}/zc"),
        judge_check("macos"),
        judge_check("bare-compiler", "build"),
        matrix_build("bare-build", "{work}/zc-bare"),
        judge_check("bare"),
        judge_check("cmds"),
    ]
    for m in mutants():
        edit = line_edit(STDLIB_FILE, stdlib, offset + m["line"] - 1, embedded(m["new"]))
        records.append({"kind": "mutant", "name": m["key"], "edits": [edit]})
    return records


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
    return sorted(name[:-4] for name in os.listdir(CAPABILITIES)
                  if name.endswith(".cmd") and not name.startswith("kernel_linux_"))


def expected_of(name, suffix):
    path = os.path.join(CAPABILITIES, "expected", "%s.%s" % (name, suffix))
    if not os.path.exists(path):
        return b""
    with open(path, "rb") as handle:
        return handle.read()


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def differs(out, expected):
    if out == expected:
        return None
    got, want = out.decode(errors="replace").split("\n"), expected.decode().split("\n")
    first = next((i for i in range(min(len(got), len(want))) if got[i] != want[i]), min(len(got), len(want)))
    shown = got[first] if first < len(got) else "<end>"
    return "first differing line: %s" % shown[:140]


def container_name(work):
    return "walk-mutants-%s-%d" % (re.sub(r"[^A-Za-z0-9_.-]", "-", os.path.basename(work)), os.getpid())


def linux(work):
    out_dir = os.path.join(work, "linux")
    container = container_name(work)
    code, out, err = run(["docker", "run", "--rm", "--name", container,
                          "--mount", "type=bind,source=%s,target=/m" % out_dir,
                          "alpine:3.20", "sh", "/m/run.sh", "/m"], seconds=MATRIX_SECONDS)
    if code is None:
        run(["docker", "kill", container], seconds=30)
        return "timeout"
    return differs(out, read_bytes(os.path.join(MATRIX, "expected", "linux-arm64.txt")))


def one_mode(out_dir, row):
    name = row.split("|")[0]
    mode_dir = os.path.join(out_dir, "mode-" + name)
    os.makedirs(mode_dir)
    for file in ("mktree.sh", "run.sh", "chain.sh", "cases.txt", "matrix-" + name):
        os.symlink(os.path.join(out_dir, file), os.path.join(mode_dir, file))
    with open(os.path.join(mode_dir, "modes.txt"), "w") as handle:
        handle.write(row + "\n")
    code, out, err = run(["sh", os.path.join(mode_dir, "run.sh"), mode_dir], seconds=MATRIX_SECONDS)
    return code, out


def macos_matrix(out_dir):
    with open(os.path.join(out_dir, "modes.txt")) as handle:
        modes = [row for row in handle.read().split("\n") if row]
    with concurrent.futures.ThreadPoolExecutor(PARALLEL_RUNS) as pool:
        parts = list(pool.map(lambda row: one_mode(out_dir, row), modes))
    if any(code is None for code, _ in parts):
        return None
    return b"".join(out for _, out in parts)


def macos(work):
    out = macos_matrix(os.path.join(work, "macos"))
    if out is None:
        return "timeout"
    return differs(out, read_bytes(os.path.join(MATRIX, "expected", "macos.txt")))


def bare_compiler(work):
    bare = os.path.join(work, "bare-compiler")
    shutil.rmtree(bare, ignore_errors=True)
    shutil.copytree(os.path.join(work, "compiler"), bare)
    stdlib = read_lines(os.path.join(bare, "stdlib.zt"))
    with open(os.path.join(bare, "stdlib.zt"), "w") as handle:
        handle.write("\n".join(without_kernel_layer(stdlib, runtime_offset(stdlib), read_lines(RUNTIME))))
    code, out, err = run([ZONTAN, "build", os.path.join(bare, "zontan.zt"), "-o", os.path.join(work, "zc-bare")],
                         seconds=COMPILER_SECONDS)
    if code != 0:
        return "the bare compiler did not build: %s" % (out + err).decode(errors="replace")[-400:]
    return None


def bare(work):
    out = macos_matrix(os.path.join(work, "bare"))
    if out is None:
        return "timeout"
    with open(os.path.join(work, "bare.out"), "wb") as handle:
        handle.write(out)
    return differs(out, read_bytes(os.path.join(os.path.dirname(work), "base", "bare.out")))


def cmd(work, compiler, git, name):
    scratch = tempfile.mkdtemp(prefix="walk_cmd.", dir=work)
    stdout, stderr, code = b"", b"", 0
    try:
        private = os.path.join(scratch, "capabilities")
        shutil.copytree(CAPABILITIES, private, symlinks=True, ignore=shutil.ignore_patterns("matrix", "scratch_*"))
        os.symlink(os.path.join(REPO, "tests", "web"), os.path.join(scratch, "web"))
        case_work = os.path.join(scratch, "work")
        os.mkdir(case_work)
        with open(os.path.join(CAPABILITIES, name + ".cmd")) as handle:
            rows = [row for row in handle.read().split("\n") if row]
        for row in rows:
            row = row.replace("{git}", git).replace("{work}", case_work).replace("{shell}", str(os.getpid()))
            code, out, err = run([compiler] + row.split(), cwd=private, seconds=CMD_SECONDS,
                                  env=dict(os.environ, PWD=private))
            if code is None:
                return "timeout"
            stdout, stderr = stdout + out, stderr + err
            if code != 0:
                break
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    placed = case_work.encode()
    stdout, stderr = stdout.replace(placed, b"{work}"), stderr.replace(placed, b"{work}")
    want_code = int(expected_of(name, "exit").strip() or b"0")
    if stdout != expected_of(name, "stdout") or stderr != expected_of(name, "stderr") or code != want_code:
        return "differs"
    return None


def cmds(work):
    names = cmd_files()
    compiler, git = os.path.join(work, "zc"), git_path()
    with concurrent.futures.ThreadPoolExecutor(PARALLEL_RUNS) as pool:
        problems = list(pool.map(lambda name: cmd(work, compiler, git, name), names))
    for name, problem in zip(names, problems):
        if problem:
            return "%s %s" % (name, problem)
    return None


JUDGES = {"linux": linux, "macos": macos, "bare-compiler": bare_compiler, "bare": bare, "cmds": cmds}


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
    bare_lines = without_kernel_layer(stdlib, offset, runtime)
    assert sum(1 for a, b in zip(stdlib, bare_lines) if a != b) == 2
    line = indices[1] + 1
    assert spliced(stdlib, offset, line, "x\"$").split("\n")[offset + line - 1] == "        \"x\\\"\\$\","
    assert container_name("/w/1016:12") == "walk-mutants-1016-12-%d" % os.getpid()
    from ec_mutants import edited_like_the_runner
    records = spec()
    checked = [r for r in records if r["kind"] == "mutant"][::25]
    text = "\n".join(stdlib)
    for record in checked:
        key_line = int(record["name"].split(":")[0])
        m = next(m for m in mutants() if m["key"] == record["name"])
        assert edited_like_the_runner(text, record["edits"][0]) == spliced(stdlib, offset, key_line, m["new"]), record["name"]
    print("walk_mutants self-test ok: %d lines, %d mutants" % (len(indices), len(list(mutants()))))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--emit", metavar="FILE")
    parser.add_argument("--judge", nargs=2, metavar=("NAME", "WORK"))
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if args.judge:
        name, work = args.judge
        if name not in JUDGES:
            sys.exit("walk_mutants: no judge %s; judges are %s" % (name, ", ".join(JUDGES)))
        problem = JUDGES[name](os.path.abspath(work))
        if problem:
            sys.exit(problem)
        return
    if args.list:
        chosen = list(mutants())
        for m in chosen:
            print("%s\t%s\t%s" % (m["key"], m["operator"], m["new"].strip()[:120]))
        print("%d mutants" % len(chosen), file=sys.stderr)
        return
    if not args.emit:
        parser.error("give --emit FILE, --judge NAME WORK, --list or --self-test")
    write_spec(args.emit, spec())


if __name__ == "__main__":
    main()

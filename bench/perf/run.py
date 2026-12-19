"""Runtime benchmark: times each program in Rust, native Zontan, wasm Zontan (Node) and Python and
checks that their outputs agree. Native binaries are static Linux arm64 ELFs, timed inside a `docker run --platform linux/arm64` container.

Usage: python3 bench/perf/run.py [program ...] [--runs N] [--size program=N ...] [--skip python,native]
"""
import argparse
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

os.environ["ZONTAN_SAFE_IR"] = "strict"

PERF_DIR = Path(__file__).resolve().parent
ROOT = PERF_DIR.parent.parent
BUILD_DIR = Path.home() / ".cache" / "zontan-perf"
ZONTAN_BIN = ROOT / "bin" / "zontan"
NATIVE_DIR = Path.home() / ".cache" / "zontan-native" / "perf"
WASM_DIR = BUILD_DIR / "wasm"
UNSUPPORTED = "native backend does not support"

SIZES = {
    "nbody": 1000000,
    "binary_trees": 16,
    "fannkuch": 10,
    "spectral_norm": 1000,
    "word_freq": 1000000,
    "interp": 20000,
    "tokenize": 5000000,
    "sort_structs": 1000000,
    "grid": 7000,
    "json": 200000,
    "json_std": 200000,
    "ledger": 2000000,
    "report": 500000,
    "pipeline": 2000000,
    "group_by": 2000000,
    "stats": 1000000,
    "calls": 42,
    "bytecode": 30000000,
    "parser": 2000000,
    "http": 100000,
    "http_server": 40000,
}
WITHOUT_WASM = {"http", "http_server", "bytecode", "parser"}
LANGUAGES = ["rust", "native", "wasm", "python"]
NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


def build():
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    for name in SIZES:
        source = PERF_DIR / name / (name + ".rs")
        binary = BUILD_DIR / name
        if not binary.exists() or binary.stat().st_mtime < source.stat().st_mtime:
            subprocess.run(["rustc", "-C", "opt-level=3", "-o", str(binary), str(source)], check=True)


def command(language, name):
    if language == "rust":
        return [str(BUILD_DIR / name)]
    if language == "wasm":
        return ["node", str(WASM_DIR / (name + ".mjs"))]
    return [sys.executable, name + ".py"]


def timed_run(language, name, size):
    start = time.perf_counter()
    done = subprocess.run(command(language, name), cwd=PERF_DIR / name, input="%d\n" % size,
                          capture_output=True, text=True)
    elapsed = time.perf_counter() - start
    if done.returncode != 0:
        raise SystemExit("%s %s failed:\n%s" % (language, name, done.stderr))
    return elapsed, done.stdout


def best_time(language, name, size, runs):
    timed_run(language, name, 1)
    results = [timed_run(language, name, size) for _ in range(runs)]
    return min(elapsed for elapsed, _ in results), results[-1][1]


def build_native(name):
    NATIVE_DIR.mkdir(parents=True, exist_ok=True)
    done = subprocess.run([str(ZONTAN_BIN), "build", name + ".zt", "--target", "linux-arm64", "-o", str(NATIVE_DIR / name)],
                          cwd=PERF_DIR / name, capture_output=True, text=True)
    if done.returncode == 0:
        return True
    if done.stderr.startswith(UNSUPPORTED):
        return False
    raise SystemExit("native %s build failed:\n%s" % (name, done.stderr))


def build_wasm(name):
    WASM_DIR.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(ZONTAN_BIN), "build", name + ".zt", "--target", "wasm", "-o", str(WASM_DIR / (name + ".wasm"))],
                   cwd=PERF_DIR / name, check=True)


def run_in_container(name, size, runs):
    timed = 'echo %d | time -f "%%e %%M" /w/%s > /w/%s.out 2> /w/%s.%d.err\n'
    script = "echo 1 | /w/%s > /dev/null\n" % name + "".join(timed % (size, name, name, name, i) for i in range(runs))
    (NATIVE_DIR / (name + ".sh")).write_text(script)
    subprocess.run(["docker", "run", "--rm", "--platform", "linux/arm64", "-v", "%s:/w" % NATIVE_DIR,
                    "alpine", "sh", "/w/%s.sh" % name], capture_output=True)
    return [(NATIVE_DIR / ("%s.%d.err" % (name, i))).read_text() for i in range(runs)]


def native_best_time(name, size, runs):
    if not build_native(name):
        return "n/a", None, None
    reports = run_in_container(name, size, runs)
    if any("terminated by signal 9" in report for report in reports):
        return "oom", None, None
    failed = [report for report in reports if "Command" in report]
    if failed:
        raise SystemExit("native %s failed:\n%s" % (name, failed[0]))
    measures = [report.split()[-2:] for report in reports]
    peak_mb = max(int(kilobytes) for _, kilobytes in measures) / 1024
    return min(float(seconds) for seconds, _ in measures), (NATIVE_DIR / (name + ".out")).read_text(), peak_mb


def same_output(a, b):
    words_a, words_b = a.split(), b.split()
    if len(words_a) != len(words_b):
        return False
    for x, y in zip(words_a, words_b):
        if x == y:
            continue
        if not (NUMBER.fullmatch(x) and NUMBER.fullmatch(y)):
            return False
        if not math.isclose(float(x), float(y), rel_tol=1e-9, abs_tol=1e-12):
            return False
    return True


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("programs", nargs="*", default=list(SIZES))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--size", action="append", default=[], help="program=N")
    parser.add_argument("--skip", default="", help="comma-separated languages to skip")
    args = parser.parse_args()
    sizes = dict(SIZES)
    for item in args.size:
        name, value = item.split("=")
        sizes[name] = int(value)
    languages = [language for language in LANGUAGES if language not in args.skip.split(",")]
    return args.programs, args.runs, sizes, languages


def main():
    programs, runs, sizes, languages = parse_args()
    build()
    header = ["program", "size"] + languages + ["%s/rust" % language for language in languages if language != "rust"]
    if "native" in languages:
        header.append("native peak")
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for name in programs:
        times, outputs, peak_mb = {}, {}, None
        for language in languages:
            if language == "native":
                times[language], outputs[language], peak_mb = native_best_time(name, sizes[name], runs)
            elif language == "wasm" and name in WITHOUT_WASM:
                times[language], outputs[language] = "n/a", None
            else:
                if language == "wasm":
                    build_wasm(name)
                times[language], outputs[language] = best_time(language, name, sizes[name], runs)
        measured = [language for language in languages if outputs[language] is not None]
        reference = outputs[measured[0]]
        for language in measured[1:]:
            if not same_output(reference, outputs[language]):
                raise SystemExit("%s: %s output differs from %s:\n%s\n---\n%s"
                                 % (name, language, measured[0], reference, outputs[language]))
        seconds = lambda value: "%.3fs" % value if isinstance(value, float) else value
        ratio = lambda value: "%.1fx" % (value / times["rust"]) if isinstance(value, float) else value
        cells = [name, str(sizes[name])] + [seconds(times[language]) for language in languages]
        if "rust" in times:
            cells += [ratio(times[language]) for language in languages if language != "rust"]
        if "native" in languages:
            cells.append("%.0f MB" % peak_mb if peak_mb is not None else "-")
        print("| " + " | ".join(cells) + " |", flush=True)


if __name__ == "__main__":
    main()

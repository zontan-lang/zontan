#!/usr/bin/env python3
import argparse
import os
import pathlib
import subprocess
import tempfile
import time

os.environ["ZONTAN_SAFE_IR"] = "strict"

HERE = pathlib.Path(__file__).resolve().parent
ZONTAN = HERE.parents[2] / "bin" / "zontan"

PARITY_AS_BIT = ("if x % 2 == 0 {", "if band(x, 1) == 0 {")
HALVING_AS_SHIFT = ("x = x / 2", "x = shr(x, 1)")
STEP_WRAPPING = ("x = 3 * x + 1", "x = wrapping_add(wrapping_mul(3, x), 1)")
COUNT_WRAPPING = ("count += 1", "count = wrapping_add(count, 1)")

COLLATZ_ZONTAN = {
    "zt": [],
    "zt, x % 2 as band": [PARITY_AS_BIT],
    "zt, band and shr": [PARITY_AS_BIT, HALVING_AS_SHIFT],
    "zt, band, shr, no checks": [PARITY_AS_BIT, HALVING_AS_SHIFT, STEP_WRAPPING, COUNT_WRAPPING],
}
COLLATZ_C = {
    "c -O2 (no checks, csel)": "collatz.c",
    "c -O2, checked (branches)": "collatz_checked.c",
    "c -O2, checked, select + one range test": "collatz_select.c",
}
MATH_NAMES = ["exp", "sin", "cos", "log", "atan2", "all five"]
STATS_NAMES = ["Int sum", "map(x * x).sum()", "max loop", "filter(even).len()", "Float dot loop", "range(0, n).map(saxpy)"]
SCALAR_C_FLAGS = ["-fno-vectorize", "-fno-slp-vectorize", "-ffp-contract=off"]


def run(command):
    subprocess.run(command, check=True, capture_output=True)


def zontan_variant(source, replacements, directory):
    text = source.read_text()
    for old, new in replacements:
        if old not in text:
            raise SystemExit(f"{source.name}: '{old}' not found")
        text = text.replace(old, new)
    directory.mkdir()
    path = directory / source.name
    path.write_text(text)
    binary = directory / source.stem
    run([str(ZONTAN), "build", str(path), "-o", str(binary)])
    return binary


def compiled_c(work, name, flags, suffix=""):
    binary = work / (pathlib.Path(name).stem + suffix)
    run(["clang", "-O2", *flags, "-o", str(binary), str(HERE / name)])
    return binary


def best_time(binary, stdin, runs):
    samples = []
    for _ in range(runs):
        start = time.perf_counter()
        result = subprocess.run([str(binary)], input=stdin, capture_output=True, check=True)
        samples.append((time.perf_counter() - start, result.stdout.strip().decode()[:44]))
    return min(samples)


def table(title, rows, stdin, runs):
    timed = [(label, *best_time(binary, stdin, runs)) for label, binary in rows]
    fastest = min(seconds for _, seconds, _ in timed)
    print(f"\n### {title}\n\n| build | seconds | ratio | output |\n|---|---|---|---|")
    for label, seconds, output in timed:
        print(f"| {label} | {seconds:.3f} | {seconds / fastest:.2f}x | {output} |")


def collatz(work, runs):
    rows = [(label, compiled_c(work, name, [])) for label, name in COLLATZ_C.items()]
    rows += [(label, zontan_variant(HERE / "collatz.zt", changes, work / f"zt-collatz{index}"))
             for index, (label, changes) in enumerate(COLLATZ_ZONTAN.items())]
    table("collatz: steps of 1..4,000,000 on one core", rows, b"4000000\n", runs)


def math(work, runs):
    go, go_unfused = work / "math_go", work / "math_go_unfused"
    run(["go", "build", "-o", str(go), str(HERE / "math.go")])
    run(["go", "build", "-gcflags=all=-d=fmahash=n", "-o", str(go_unfused), str(HERE / "math.go")])
    rust = work / "math_rs"
    run(["rustc", "-C", "opt-level=3", "-o", str(rust), str(HERE / "math.rs")])
    zt = zontan_variant(HERE / "math.zt", [], work / "zt-math")
    rows = [("c -O2, libm", compiled_c(work, "math.c", [])), ("rust -O3", rust),
            ("go", go), ("go, FMA fusion off", go_unfused), ("zt", zt)]
    for which, name in enumerate(MATH_NAMES):
        table(f"math: {name}, 40,000,000 calls", rows, b"40000000\n%d\n" % which, runs)


def stats(work, runs):
    rust, go = work / "stats_rs", work / "stats_go"
    run(["rustc", "-C", "opt-level=3", "-o", str(rust), str(HERE / "stats.rs")])
    run(["go", "build", "-o", str(go), str(HERE / "stats.go")])
    rows = [("c -O2", compiled_c(work, "stats.c", [])),
            ("c -O2, no vectorizer, no FMA", compiled_c(work, "stats.c", SCALAR_C_FLAGS, "_scalar")),
            ("rust -O3", rust), ("go", go), ("zt", zontan_variant(HERE / "stats.zt", [], work / "zt-stats"))]
    for mode, name in enumerate(STATS_NAMES):
        table(f"stats: {name}, 1,000,000 items x 300 rounds", rows, b"1000000\n300\n%d\n" % mode, runs)


PROBES = {"collatz": collatz, "math": math, "stats": stats}


def main():
    parser = argparse.ArgumentParser(description="Probes behind direction.md §6.5 (macOS arm64, best of N).")
    parser.add_argument("probes", nargs="*", default=list(PROBES), help=", ".join(PROBES))
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        for probe in args.probes:
            PROBES[probe](pathlib.Path(directory), args.runs)


if __name__ == "__main__":
    main()

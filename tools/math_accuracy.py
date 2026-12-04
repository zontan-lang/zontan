"""Accuracy of the runtime's exp, log, sin, cos and atan2 against an exact decimal oracle
(docs/notes/s7-runtime.md section 7, item 1). Standard library only.

Every input set is drawn from a fixed seed. The driver tools/math_driver.zt reads `name args` lines and prints the
result bits; each result must lie within one unit in the last place of the exact value, be finite where the exact
value is, and keep the exact symmetries sin(-x) = -sin(x), cos(-x) = cos(x), atan2(-y, x) = -atan2(y, x) bit for bit.

Usage: python3 tools/math_accuracy.py [--count N] [--functions exp,log,...] [--driver <binary>] [--zontan <cmd>]
  --count      inputs per set (default 1000; sessions and merges use 20000)
  --functions  the functions to check (default CHECKED: all five)
  --driver     a built tools/math_driver.zt; otherwise it is built with --zontan (default bin/zontan)
"""
import argparse
import decimal
import math
import os
import random
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from decimal import Decimal, localcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FUNCTIONS = ["exp", "log", "sin", "cos", "atan2"]
SYMMETRIC = {"sin", "cos", "atan2"}
CHECKED = ["exp", "log", "sin", "cos", "atan2"]
WORK_DIGITS = 45
SEED = 20261124
PROMISE_ULP = 1.0
TARGET_ULP = 0.8
LARGEST_FINITE = Decimal(float.fromhex("0x1.fffffffffffffp1023"))


def bits_to_float(bits):
    return struct.unpack("<d", struct.pack("<Q", bits & 0xFFFFFFFFFFFFFFFF))[0]


def float_to_bits(x):
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def machin_pi(digits):
    scale = 10 ** (digits + 10)

    def arctan_inverse(n):
        total, term, k, sign = 0, scale // n, 1, 1
        n2 = n * n
        while term:
            total += sign * (term // k)
            term //= n2
            k += 2
            sign = -sign
        return total

    value = 4 * (4 * arctan_inverse(5) - arctan_inverse(239))
    return Decimal(value) / Decimal(scale)


with localcontext() as ctx:
    ctx.prec = 1300
    PI = +machin_pi(1250)


def exact_exp(x):
    with localcontext() as ctx:
        ctx.prec = WORK_DIGITS
        ctx.Emin, ctx.Emax = -999999, 999999
        return Decimal(x).exp()


def exact_log(x):
    with localcontext() as ctx:
        ctx.prec = WORK_DIGITS
        return Decimal(x).ln()


def reduced_quarter(x):
    d = Decimal(x)
    with localcontext() as ctx:
        ctx.prec = WORK_DIGITS + max(d.adjusted(), 0) + 20
        half_pi = PI / 2
        k = (d / half_pi).to_integral_value(rounding=decimal.ROUND_HALF_EVEN)
        return int(k) % 4, +(d - k * half_pi)


def taylor_sin_cos(r):
    with localcontext() as ctx:
        ctx.prec = WORK_DIGITS + 10
        r2 = r * r
        s, term, n = r, r, 1
        while True:
            term = -term * r2 / ((n + 1) * (n + 2))
            n += 2
            if term == 0 or abs(term) < abs(s) * Decimal(10) ** (-(WORK_DIGITS + 8)):
                break
            s += term
        c, term, n = Decimal(1), Decimal(1), 0
        while True:
            term = -term * r2 / ((n + 1) * (n + 2))
            n += 2
            if abs(term) < Decimal(10) ** (-(WORK_DIGITS + 8)):
                break
            c += term
        return s, c


def exact_sin(x):
    q, r = reduced_quarter(x)
    s, c = taylor_sin_cos(r)
    return [s, c, -s, -c][q]


def exact_cos(x):
    q, r = reduced_quarter(x)
    s, c = taylor_sin_cos(r)
    return [c, -s, -c, s][q]


def decimal_atan(t):
    with localcontext() as ctx:
        ctx.prec = WORK_DIGITS + 15
        if t == 0:
            return t
        negative = t < 0
        t = abs(t)
        inverted = t > 1
        if inverted:
            t = 1 / t
        halvings = 0
        while t > Decimal("0.05"):
            t = t / (1 + (1 + t * t).sqrt())
            halvings += 1
        t2 = t * t
        s, term, n = t, t, 1
        while True:
            term = -term * t2
            n += 2
            add = term / n
            if abs(add) < abs(s) * Decimal(10) ** (-(WORK_DIGITS + 12)):
                break
            s += add
        s = s * (2 ** halvings)
        if inverted:
            s = PI / 2 - s
        return -s if negative else s


def exact_atan2(y, x):
    with localcontext() as ctx:
        ctx.prec = WORK_DIGITS + 15
        if x > 0:
            return decimal_atan(Decimal(y) / Decimal(x))
        if x == 0:
            return PI / 2 if y > 0 else -PI / 2
        base = decimal_atan(Decimal(y) / Decimal(x))
        return base + PI if (y > 0 or (y == 0 and math.copysign(1, y) > 0)) else base - PI


EXACT = {
    "exp": lambda a: exact_exp(a[0]),
    "log": lambda a: exact_log(a[0]),
    "sin": lambda a: exact_sin(a[0]),
    "cos": lambda a: exact_cos(a[0]),
    "atan2": lambda a: exact_atan2(a[0], a[1]),
}


def binade_exponent(a):
    e = a.adjusted() * 3322 // 1000
    while Decimal(2) ** e > a:
        e -= 1
    while Decimal(2) ** (e + 1) <= a:
        e += 1
    return e


def ulp_of(exact):
    if exact == 0:
        return Decimal(2) ** -1074
    with localcontext() as ctx:
        ctx.prec = WORK_DIGITS
        return Decimal(2) ** (max(binade_exponent(abs(exact)), -1022) - 52)


def ulp_error(result, exact):
    with localcontext() as ctx:
        ctx.prec = WORK_DIGITS
        return float(abs(Decimal(result) - exact) / ulp_of(exact))


def nearest_multiples(count, rng, top):
    out = []
    for _ in range(count):
        k = rng.randrange(1, top)
        with localcontext() as ctx:
            ctx.prec = 60 + len(str(top))
            out.append(float(k * PI / 2))
    return out


def neighbours(x, spread=2):
    b = float_to_bits(x)
    return [bits_to_float(b + d) for d in range(-spread, spread + 1)]


THRESHOLDS = [2.0 ** -54, 2.0 ** 9, bits_to_float(0x3fe5f00000000000), 2.0 ** -27, 2.0 ** 19, 2.0 ** -959,
              2.0 ** 1022, 2.0 ** -60, 2.0 ** 60, 1.0, 0.5, 2.0, 2.0 ** -26, 2.0 ** -1022]
WORST_REDUCTION = 6381956970095103 * 2.0 ** 797


def finite(points):
    return [x for x in points if math.isfinite(x)]


def threshold_inputs():
    points = [y for t in THRESHOLDS for y in neighbours(t)]
    points += [bits_to_float(float_to_bits(1.0) + (k << 45) + d) for k in range(128) for d in (-1, 0, 1)]
    return finite(points + [-x for x in points])


def hard_reductions():
    points = [m * 2.0 ** e for e in range(0, 1024, 7) for m in (4503599627370495, 4503599627370497, 6755399441055744)]
    points += neighbours(WORST_REDUCTION, 3) + neighbours(WORST_REDUCTION / 2.0, 3)
    return finite(points + [-x for x in points])


def log_uniform(rng, lo_exp, hi_exp):
    return rng.random() * 2.0 ** rng.randint(lo_exp, hi_exp)


def bench_grid(n):
    step = max(1, 10000 // n)
    return [(i % 10000) * 0.00123 + 0.001 for i in range(0, 10000, step)][:n]


def trig_sets(rng, n):
    return {
        "[-pi/4, pi/4]": [rng.uniform(-0.7853981633974483, 0.7853981633974483) for _ in range(n)],
        "[-100, 100]": [rng.uniform(-100.0, 100.0) for _ in range(n)],
        "[-2^29, 2^29]": [rng.uniform(-2.0 ** 29, 2.0 ** 29) for _ in range(n // 2)],
        "huge (2^29..2^1023)": [(1.0 + rng.random()) * 2.0 ** rng.randint(29, 1023) for _ in range(n // 4)],
        "near k pi/2, k < 2^20": [y for x in nearest_multiples(n // 10, rng, 2 ** 20) for y in neighbours(x)],
        "near k pi/2, k < 2^50": [y for x in nearest_multiples(n // 20, rng, 2 ** 50) for y in neighbours(x)],
        "tiny": [rng.uniform(-1.0, 1.0) * 2.0 ** -rng.randint(10, 600) for _ in range(n // 4)],
        "bench grid": bench_grid(n),
        "thresholds": threshold_inputs(),
        "hard reductions": hard_reductions(),
        "2^19 boundary": neighbours(2.0 ** 19, 20) + [rng.uniform(2.0 ** 19 - 4096, 2.0 ** 19 + 4096) for _ in range(n // 4)],
    }


def nonzero_anywhere(rng):
    return rng.choice([-1, 1]) * rng.uniform(1.0, 2.0) * 2.0 ** rng.randint(-1074, 1022)


def extreme_pair(rng):
    low, high = rng.choice([(-1074, -1000), (1015, 1023)])
    y = rng.choice([-1, 1]) * rng.uniform(1.0, 2.0) * 2.0 ** rng.randint(low, high)
    x = rng.choice([-1, 1]) * rng.uniform(1.0, 2.0) * 2.0 ** rng.randint(low, high)
    return (y, x)


def atan2_sets(rng, n):
    crossings = []
    for _ in range(n):
        k = rng.randint(1, 26)
        x = rng.uniform(1.0, 2.0)
        t = 2.0 ** -k * (1.0 + rng.random() * 2.0 ** (-2 * k) / 3.0)
        crossings.append((t * x, x))
    near = []
    for _ in range(n // 2):
        x = rng.uniform(0.1, 10.0)
        near.append((x * (1.0 + rng.uniform(-1e-3, 1e-3)), x))
    return {
        "random signs, ratio 2^-60..2^60": [
            (rng.choice([-1, 1]) * log_uniform(rng, -30, 30), rng.choice([-1, 1]) * log_uniform(rng, -30, 30))
            for _ in range(n)],
        "unit square": [(rng.random(), rng.random()) for _ in range(n)],
        "y/x just above 2^-k": crossings,
        "y near x": near,
        "bench grid": [(v, 1.5) for v in bench_grid(n)],
        "operands anywhere": [(nonzero_anywhere(rng), nonzero_anywhere(rng)) for _ in range(n // 4)],
        "close operands at the range ends": [extreme_pair(rng) for _ in range(n // 4)],
        "thresholds": [(a, b) for a, b in zip(threshold_inputs(), threshold_inputs()[1:])] +
                      [(a, 1.0) for a in threshold_inputs()] + [(1.0, a) for a in threshold_inputs()],
    }


def input_sets(n):
    rng = random.Random(SEED)
    return {
        "exp": {
            "wide": [rng.uniform(-745.0, 709.7) for _ in range(n)],
            "unit": [rng.uniform(-1.0, 1.0) for _ in range(n)],
            "tiny": [rng.uniform(-1e-5, 1e-5) * 2.0 ** -rng.randint(0, 40) for _ in range(n // 4)],
            "subnormal results": [rng.uniform(-745.13, -708.4) for _ in range(n // 2)],
            "near overflow": [rng.uniform(700.0, 709.78) for _ in range(n // 4)],
            "thresholds": [x for x in threshold_inputs() if -745.0 < x < 709.7],
            "bench grid": bench_grid(n),
        },
        "log": {
            "all binades": [(1.0 + rng.random()) * 2.0 ** rng.randint(-1022, 1023) for _ in range(n)],
            "near 1": [1.0 + rng.choice([-1, 1]) * rng.random() * 2.0 ** -rng.randint(1, 50) for _ in range(n)],
            "[0.5, 2]": [rng.uniform(0.5, 2.0) for _ in range(n)],
            "subnormal": [rng.random() * 2.0 ** -1022 for _ in range(n // 4)],
            "thresholds": [x for x in threshold_inputs() if x > 0.0],
            "bench grid": bench_grid(n),
        },
        "sin": trig_sets(rng, n),
        "cos": trig_sets(rng, n),
        "atan2": atan2_sets(rng, n),
    }


def mirrored(name, args):
    if name == "atan2":
        return (-args[0], args[1])
    return (-args[0],)


def symmetric_bits(name, bits):
    return bits if name == "cos" else bits ^ (1 << 63)


def line_of(name, args):
    return name + " " + " ".join(repr(c) for c in args) + "\n"


def run_driver(driver, lines):
    done = subprocess.run([driver], input="".join(lines).encode(), capture_output=True)
    if done.returncode != 0:
        raise SystemExit(f"math_accuracy: the driver failed: {done.stderr.decode().strip()}")
    return [int(v) & 0xFFFFFFFFFFFFFFFF for v in done.stdout.decode().split()]


def exact_value(job):
    name, args = job
    return EXACT[name](args)


def problems_of(name, group, args, bits, mirror_bits, exact):
    worst, worst_args, over_half, failures = 0.0, None, 0, []
    for a, b, m, e in zip(args, bits, mirror_bits, exact):
        if name in SYMMETRIC and m != symmetric_bits(name, b):
            failures.append(f"{name} {group}: symmetry broken at {a!r}: {b:#x} against {m:#x}")
        if abs(e) > LARGEST_FINITE:
            continue
        r = bits_to_float(b)
        if not math.isfinite(r):
            failures.append(f"{name} {group}: {r} at {a!r}, exact {e:.6e}")
            continue
        err = ulp_error(r, e)
        if err > 0.5:
            over_half += 1
        if err > worst:
            worst, worst_args = err, a
    if worst >= PROMISE_ULP:
        failures.append(f"{name} {group}: {worst:.3f} ulp at {worst_args!r}")
    return worst, over_half, failures


def built_driver(zontan, directory):
    out = Path(directory) / "math_driver"
    done = subprocess.run(zontan.split() + ["build", str(ROOT / "tools" / "math_driver.zt"), "-o", str(out)],
                          capture_output=True)
    if done.returncode != 0:
        raise SystemExit(f"math_accuracy: cannot build the driver: {done.stderr.decode().strip()}")
    return str(out)


def check(driver, functions, n):
    sets = input_sets(n)
    jobs, lines, mirror_lines = [], [], []
    for name in functions:
        for group, values in sets[name].items():
            for v in values:
                args = v if isinstance(v, tuple) else (v,)
                jobs.append((name, group, args))
                lines.append(line_of(name, args))
                mirror_lines.append(line_of(name, mirrored(name, args)))
    bits = run_driver(driver, lines)
    mirror_bits = run_driver(driver, mirror_lines)
    if len(bits) != len(jobs) or len(mirror_bits) != len(jobs):
        raise SystemExit(f"math_accuracy: the driver printed {len(bits)} and {len(mirror_bits)} results for {len(jobs)} inputs")
    with ProcessPoolExecutor(max_workers=max(1, min(6, (os.cpu_count() or 2) // 2))) as pool:
        exact = list(pool.map(exact_value, [(name, args) for name, _, args in jobs], chunksize=256))
    failures, start = [], 0
    print("| Function | Set | Inputs | Max ulp | Over 0.5 |")
    print("|---|---|---|---|---|")
    for name in functions:
        for group, values in sets[name].items():
            end = start + len(values)
            worst, over_half, more = problems_of(name, group, [j[2] for j in jobs[start:end]], bits[start:end],
                                                 mirror_bits[start:end], exact[start:end])
            mark = " (over the 0.8 target)" if worst > TARGET_ULP else ""
            print(f"| {name} | {group} | {len(values)} | {worst:.3f}{mark} | {over_half} |", flush=True)
            failures += more
            start = end
    return failures


def main():
    parser = argparse.ArgumentParser(description="Accuracy of the runtime math routines")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--functions", default=",".join(CHECKED))
    parser.add_argument("--driver")
    parser.add_argument("--zontan", default=str(ROOT / "bin" / "zontan"))
    options = parser.parse_args()
    functions = options.functions.split(",")
    unknown = [f for f in functions if f not in FUNCTIONS]
    if unknown:
        raise SystemExit(f"math_accuracy: unknown functions: {', '.join(unknown)}")
    with tempfile.TemporaryDirectory() as directory:
        driver = options.driver or built_driver(options.zontan, directory)
        failures = check(driver, functions, options.count)
    for failure in failures[:40]:
        print("FAIL " + failure)
    if failures:
        raise SystemExit(f"math_accuracy: {len(failures)} failures")
    print(f"math_accuracy: {', '.join(functions)} within {PROMISE_ULP:g} ulp, symmetries exact")


if __name__ == "__main__":
    main()

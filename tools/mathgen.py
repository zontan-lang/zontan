"""Generate lib/runtime_math.zt: the coefficients and tables of the runtime's exp, log, sin, cos and atan2
(docs/notes/s7-runtime.md section 5.7). Standard library only.

Each polynomial is fitted by the Remez exchange in 50-digit decimal arithmetic, rounded to binary64 and measured
again with the rounded values; a measured error over its budget stops the script and names the function. The tables
are built in exact arithmetic, and the self-checks below must hold before anything is written.

Usage: python3 tools/mathgen.py [--check] [--c <header>]
  (no option)   rewrite lib/runtime_math.zt
  --check       regenerate in memory and fail on any difference from lib/runtime_math.zt
  --c <header>  also write the same constants as a C header for bench/perf/limits/math_proto
"""
import argparse
import math
import struct
import sys
from decimal import ROUND_FLOOR, Decimal, getcontext, localcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "lib" / "runtime_math.zt"
getcontext().prec = 50

BUDGETS = {
    "exp": -65.0,
    "log": -64.0,
    "sin": -57.0,
    "cos": -59.5,
    "atan small": -63.5,
    "atan table": -65.5,
}
EXP_TABLE_SIZE = 128
LOG_TABLE_SIZE = 128
LOG_OFFSET = 0x3FE5F00000000000
LOG_STEP_SHIFT = 45
LOG_INVC_BITS = 20
LOG_GRID_EXPONENT = 42
ATAN_TABLE_LAST = 64
TWO_OVER_PI_WORDS = 20
SPLIT_BITS = 33
REMEZ_SAMPLES = 3000
REMEZ_ROUNDS = 12
MEASURE_SAMPLES = 4000
EXP_OVERFLOW_HEX = "0x1.62e42fefa39efp9"
EXP_UNDERFLOW_HEX = "-0x1.74910d52d3051p9"


class BudgetExceeded(Exception):
    pass


def machin_pi(digits):
    scale = 10 ** (digits + 10)

    def arctan_inverse(n):
        total, term, k, sign = 0, scale // n, 1, 1
        while term:
            total += sign * (term // k)
            term //= n * n
            k += 2
            sign = -sign
        return total

    with localcontext() as ctx:
        ctx.prec = digits + 10
        return Decimal(4 * (4 * arctan_inverse(5) - arctan_inverse(239))) / Decimal(scale)


PI_DIGITS = 1300
PI = machin_pi(PI_DIGITS)
LN2 = Decimal(2).ln()


def power(x, e):
    return Decimal(1) if e == 0 else x ** e


def sin_series(x):
    total, term, n = x, x, 1
    while abs(term) > Decimal(10) ** -60:
        term = -term * x * x / ((n + 1) * (n + 2))
        n += 2
        total += term
    return total


def cos_series(x):
    total, term, n = Decimal(1), Decimal(1), 0
    while abs(term) > Decimal(10) ** -60:
        term = -term * x * x / ((n + 1) * (n + 2))
        n += 2
        total += term
    return total


def atan_series(t):
    negative = t < 0
    t = abs(t)
    halvings = 0
    while t > Decimal("0.05"):
        t = t / (1 + (1 + t * t).sqrt())
        halvings += 1
    square = t * t
    total, term, n = t, t, 1
    while True:
        term = -term * square
        n += 2
        added = term / n
        if abs(added) < Decimal(10) ** -60:
            break
        total += added
    total *= 2 ** halvings
    return -total if negative else total


def exp_tail(r):
    return r.exp() - 1 - r


def log_tail(u):
    if u == 0:
        return Decimal(0)
    return (1 + u).ln() / u - 1 + u / 2


def sin_tail(z):
    if z == 0:
        return Decimal(0)
    r = z.sqrt()
    return sin_series(r) / r - 1


def cos_tail(z):
    r = z.sqrt()
    return cos_series(r) - 1 + z / 2


def atan_tail(z):
    if z == 0:
        return Decimal(0)
    r = z.sqrt()
    return atan_series(r) / r - 1


def solve(matrix, rhs):
    n = len(rhs)
    rows = [row[:] + [rhs[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(rows[r][col]))
        rows[col], rows[pivot] = rows[pivot], rows[col]
        for r in range(n):
            if r != col and rows[r][col] != 0:
                factor = rows[r][col] / rows[col][col]
                for c in range(col, n + 1):
                    rows[r][c] -= factor * rows[col][c]
    return [rows[i][n] / rows[i][i] for i in range(n)]


def chebyshev_points(a, b, count):
    return [(a + b) / 2 + (b - a) / 2 * cos_series(PI * (2 * i + 1) / (2 * count)) for i in range(count)][::-1]


def polynomial(coefficients, exponents, x):
    return sum(c * power(x, e) for c, e in zip(coefficients, exponents))


def sign_runs(errors):
    extrema = []
    start = 0
    for i in range(1, len(errors) + 1):
        if i < len(errors) and errors[i] == 0:
            continue
        if i == len(errors) or (errors[i] > 0) != (errors[start] > 0):
            extrema.append(max(range(start, i), key=lambda j: abs(errors[j])))
            start = i
    return extrema


def alternating(errors, extrema, wanted):
    top = max(abs(e) for e in errors)
    kept = [j for j in extrema if abs(errors[j]) >= top / 1000]
    merged = []
    for j in kept:
        if merged and (errors[j] > 0) == (errors[merged[-1]] > 0):
            if abs(errors[j]) > abs(errors[merged[-1]]):
                merged[-1] = j
        else:
            merged.append(j)
    while len(merged) > wanted:
        if abs(errors[merged[0]]) < abs(errors[merged[-1]]):
            merged.pop(0)
        else:
            merged.pop()
    return merged


def remez(tail, a, b, exponents):
    a, b = Decimal(a), Decimal(b)
    m = len(exponents)
    points = [x if abs(x) > (b - a) / 10 ** 6 else x + (b - a) / 1000 for x in chebyshev_points(a, b, m + 1)]
    uniform = [a + (b - a) * Decimal(i) / REMEZ_SAMPLES for i in range(REMEZ_SAMPLES + 1)]
    clustered = [(a + b) / 2 - (b - a) / 2 * cos_series(PI * i / REMEZ_SAMPLES) for i in range(REMEZ_SAMPLES + 1)]
    samples = sorted(set(x if abs(x) > (b - a) / 10 ** 20 else Decimal(0) for x in uniform + clustered))
    targets = [tail(x) for x in samples]
    coefficients = None
    for _ in range(REMEZ_ROUNDS):
        matrix = [[power(x, e) for e in exponents] + [Decimal((-1) ** i)] for i, x in enumerate(points)]
        coefficients = solve(matrix, [tail(x) for x in points])[:m]
        errors = [t - polynomial(coefficients, exponents, x) for x, t in zip(samples, targets)]
        extrema = alternating(errors, sign_runs(errors), m + 1)
        if len(extrema) < m + 1:
            break
        points = [samples[j] for j in extrema]
    return coefficients


def rounded_error_log2(tail, a, b, exponents, coefficients):
    a, b = Decimal(a), Decimal(b)
    rounded = [Decimal(float(c)) for c in coefficients]
    worst = Decimal(0)
    for i in range(MEASURE_SAMPLES + 1):
        x = a + (b - a) * Decimal(i) / MEASURE_SAMPLES
        worst = max(worst, abs(tail(x) - polynomial(rounded, exponents, x)))
    return float(worst.ln() / LN2)


def fitted(name, tail, a, b, exponents, budgets):
    coefficients = remez(tail, a, b, exponents)
    measured = rounded_error_log2(tail, a, b, exponents, coefficients)
    if measured > budgets[name]:
        raise BudgetExceeded(f"{name}: rounded error 2^{measured:.2f} is over the budget 2^{budgets[name]}")
    return [float(c) for c in coefficients], measured


def bits_of(x):
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def float_of(bits):
    return struct.unpack("<d", struct.pack("<Q", bits))[0]


def rounded_to_bits(value, bits):
    exponent = math.frexp(float(value))[1]
    scale = Decimal(2) ** (bits - exponent)
    return Decimal(int((value * scale).to_integral_value())) / scale


def on_grid(value, exponent):
    scale = Decimal(2) ** exponent
    return Decimal(int((value * scale).to_integral_value())) / scale


def exactly_double(value):
    return Decimal(float(value)) == value


def trailing_zero_bits(x):
    mantissa = bits_of(x) & ((1 << 52) - 1)
    return 52 if mantissa == 0 else (mantissa & -mantissa).bit_length() - 1


def check(condition, message):
    if not condition:
        raise SystemExit(f"mathgen: self-check failed: {message}")


def exp_parts(budgets):
    half_step = LN2 / (2 * EXP_TABLE_SIZE)
    coefficients, measured = fitted("exp", exp_tail, -half_step, half_step, [2, 3, 4, 5], budgets)
    table = []
    for j in range(EXP_TABLE_SIZE):
        exact = (LN2 * j / EXP_TABLE_SIZE).exp()
        high = float(exact)
        table += [high, float(exact - Decimal(high))]
    check(table[0] == 1.0 and table[1] == 0.0, "exp T[0] = (1, 0)")
    step = LN2 / EXP_TABLE_SIZE
    step_hi = rounded_to_bits(step, SPLIT_BITS)
    check(exactly_double(step_hi) and trailing_zero_bits(float(step_hi)) >= 53 - SPLIT_BITS, "exp L_hi has 33 bits")
    overflow = float.fromhex(EXP_OVERFLOW_HEX)
    underflow = float.fromhex(EXP_UNDERFLOW_HEX)
    largest = Decimal(float.fromhex("0x1.fffffffffffffp1023"))
    largest_ulp = Decimal(2) ** 971
    with localcontext() as ctx:
        ctx.Emax, ctx.Emin = 999999, -999999
        check(Decimal(overflow).exp() < largest + largest_ulp / 2, "exp of the overflow threshold is finite")
        check(Decimal(math.nextafter(overflow, math.inf)).exp() >= largest + largest_ulp / 2, "exp past the threshold overflows")
        smallest = Decimal(2) ** -1074
        check(Decimal(underflow).exp() > smallest / 2, "exp of the underflow threshold rounds to the smallest subnormal")
        check(Decimal(math.nextafter(underflow, -math.inf)).exp() <= smallest / 2, "exp past the threshold rounds to zero")
    constants = [
        ("EXP_INV", float(EXP_TABLE_SIZE / LN2)),
        ("EXP_L_HI", float(step_hi)),
        ("EXP_L_LO", float(step - step_hi)),
        ("EXP_C2", coefficients[0]),
        ("EXP_C3", coefficients[1]),
        ("EXP_C4", coefficients[2]),
        ("EXP_C5", coefficients[3]),
        ("EXP_MAX_INPUT", overflow),
        ("EXP_MIN_INPUT", underflow),
    ]
    return constants, [("exp_table", table)], {"exp": measured}


def log_parts(budgets):
    rows = []
    worst_remainder = Decimal(0)
    for i in range(LOG_TABLE_SIZE):
        low = Decimal(float_of(LOG_OFFSET + (i << LOG_STEP_SHIFT)))
        high = Decimal(float_of(LOG_OFFSET + ((i + 1) << LOG_STEP_SHIFT)))
        holds_one = low <= 1 < high
        invc = Decimal(1) if holds_one else rounded_to_bits(2 / (low + high), LOG_INVC_BITS)
        worst_remainder = max(worst_remainder, abs(low * invc - 1), abs(high * invc - 1))
        logc = -invc.ln()
        logc_hi = on_grid(logc, LOG_GRID_EXPONENT)
        check(exactly_double(invc) and exactly_double(logc_hi), f"log entry {i} is exact")
        if holds_one:
            check(invc == 1 and logc == 0, "the log entry that holds 1 has invc = 1 and logc = 0")
        rows.append((invc, logc_hi, logc - logc_hi))
    ln2_hi = on_grid(LN2, LOG_GRID_EXPONENT)
    check(abs(ln2_hi) * 1075 + max(abs(r[1]) for r in rows) < 2 ** 11 and ln2_hi * 2 ** LOG_GRID_EXPONENT == int(ln2_hi * 2 ** LOG_GRID_EXPONENT), "the log grid keeps every sum below 2^53 units")
    bound = worst_remainder * Decimal("1.0001")
    coefficients, measured = fitted("log", log_tail, -bound, bound, [2, 3, 4, 5, 6], budgets)
    table = [float(v) for row in rows for v in row]
    constants = [
        ("LOG_LN2_HI", float(ln2_hi)),
        ("LOG_LN2_LO", float(LN2 - ln2_hi)),
    ] + [(f"LOG_C{k + 2}", c) for k, c in enumerate(coefficients)]
    return constants, [("log_table", table)], {"log": measured, "log largest |r|": float(worst_remainder)}


def trig_parts(budgets):
    largest = (PI / 4 + Decimal("1e-6")) ** 2
    sine, sin_measured = fitted("sin", sin_tail, 0, largest, [1, 2, 3, 4, 5, 6], budgets)
    cosine, cos_measured = fitted("cos", cos_tail, 0, largest, [2, 3, 4, 5, 6, 7], budgets)
    half_pi = PI / 2
    p1 = rounded_to_bits(half_pi, SPLIT_BITS)
    check(exactly_double(p1) and trailing_zero_bits(float(p1)) >= 53 - SPLIT_BITS, "P1 has 33 bits")
    pio2_hi = Decimal(float(half_pi))
    with localcontext() as ctx:
        ctx.prec = PI_DIGITS
        scaled = int((2 / PI * Decimal(2) ** (64 * TWO_OVER_PI_WORDS)).to_integral_value(rounding=ROUND_FLOOR))
        words = [(scaled >> (64 * (TWO_OVER_PI_WORDS - 1 - i))) & ((1 << 64) - 1) for i in range(TWO_OVER_PI_WORDS)]
        rebuilt = Decimal(sum(w << (64 * (TWO_OVER_PI_WORDS - 1 - i)) for i, w in enumerate(words))) / Decimal(2) ** (64 * TWO_OVER_PI_WORDS)
        check(0 <= 2 / PI - rebuilt < Decimal(2) ** -(64 * TWO_OVER_PI_WORDS), "the 2/pi words reproduce 2/pi to 1,280 bits")
    signed_words = [w - (1 << 64) if w >= 1 << 63 else w for w in words]
    constants = [
        ("TRIG_INV", float(2 / PI)),
        ("TRIG_P1", float(p1)),
        ("TRIG_P2", float(half_pi - p1)),
        ("PIO2_HI", float(pio2_hi)),
        ("PIO2_LO", float(half_pi - pio2_hi)),
    ] + [(f"SIN_S{k + 1}", c) for k, c in enumerate(sine)] + [(f"COS_C{k + 1}", c) for k, c in enumerate(cosine)]
    return constants, [("two_over_pi_words", signed_words)], {"sin": sin_measured, "cos": cos_measured}


def atan_parts(budgets):
    small_largest = (Decimal(15) / 128 + Decimal("1e-4")) ** 2
    small, small_measured = fitted("atan small", atan_tail, 0, small_largest, list(range(1, 8)), budgets)
    reduced_largest = (Decimal(1) / 128 + Decimal("1e-6")) ** 2
    reduced, reduced_measured = fitted("atan table", atan_tail, 0, reduced_largest, [1, 2, 3], budgets)
    table = []
    for j in range(ATAN_TABLE_LAST + 1):
        exact = atan_series(Decimal(j) / ATAN_TABLE_LAST)
        high = float(exact)
        table += [high, float(exact - Decimal(high))]
    constants = [
        ("ATAN_PI_HI", float(PI)),
        ("ATAN_PI_LO", float(PI - Decimal(float(PI)))),
    ] + [(f"ATAN_S{k + 1}", c) for k, c in enumerate(small)] + [(f"ATAN_D{k + 1}", c) for k, c in enumerate(reduced)]
    return constants, [("atan_table", table)], {"atan small": small_measured, "atan table": reduced_measured}


def generate(budgets):
    constants, tables, measured = [], [], {}
    for parts in (exp_parts, log_parts, trig_parts, atan_parts):
        more_constants, more_tables, more_measured = parts(budgets)
        constants += more_constants
        tables += more_tables
        measured.update(more_measured)
    return constants, tables, measured


def zontan_float(x):
    text = repr(x)
    if "e" in text and "." not in text.split("e")[0]:
        mantissa, exponent = text.split("e")
        text = f"{mantissa}.0e{exponent}"
    return text


def zontan_source(constants, tables):
    lines = []
    for name, value in constants:
        lines.append(f"const {name}: Float = {zontan_float(value)}")
    for name, values in tables:
        element = "Int" if isinstance(values[0], int) else "Float"
        text = [str(v) if element == "Int" else zontan_float(v) for v in values]
        lines.append("")
        lines.append(f"fn {name}() -> List[{element}] {{")
        lines.append("    [")
        for start in range(0, len(text), 4):
            lines.append("        " + ", ".join(text[start:start + 4]) + ",")
        lines.append("    ]")
        lines.append("}")
    return "\n".join(lines) + "\n"


def c_header(constants, tables):
    lines = ["#include <stdint.h>"]
    for name, value in constants:
        lines.append(f"static const double {name} = {value.hex()};")
    for name, values in tables:
        if isinstance(values[0], int):
            body = ", ".join(f"0x{v & ((1 << 64) - 1):016x}ULL" for v in values)
            lines.append(f"static const uint64_t {name.upper()}[] = {{{body}}};")
        else:
            body = ", ".join(v.hex() for v in values)
            lines.append(f"static const double {name.upper()}[] = {{{body}}};")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Generate lib/runtime_math.zt")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--c", dest="header")
    options = parser.parse_args()
    try:
        constants, tables, measured = generate(BUDGETS)
    except BudgetExceeded as problem:
        raise SystemExit(f"mathgen: {problem}")
    source = zontan_source(constants, tables)
    if options.header:
        Path(options.header).write_text(c_header(constants, tables))
    if options.check:
        if not OUT.exists() or OUT.read_text() != source:
            raise SystemExit(f"mathgen: {OUT.relative_to(ROOT)} differs from the generator; run python3 tools/mathgen.py")
        print("mathgen: lib/runtime_math.zt is current")
        return
    OUT.write_text(source)
    for name, value in measured.items():
        print(f"mathgen: {name}: {f'2^{value:.2f}' if value < 0 else value}")


if __name__ == "__main__":
    main()

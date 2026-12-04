# Note: S7, the runtime math routines and the file-scope walk

Stage S7 of [sources](../sources.md) §10. Written 2026-11-24 by the note session (branch `s7`, from main 5952550).
Implementation sessions read this note, the sources of §2 and Zontan's own code; they never open the material listed
under "Not opened".

## 1. Scope and API

Two independent parts of `lib/runtime.zt` are rewritten; everything else in the file stays.

**Math.** Five runtime entry points, reached from the prelude's `exp`, `log`, `sin`, `cos` and `atan2` (listed in
`lib/runtime_roots`; `compiler/ir.zt` names them at lines 167-168 and 218). Signatures stay:

```
pub fn exp_float(x: Float) -> Float
pub fn log_float(x: Float) -> Float
pub fn sin_float(x: Float) -> Float
pub fn cos_float(x: Float) -> Float
pub fn atan2_float(y: Float, x: Float) -> Float
```

The promise stays as written (`lib/doc/prelude.md` lines 132-135, SPEC line 282): within one unit in the last place
of the exact result on every target; `log` of a negative number is NaN; `log(0.0)` is `-inf`. No SPEC or doc text
changes. Two properties are added, tested and not documented for agents: the same bits on every target (macOS and
Linux arm64, x86-64, wasm; `tests/native/math_bits.zt` already pins this), and exact symmetry
(`sin(-x) == -sin(x)`, `cos(-x) == cos(x)`, `atan2(-y, x) == -atan2(y, x)`, bit for bit).

**Finding: today's routines break the promise** (§4, measured against an exact oracle): `sin` up to 1.38 ulp on
[-100, 100], `cos` 1.46 ulp on the bench grid, `atan2` 1.45 ulp on the unit square, and `sin`/`cos` off by hundreds
to 26,966 ulp for large arguments and near multiples of pi/2. Go's math (the source of the port) behaves the same;
commit f12f37a compared the port against Go, not against exact values. S7 fixes this.

`pow_float` is Zontan's own and stays; it calls none of the five. Of the helpers in the port region, three are shared
and stay: `exponent_field` (used by `to_fixed`), `unsigned_less` and `shifted_left`; `is_nan` sits outside the region.
Deleted at the switch (names only, from `grep -n '^(pub )?fn '`): `positive_infinity`, `quiet_nan`, `is_infinite`,
`with_exponent_field`, `scaled_by_power_of_two`, `exp_float`, `log_float`, `wide_product`, `shifted_right`,
`four_over_pi_bits`, `huge_octant`, `octant_of`, `sine_series`, `cosine_series`, `sin_float`, `cos_float`,
`atan_series`, `atan_positive`, `atan_float`, `with_sign_of`, `atan2_float`. Delete by the line ranges of that
listing without printing the bodies; the new entry points replace them.

**Walk.** `walk(policy: Policy, scope: Scope, path: Str, op: Int) -> Reached`, called by `walked` and `reaches_dir`,
keeps its signature and its verdicts (§5.6). Replaced: `walk`, `free_walk`, `go_walk`, `final_op`, `climbed`,
`dot_dot_run`, `followed_link`, `may_be_link`, `request_parts`, `path_parts`, `link_parts`, and `opened_dir` (its role
matches `rootOpenDir`, one of the three ported Go functions named in `tools/third_party_files.txt`; it is rewritten
from `openat(2)` with its signature kept, not read). Kept (shared primitives and the root, scope, tail and shortcut
code of capabilities §4.3, written for Zontan's grants, which Go does not have): `link_target`, `close_dir`,
`same_dir`, `status_at`, `directory_flags`, `search_flags`, `open_flags`, `without_trailing_slashes`, `entry_of`,
`root_at`, `entered_root`, `missing_root`, `granted_root`, `unrestricted_at`, `restricted_at`, `start_climbs`,
`has_restricted`, `open_hows`, `scope_of`, `with_scopes`, `within_tail`, `within_tails`, `opens_file`, `open_how`,
`beneath_open`, `quick_open_fits` and every `checked_*` entry point. Denial texts do not change.

Data classes: every input is public. Neither part handles secrets; both may branch on data.

## 2. Sources

Read in this session:

- `go doc os.Root`, `go doc os.OpenInRoot` (Go 1.26.5): links are followed but must not reference a location outside
  the root, absolute links are not allowed, `..` may not leave the root, filesystem boundaries are not checked.
- macOS `open(2)` (Darwin 25.6) and `sys/fcntl.h`, `sys/errno.h` of the SDK: `O_RESOLVE_BENEATH` (0x1000, "path
  resolution must not escape the directory associated with the fd", `ENOTCAPABLE` 107), `O_NOFOLLOW_ANY` (0x20000000).
- Zontan: SPEC line 282, `lib/doc/prelude.md` 132-135, `docs/sources.md`, `docs/capabilities.md` §4.3 and the stage
  log, `docs/direction.md` §6.5, `docs/goals.md` gap 13, `bench/perf/README.md` "Math routines",
  `bench/perf/limits/math.zt` and `run.py`, `tests/native/math_bits.zt`, `tests/capabilities/` (the `scope_*` programs,
  commands, expected output and the `tree` fixture), `tests/golden.sh`, `compiler/inline.zt` (`MAX_INLINED_INSTS` =
  32), `compiler/codegen.zt` (`OMake` static enums through `static_enum_words`, `site_table`, `OStr`, `OBytes`),
  `compiler/arm64.zt` (`data_words`, `adr_data`), `compiler/wasm_codegen.zt` (word builtins: no `mul_high`),
  `tools/embed.zt`, `tools/third_party_check.sh`, `tools/third_party_files.txt`, `tools/upstream_sources.txt`,
  `THIRD_PARTY.md`, commit messages 5a3d3ec and f12f37a, `lib/runtime.zt` 2170-2215 (`file_length`, `read_opened`).
- `lib/runtime.zt` inside the two replaced regions (math, lines 927-1200; walk, about 6292-7290): function names and
  signatures only, and the call sites of those names outside the regions.

Cited by section (the implementation sessions read these before writing the matching code):

- Tang, "Table-driven implementation of the exponential function in IEEE floating-point arithmetic", ACM TOMS 15(2),
  1989: the 2^(j/N) table as leading and trailing parts, the additive reduction, the error analysis. We take N = 128.
- Tang, "Table-driven implementation of the logarithm function in IEEE floating-point arithmetic", ACM TOMS 16(4),
  1990: breakpoints, a table of logarithms with a short polynomial on a small remainder.
- Cody and Waite, *Software Manual for the Elementary Functions*, 1980: additive reduction with the constant split so
  that `k * C1` is exact.
- Payne and Hanek, "Radian reduction for trigonometric functions", SIGNUM Newsletter 18(1), 1983; Ng, "Argument
  reduction for huge arguments: good to the last bit", Sun Microsystems, 1992 (how many bits of 2/pi a binary64
  argument needs).
- Muller, *Elementary Functions: Algorithms and Implementation*, 3rd ed., 2016: chapter 3 (the Remez exchange),
  chapter 11 (range reduction, the worst cases near multiples of pi/2: no binary64 lies closer than about 2^-61 to a
  multiple of pi/2), chapter 2 (error-free transforms).
- Dekker, "A floating-point technique for extending the available precision", Numer. Math. 18, 1971 (Fast2Sum, the
  exact product by splitting); Knuth, TAOCP vol. 2 §4.2.2 (TwoSum); Veltkamp splitting.
- IEEE 754-2019 §9.2 and ISO C Annex F (F.10.1.4 `atan2`, F.10.1.5 `cos`, F.10.1.6 `sin`, F.10.3.1 `exp`, F.10.3.7
  `log`): special values.
- Linux `openat2(2)` (`RESOLVE_BENEATH`, `RESOLVE_NO_MAGICLINKS`, `EXDEV`, `ENOSYS`), `path_resolution(7)` (`..`, the
  link limit of 40), `symlink(7)`; POSIX `openat`. Stage 2 already used these.
- Warren, *Hacker's Delight* 2nd ed. §8-2 (the high word of a 64 x 64 product from 32-bit halves), for the wasm
  lowering of `mul_high`.

Not opened, by anyone in this stage: Go's `math` package source (including `exp.go`, `log.go`, `sin.go`,
`trig_reduce.go`, `atan.go`, `atan2.go` and the assembly files), Go's `os.Root` source (`root*.go`,
`internal/syscall`), FreeBSD msun, Cephes, fdlibm, glibc and musl libm, ARM's optimized-routines, CORE-MATH, SLEEF,
the Rust `libm` crate, Apple's libm (not disassembled); Zontan's bodies of the replaced functions. Upstream code ran
only as binaries: Go's math and `os.Root`, Apple's libm and glibc's through C and Rust programs, and today's Zontan
routines and walk.

Slip, recorded: one early grep of `lib/runtime.zt` for `float_from_bits` printed four lines of the port (928, 932,
944, 983): the infinity and NaN bit patterns, the write of an exponent field, and exp's final scaling by
`float_from_bits(shl(k + 1023, 52))`. They are the standard IEEE encodings and the standard power-of-two scaling, which
§5.1 uses with its own subnormal handling. Every later grep excluded the two regions.

## 3. Survey and choice

From documentation, papers, black-box timings and our own prototypes. The prototypes are scratch C (clang -O2,
`-ffp-contract=off` unless noted), written in this session from the references of §2; coefficients came from our
Remez script. Times are seconds for 40,000,000 calls of the `bench/perf/limits/math.zt` loop on the M4 Pro (best of
5); accuracy is the maximum error in ulp against the oracle of §7 over the input sets of §4.

| Implementation | Documented approach | exp / sin / cos / log / atan2, macOS | Max ulp (sin; all sets) |
|---|---|---|---|
| Apple libm (macOS 26) | none published | 0.080 / 0.098 / 0.093 / 0.083 / 0.192 | 0.79 (sin), <= 0.81 everywhere |
| glibc (container) | manual's error table only | §4 | not measured |
| Go 1.26.5 `math` | package docs give special cases only; `THIRD_PARTY.md` names FreeBSD msun and Cephes | 0.148 / 0.130 / 0.126 / 0.137 / 0.177 | 1.33 (sin), 868 near multiples of pi/2 |
| Zontan today (the port of Go's) | the same algorithm, no fusion | 0.176 / 0.180 / 0.179 / 0.182 / 0.254 | 1.38 (sin), 26,966 (cos) near multiples |
| Our prototypes, no fusion | §5 | 0.095 / 0.133 / 0.132 / 0.124 / 0.169 | 0.745; exp 0.506, log 0.500, cos 0.718, atan2 0.592 |
| Our prototypes, fusion on | §5 | 0.087 / 0.160 / 0.160 / 0.102 / 0.136 | not gated |

Picked, per function (design in §5):

- **exp**: Tang's table method, N = 128, the table as `T_hi + T_lo`, a degree-5 polynomial (four coefficients,
  minimax error 2^-65.4), the shift trick for `k`.
- **log**: a 128-entry table of `(invc, logc_hi, logc_lo)` with an exact reduction without fusion: `invc` has 20
  bits and the argument is split at 33 bits, so `zhi * invc - 1` is exact; Fast2Sum twice; five coefficients
  (2^-66.9 on the table's largest remainder, 0.0039).
- **sin, cos**: two-piece Cody-Waite (`P1` with 33 bits) for `2^-27 <= |x| < 2^19` when the remainder is not too
  small for it; Payne-Hanek with a 192-bit window of 2/pi bits otherwise. Kernels on [-pi/4, pi/4] with the remainder
  as a double-double: sin to r^13 (six coefficients, 2^-57.4), cos to r^14 (six, 2^-59.9). The fast path is a leaf;
  every rare case is one call to a separate function.
- **atan2**: one division `t = num / den` after ordering the operands; `t < 1/8`: an odd polynomial in t (eight
  coefficients, 2^-63.8 with seven) plus the division's exact residual; otherwise a 65-entry table of `atan(j/64)`
  as hi + lo and a degree-7 odd polynomial in `d = (num - c den) / (den + c num)` (three coefficients, 2^-65.9);
  the octant constants added by Fast2Sum.
- **Static tables**: a compiler step makes a list literal of constants static data when every use only reads it
  (§5.5). The tables total about 6.2 KB.
- **Coefficients and tables**: `tools/mathgen.py`, a dev-only Python script (standard library only: `decimal`)
  that runs Remez, rounds, verifies each error budget, builds the tables and writes `lib/runtime_math.zt`; `--check`
  regenerates into memory and compares byte for byte (§5.7).

Not picked:

- **exp without a table** (degree 12, eleven coefficients, 2^-60.4): 0.93 ulp on the bench grid, too close to the
  promise, and 0.109 s against the table's 0.095.
- **exp with N = 64**: 0.515 ulp and half the table, but its polynomial has 2^-59.4, six bits less margin than N = 128
  for 1 KB.
- **log reduced with a fused multiply-add** (`r = fma(z, invc, -1)` is exact): out by direction §6.5. The split at 33
  bits is the price, measured as part of the fusion share (0.124 s against 0.102 s fused).
- **log by `u = 2f / (2c + f)`** (Tang's division form): a division per call.
- **sin and cos with a table of sin and cos at j/64** (`sin(a + r) = sin a cos r + cos a sin r`): shorter
  polynomials, but two of them plus four table loads and the products; kept as the lever if the bar misses (§4).
- **Three-piece Cody-Waite for larger arguments**: the two-piece form already covers |x| < 2^19, and Payne-Hanek
  handles the rest at a cost that only large arguments pay.
- **atan2 by one polynomial on [0, 1]**: degree above 20 for the same accuracy.
- **A generator in Zontan** (as `tools/fieldgen.zt` is for fields): Remez and the oracle need 50-digit and up to
  1,300-digit arithmetic; Python's `decimal` has it, Zontan's std does not. Python already runs in verify
  (`tools/tls_vectors.py --check`), and the script ships nothing.
- **Tables as `Bytes` literals**: the runtime also compiles for wasm, which has no `Bytes`.

## 4. Bars and ceilings

Measured 2026-11-24 on the M4 Pro under `nice -n 10`: `bench/perf/limits/run.py math` gained C (clang -O2, the
platform libm) and Rust (`-C opt-level=3`) rows in this commit; container: the same four programs built inside
`zontan-resources` (linux-arm64, glibc and musl), best of 5, 40,000,000 calls, seconds.

macOS:

| | exp | sin | cos | log | atan2 | all five |
|---|---|---|---|---|---|---|
| C, Apple libm | 0.080 | 0.098 | 0.093 | 0.083 | 0.192 | 0.428 |
| Rust (calls Apple libm) | 0.075 | 0.099 | 0.096 | 0.084 | 0.198 | 0.437 |
| Go | 0.148 | 0.130 | 0.126 | 0.137 | 0.177 | 0.627 |
| Go, fusion off | 0.152 | 0.158 | 0.149 | 0.160 | 0.179 | 0.680 |
| Zontan today | 0.176 | 0.180 | 0.179 | 0.182 | 0.254 | 0.849 |
| **Gate** (best std-only) | **0.075** | **0.098** | **0.093** | **0.083** | **0.177** | |

Linux arm64 container (`zontan-resources`, load under 4):

| | exp | sin | cos | log | atan2 | all five |
|---|---|---|---|---|---|---|
| C, glibc (static) | 0.068 | 0.150 | 0.156 | 0.072 | 0.201 | 0.546 |
| Rust, glibc | 0.078 | 0.159 | 0.158 | 0.082 | 0.225 | 0.489 |
| Rust, musl | 0.078 | 0.191 | 0.171 | 0.084 | 0.252 | 0.675 |
| Go | 0.174 | 0.140 | 0.132 | 0.165 | 0.176 | 0.799 |
| Go, fusion off | 0.179 | 0.169 | 0.156 | 0.178 | 0.191 | 0.812 |
| Zontan today | 0.186 | 0.185 | 0.178 | 0.179 | 0.256 | 0.849 |
| **Gate** (best std-only) | **0.068** | **0.140** | **0.132** | **0.072** | **0.176** | |

Accuracy, maximum ulp against the oracle, 4,000 inputs per set (sets in §7):

| Function | Set | Zontan today | Go | Apple libm | Prototype |
|---|---|---|---|---|---|
| exp | wide [-745, 709.7] | 0.860 | 0.860 | 0.501 | 0.506 |
| exp | bench grid | 0.890 | 0.890 | 0.505 | 0.505 |
| log | [0.5, 2] | 0.721 | 0.721 | 0.500 | 0.500 |
| log | bench grid | 0.729 | 0.728 | 0.501 | 0.500 |
| sin | [-100, 100] | **1.375** | 1.332 | 0.786 | 0.703 |
| sin | huge (2^29..2^1023) | **313.0** | 313.0 | 0.654 | 0.726 |
| sin | near k pi/2, k < 2^20 | **2289.4** | 868.4 | 0.500 | 0.500 |
| sin | bench grid | **1.378** | 1.378 | 0.742 | 0.710 |
| cos | [-pi/4, pi/4] | **1.229** | 1.128 | 0.794 | 0.676 |
| cos | huge | **200.4** | 200.4 | 0.619 | 0.629 |
| cos | near k pi/2, k < 2^20 | **26965.8** | 4819.8 | 0.501 | 0.499 |
| cos | bench grid | **1.457** | 1.457 | 0.811 | 0.715 |
| atan2 | unit square | **1.454** | 1.297 | 0.718 | 0.592 |
| atan2 | y/x just above 2^-k | **1.366** | 1.366 | 0.516 | 0.516 |
| atan2 | bench grid | **1.211** | 1.211 | 0.690 | 0.690 |

Go with fusion off prints the same bits as Zontan today on every set but `sin`/`cos` near multiples of pi/2 (where
fusion changes the reduction's rounding). The prototype maxima over all sets and larger sweeps (8,000-20,000 per set):
exp 0.506, log 0.500, sin 0.745, cos 0.718, atan2 0.592. The exp prototype called libm for its slow path, so its
subnormal-result row is not ours; §7 measures the Zontan one.

Bars (sources.md §7.1; gated on macOS and in the container):

| Bar | Gate | Estimate (§7) |
|---|---|---|
| Accuracy | every set below 1 ulp (the promise); target <= 0.8 | 0.51 / 0.75 / 0.72 / 0.50 / 0.59 (prototypes) |
| Specials | IEEE 754 §9.2 and C Annex F, bit for bit (§6) | as designed |
| Same bits on every target | `math_bits` and the sets' digests equal on macOS, Linux arm64, x86-64, wasm, `--no-opt` | no fusion, no target-specific path |
| Time per call, each function | <= 1.0x the gate on each host | all five miss, 1.17-2.2x (§7); all beat today's routines, 0.66-0.93x |
| Allocations | none per call | none (scalars and static tables) |
| Code and tables, stripped arm64 | below the port's (measured by the implementation session: `math.zt` built with and without calls) | tables 6.2 KB more, polynomial code shorter |
| Build | `build bench/perf/limits/math.zt` below the port's, same session | about equal |
| Merge condition | no worse than the port on every row above | met on time by the estimates; the port fails accuracy |

Expected misses, recorded before writing (sources.md §7.2 classifies them after). Each miss splits three ways with
the C prototypes: fusion (prototype fused against unfused), compiler gap (Zontan against the unfused prototype: same
algorithm, same bits) and the algorithm's remainder (unfused prototype against the gate). From §7's measurements:

- **Compiler gap, the largest share**: Zontan runs the same sin, cos and exp fast paths 1.28-1.31x slower than clang
  -O2 on macOS and 1.34-1.57x in the container. It becomes a goal 4 gap entry (straight-line float code) with M5's
  profile; S7 does not wait for it.
- **Fusion**: exp 1.10x, log 1.22x, atan2 1.24x (unfused prototype against fused); sin and cos none (the fused build
  was slower, 0.160 against 0.133).
- **Algorithm's remainder against the gate**: Apple's libm publishes nothing about its algorithms; against it, the
  unfused prototypes stand at 1.28x (exp), 1.49x (log), 1.38-1.42x (sin, cos); against glibc in the container, 1.16x
  (exp). Against Go's sin and cos in the container the C prototypes are faster (0.122 against 0.140).

Levers if a remainder is to be closed: sin and cos by a table of sin and cos at j/64 (§3); log by a 256-entry table
and four coefficients; exp none known short of fusion.

**Walk bars**:

| Bar | Gate |
|---|---|
| Verdicts | identical to today's on macOS and Linux for every case and operation of the verdict matrix (§7) |
| `bench/perf/scoped_reads`, container, hyperfine 30 runs | <= today's, same session (stage 2: 60.1 ms with `--allow-read=./orders`, 1.05x no policy) |
| `bench/perf/scoped_reads`, macOS | <= today's, same session (not measured at stage 2; the walk session measures the baseline first) |
| System calls per scoped read, container (`strace -f -c`) | <= today's |
| Code, stripped arm64 | `scope_read.zt` built: below today's |

## 5. Design

All routines run without fused multiply-add (direction §6.5): every product is rounded, then every sum. Polynomials
use Estrin's scheme where a Horner chain would be latency-bound. Constants and tables come from `lib/runtime_math.zt`
(§5.7). The fast path of each function is straight-line code with integer range tests on the bits; specials and
rare inputs leave through one call to a separate `*_rare` function, so the fast path stays a leaf without a frame
(the C prototype of sin went from 0.146 s to 0.133 s when its rare path left `reduce` this way).

### 5.1 exp

- Fast path: `2^-54 <= |x| < 2^9` (exponent field 0x3c9..0x407). `kd = x * (128 / ln 2) + 0x1.8p52`; `ki` = its
  bits; `kd -= 0x1.8p52`. `r = (x - kd * L_hi) - kd * L_lo` with `L_hi` = ln 2 / 128 rounded to 33 bits (so
  `kd * L_hi` is exact for |k| < 2^20). `j = ki & 127`, `m = ki >> 7` (arithmetic, on the low 52 bits sign-extended).
  `p = r + r^2 ((c2 + r c3) + r^2 (c4 + r c5))`; `y = T_hi[j] + (T_lo[j] + T_hi[j] p)`; result `y * 2^m` with
  `2^m` built from its exponent field.
- Rare path: NaN returns `x + x`; `+inf` returns `+inf`; `-inf` returns `+0`; `|x| < 2^-54` returns `1.0 + x`;
  `x > 0x1.62e42fefa39efp9` (709.78) returns `+inf`; `x < -0x1.74910d52d3052p9` (-745.13) returns `+0`; otherwise the
  fast computation with the scaling split: for `m > 1023` the result is `(y * 2^(m - 1)) * 2`; for results below
  2^-1022 it is `(y * 2^(m + 64)) * 2^-64`, one rounding into the subnormal range (worst case 0.5 ulp of the
  subnormal plus y's error relative to it; the sweep's subnormal set holds it below 0.8).
- Table: `T_hi[j]` = 2^(j/128) rounded, `T_lo[j]` = (2^(j/128) - `T_hi[j]`) rounded; `T[0] = (1, 0)`. 2 KB.

### 5.2 log

- Fast path: x positive, normal, finite (`ix - 2^52 < 0x7ff0000000000000 - 2^52`, unsigned).
  `tmp = ix - 0x3fe5f00000000000`; `i = (tmp >> 45) & 127`; `k = tmp >> 52` (arithmetic); `iz = ix - (tmp &
  0xfff0000000000000)`, so `z` lies in [0x1.5fp-1, 0x1.5fp0). `zhi` = `z` rounded to 33 bits (`(iz + 2^19) & ~(2^20
  - 1)`), `zlo = z - zhi` (exact). `rhi = zhi * invc - 1` (exact: 33 + 20 bits), `rlo = zlo * invc`, `r = rhi + rlo`.
  `w = k * Ln2_hi + logc_hi` (exact: both on the 2^-42 grid, |w| < 745). Fast2Sum `(w, rhi)` -> `(hi, e)`; Fast2Sum
  `(hi, rlo)` -> `(s, e2)`; `q` = five coefficients in `r` (Estrin), `p = r^2 (-1/2 + r q)`; result
  `s + ((((e + e2) + k * Ln2_lo) + logc_lo) + p)`. The second Fast2Sum is what took the prototype from 0.735 to 0.500
  ulp near 1.
- Table, 128 entries for `c` across [0x1.5fp-1, 0x1.5fp0) in steps of 2^-7: `invc` = 1/c rounded to 20 bits, with
  `invc = 1` exactly for the entry that holds 1 (then `log(1) = +0` exactly and inputs near 1 keep full relative
  accuracy); `logc = -log(invc)` (exact value of the rounded `invc`), `logc_hi` on the 2^-42 grid, `logc_lo` the
  rounded rest; `Ln2_hi` on the 2^-42 grid, `Ln2_lo` the rest. 3 KB. The generator records the largest |r| (0.0039)
  and fits the polynomial on it.
- Rare path: `x == 0` (either sign) returns `-inf`; `x < 0` or NaN returns NaN (`x - x` / `(x - x) / 0.0` as the
  quiet NaN; the NaN's sign is not promised); `+inf` returns `+inf`; a subnormal x runs the fast path on `x * 2^52`
  with `k - 52`.

### 5.3 sin and cos

- Fast path: `2^-27 <= |x| < 2^19`. `kd = x * (2/pi) + 0x1.8p52`, `ki` = bits, `kd -= 0x1.8p52`; `t = x - kd * P1`
  (exact: `P1` = pi/2 rounded to 33 bits, |k| < 2^19); `c = kd * P2` (`P2` = pi/2 - `P1` rounded); `rh = t - c`,
  `rl = (t - rh) - c`. If `|rh| < |kd| * 2^-26` the reduction has lost too much relative accuracy: rare path.
  Quadrant `q = (ki + cosine) & 3`, `cosine` 0 for sin and 1 for cos; `q & 1` picks the kernel, `q & 2` negates.
- `|x| < 2^-27`: sin returns x, cos returns 1 (the cubic and quadratic terms are below half an ulp).
- Kernels on |r| <= pi/4 (plus the reduction's slack): sin `rh + (rh z P(z) + rl (1 - z/2))` with
  `P = s1 + z s2 + ... + z^5 s6` by Estrin; cos `w + ((1 - w) - hz + (z^2 Q(z) - rh rl))` with `hz = z/2`,
  `w = 1 - hz`, `Q = c1 + ... + z^5 c6`. Both are even or odd in `(rh, rl)` exactly, so the symmetries hold bit for
  bit.
- Rare path: NaN and infinities return `x - x` (NaN); otherwise Payne-Hanek: `x = m 2^e` with a 53-bit `m`; skip the
  bits of 2/pi that only contribute multiples of 4 (start bit `max(e - 3, 0)`), take 192 bits from the 20-word table
  of 2/pi (1,280 bits, enough for e up to 971), multiply by `m` with `mul_high` and `wrapping_mul` into four words,
  read the quadrant from the top two integer bits, the fraction from the next 128 (negated with a rounding of the
  quadrant when it is above one half), normalise with `leading_zeros`, convert to a double-double `(d1, d2)`, multiply
  by pi/2 as `(PIO2_hi, PIO2_lo)` with Dekker's product, Fast2Sum to `(rh, rl)`, then the kernels. The window keeps
  at least 75 significant bits after the worst cancellation (about 2^-61, Muller chapter 11).
- Tables: 20 words of 2/pi (160 bytes).

### 5.4 atan2

- Fast path: both operands normal and finite, exponents differing by less than 60. `swap = |y| > |x|`; `num, den` =
  the smaller and larger magnitude; `inv = 1 / den`, `t = num * inv` (`t` in [0, 1]); `j = round(64 t)`.
- `j < 8`: `t_lo = ((num - p) - e) * inv` where `p + e = t * den` exactly (Veltkamp split by masking the low 27 bits);
  `a = t + (t_lo + t z Q(z))`, `z = t^2`, `Q` eight coefficients by Estrin.
- `j >= 8`: `c = j / 64`; `n = (num - c * den_hi) - c * den_lo` (the first subtraction is exact, both products are
  exact: `c` has 7 bits); `d = n / (den + c * num)` (|d| <= 2^-7); `a = atan_hi[j] + (atan_lo[j] + (d + d z R(z)))`,
  `R` three coefficients.
- Octant: `k = 0, pi/2, pi, pi/2` and sign `+, -, -, +` for (x > 0, no swap), (x > 0, swap), (x < 0, no swap),
  (x < 0, swap); `s = K_hi + sign a_hi` by Fast2Sum (`|K_hi| >= |a_hi|` whenever `K_hi != 0`), then the low parts;
  the sign of y negates the result exactly.
- Rare path, C Annex F F.10.1.4: NaN in either operand returns NaN; `y = +-0`: `+-0` for `x > 0` or `x = +0`,
  `+-pi` for `x < 0` or `x = -0`; `x = +-0` (y nonzero): `+-pi/2` by the sign of y; `y = +-inf`: `+-pi/4` for
  `x = +inf`, `+-3pi/4` for `x = -inf`, `+-pi/2` for finite x; `x = +inf` (y finite): `+-0`; `x = -inf` (y finite):
  `+-pi`; subnormal operands: both scaled by 2^54 (exact, same ratio), then the fast path; exponents 60 or more apart:
  `t = num / den` alone (atan t = t within 2^-120 relative) through the octant step, so `atan2(tiny, 1)` is the
  correctly rounded quotient.
- Table: `atan(j/64)` as hi and lo for j = 0..64 (1,040 bytes).

### 5.5 Static constant lists (compiler)

Today a list literal is built on every call (IR `list[...]`), and `const` cannot hold a `List` (E0235). The runtime
needs read-only tables on arm64, x86-64 and wasm, so:

- A new IR operation, a constant list: the element type and the element words, produced by lowering when every
  element is a literal of `Int`, `Float` or `Bool`. It counts as one instruction for inlining, so a function that
  returns a table (`fn exp_table() -> List[Float] { [...] }`) inlines and `exp_table()[j]` becomes an address and a
  load.
- Codegen emits it as static data with the heap list's header and `STATIC_RC` (as `OMake` does for static enum values
  through `static_enum_words`, and `site_table` for strings): arm64 by `data_words` and `adr_data`, x86-64 through the
  translator's `adr_data`, wasm as a data segment (`data_words` in `wasm_rt.zt`).
- Only when every use reads: indexing, `len`, iteration. A literal that may be mutated, stored or passed to a
  consuming parameter lowers as today (the uniqueness analysis treats a literal as unshared, so a static one must never
  reach an in-place update).
- The range pass learns the constant length, so `table[2 * j + 1]` with `j = ki & 127` loses its bounds check.
- Agent programs gain too: a lookup table written as a literal inside a function stops allocating per call.

The same session adds the wasm lowering of `mul_high` (Hacker's Delight §8-2; Payne-Hanek needs it and `math_bits`
runs on wasm) and a dev-only switch `ZONTAN_RUNTIME_DIR=<dir>` that reads `runtime.zt` and `runtime_math.zt` from
`<dir>` instead of the embedded copies (as `ZONTAN_STD_DIR` does for std modules), for mutation runs without a
compiler rebuild per mutant.

### 5.6 The walk

What the probes of 2026-11-24 established (tree of `tests/capabilities/tree` plus the cases below, read through
`read_file` with `--allow-read=./t/data`; Go's `os.Root.Open` and the kernels' beneath modes on the same tree):

| Request beneath the root | Zontan today, macOS and Linux | Go 1.26 `os.Root` | macOS `O_RESOLVE_BENEATH` | Linux `RESOLVE_BENEATH` |
|---|---|---|---|---|
| `a.txt`, `sub/b.txt`, `sub/../a.txt`, `inside/b.txt`, `chain2/b.txt`, `sub/./b.txt`, `sub//b.txt`, `dotlink/a.txt` (`dotlink -> .`), `uplink/a.txt` (`-> sub/..`), `sub/deeper/../../a.txt`, `inside/../a.txt` | ok | ok | ok | ok |
| `out/s.txt` (`-> ../secret`), `sub/up` (`-> ../../secret/s.txt`), `abs/hosts` (`-> /etc`), `../secret/s.txt`, `sub/../../data/a.txt`, `outback` (`-> ../data/a.txt`), `absin` (absolute link to a file inside the root), `/etc/hosts` | denied | escapes | `ENOTCAPABLE` | `EXDEV` |
| `a2/a.txt`, `a2/b.txt` with `a2 -> b2/..`, `b2 -> sub/deeper` | not found, ok (`..` is physical: `a2` is `sub`) | same | same | same |
| `missing.txt`; `a.txt/`; `a.txt/x` | not found; not a directory | same | same | same |
| `loop` (`-> loop`) | too many links | same | same | same |
| chain of n links to `a.txt` | ok up to 40 | ok up to 8 | ok up to 32 | ok up to 40 |

So today's walk already resolves `..` physically after links, like the kernels and Go 1.26; capabilities §4.3's "one
difference left" (`..` lexical in Go) does not reproduce, and its sentence is corrected at the switch. The rewrite
keeps every verdict; the link limit stays 40 (Linux's), so the Linux shortcut and the walk agree, and on macOS a
kernel limit of 32 never decides.

The new walk, one engine for both phases of §4.3:

- State: a stack of open directory descriptors from the start directory (or `/`), a queue of pending components (the
  request's, with link targets pushed to its front), a link count, and `beneath` = the stack index of the root once
  the walk stands on one (none before).
- Each component: empty and `.` are skipped; `..` before a root opens the physical parent (`openat(top, "..")`, the
  kernel's answer; at `/` it stays); `..` beneath a root pops the stack, and popping the root's own entry is an escape;
  a name is opened with `O_NOFOLLOW` (directories with the directory flags, the last component with the operation's
  flags), and `ELOOP`/`ENOTDIR` on it means a link: `readlinkat` on the parent, count it (more than 40 is "Too many
  levels of symbolic links"), push its components; an absolute target restarts from `/` before a root and is an
  escape beneath one.
- After each directory is entered, its identity is compared with the roots' (`same_dir`, device and inode); a match
  sets `beneath`. The root shortcut (a root's parent directory and name) and the not-yet-existing tail stay as they
  are.
- The last component follows the operation's rules exactly as today (`final_op`'s cases): opens and status calls
  follow a final link; remove, make-directory and create-new act on the name itself; a trailing slash requires a
  directory. The verdict matrix decides any doubt: today's answer is the specification.
- Escapes are denied with today's message whatever exists outside. The check and the use stay the same system calls.
- Linux keeps the `openat2(RESOLVE_BENEATH | RESOLVE_NO_MAGICLINKS)` shortcut; its condition "the rest of the path has
  no `..`" can go, since both sides resolve `..` physically (the walk session confirms with the matrix in the
  container before dropping it). Any shortcut failure falls back to the walk, whose answer is returned.
- macOS lever, only if the macOS bench misses: the same shortcut with `openat(root, rest, flags |
  O_RESOLVE_BENEATH)`, enabled after one probe per run (`openat(root, "..", O_RDONLY | O_DIRECTORY |
  O_RESOLVE_BENEATH)` must fail with `ENOTCAPABLE`; an older kernel that ignored the flag would open the parent, and
  the shortcut then stays off for the run).

### 5.7 `tools/mathgen.py`

- **Input**: tables in the script: per function the approximated function, the interval, the exponents, the weight,
  the coefficient count and the error budget (exp 2^-65, log 2^-66, sin 2^-57, cos 2^-59.5, atan small 2^-63.5, atan
  table 2^-65.5); the table parameters (exp N = 128, log 128 entries from 0x3fe5f00000000000 in steps of 2^-7 with a
  20-bit `invc`, atan j = 0..64, 1,280 bits of 2/pi). No options except `--check`.
- **Arithmetic**: `decimal` at 50 digits for Remez and the tables; pi by Machin's formula to 1,300 digits for 2/pi and
  the pi/2 splits.
- **Remez**: the exchange on 3,000 uniform plus 3,000 Chebyshev samples, the problems in the forms that keep the weight
  bounded at 0 (exp: `e^r - 1 - r` on r^2..; sin: `sin r / r - 1` in z = r^2; cos: `cos r - 1 + z/2` on z^2..;
  log: `log1p(u)/u - 1 + u/2` on u^2..), small sign groups dropped and neighbours of one sign merged. Then the
  coefficients are rounded to binary64 and the error is measured again with the rounded values; over the budget, the
  script stops and names the function.
- **Self-checks**: `T[0] = (1, 0)`; the log entry that holds 1 has `invc = 1`, `logc = 0`; `k * Ln2_hi + logc_hi` is
  exact for every k in [-1075, 1024] and every entry; `P1` and `L_hi` have the stated trailing zeros; the 2/pi words
  reproduce 2/pi to 1,280 bits.
- **Output**: `lib/runtime_math.zt`, deterministic text: constants as `const` Float literals (the shortest decimal
  that reads back exactly) and one function per table returning a list literal. `tools/embed.zt` appends it to
  `lib/runtime.zt` for `runtime_source()`. `python3 tools/mathgen.py` rewrites the file; `--check` regenerates in
  memory and fails on any difference. Verify runs `--check` on the host next to `tools/tls_vectors.py --check`.
- **C header**: `--c <file>` writes the same constants for the C prototypes kept in `bench/perf/limits/math_proto/`
  (§7 item 7), so the classification measures the same algorithm.

The scratch scripts of this session (Remez, the oracle, the sweep, the generators of the C headers, the prototypes)
are saved next to the implementation handoff as the starting point.

## 6. Edge cases and bug classes

| Case | Source | Where tested |
|---|---|---|
| exp: overflow threshold 709.782712893384 (finite) and the next double (inf); underflow to the smallest subnormal and to 0 at -745.1332191019411 / -745.1332191019412; subnormal results | Annex F F.10.3.1; Tang §5 | specials program, sweep "subnormal results" and "near overflow" |
| exp(+-0) = 1, exp(-inf) = +0, exp(+inf) = +inf, NaN | Annex F | specials |
| log(1) = +0 exactly; log near 1 (relative accuracy); log of subnormals; log(+-0) = -inf; log(x < 0) = NaN; log(+inf) | Annex F F.10.3.7 | specials, sweep "near 1", "subnormal" |
| sin and cos near multiples of pi/2 (k up to 2^50, the 2^-61 worst cases), huge arguments up to 2^1023, the fast/rare boundary at 2^19 and at `|rh| = |k| 2^-26` | Muller ch. 11; Ng 1992 | sweep "near k pi/2", "huge", plus inputs at 2^19 - ulp, 2^19, and the nearest doubles to k pi/2 for k = 1..2^19 sampled |
| sin(+-0) = +-0; sin and cos of infinities = NaN; tiny arguments below 2^-27 | Annex F F.10.1.5-6 | specials, sweep "tiny" |
| atan2 specials: signed zeros, infinities, NaN (the full F.10.1.4 table, 30 cases) | Annex F | specials |
| atan2: results just below 2^-k (binade crossings of t), y near x (octant boundary), ratios near 2^-60 and 2^60, subnormal operands | ours | sweep sets |
| exact symmetry `sin(-x) = -sin(x)`, `cos(-x) = cos(x)`, `atan2(-y, x) = -atan2(y, x)` | §1 | every sweep input, bitwise |
| different bits on another target (a fused or reassociated operation, a target-specific path) | §1 | `math_bits` and the sets' digests in golden on every target and `--no-opt` |
| table or coefficient drift | §5.7 | `mathgen.py --check` |
| walk: link escapes (relative, absolute, chained, via `..` after a link), `..` at the root, link loops and the 40-link limit, trailing slash, empty components, empty path, NUL, components and paths over the limits | capabilities §4.3; `path_resolution(7)` | verdict matrix, `tests/capabilities` |
| walk: a denial that reveals what exists outside | capabilities §4.3 | matrix rows outside the root: existing and missing targets give the same text |
| `read_file` of a directory on Linux aborts: `lseek(SEEK_END)` on an ext4 or overlay directory returns 2^63 - 1 and `read_opened` overflows on `length + 1` (runtime.zt:2205) | found by this note's probe (pre-existing, outside S7's code) | walk session step 0: a fixture that reads a directory on every target and expects the error |

## 7. Test plan and expected cost

Checks (sources.md §6; every verify unless noted):

1. **Accuracy against an exact oracle**: `tools/math_accuracy.py` (Python `decimal`): exp and log by `Decimal.exp`
   and `ln` at 45 digits; sin and cos by our own reduction with Machin's pi at 1,250 digits and Taylor series; atan2
   by argument halving and a series; ulp measured against the exact value. A driver `tools/math_driver.zt` reads
   `name args` lines and prints result bits. Sets per function (fixed seed): exp wide, unit, tiny, subnormal results,
   near overflow, bench grid; log all binades, near 1, [0.5, 2], subnormal, bench grid; sin and cos [-pi/4, pi/4],
   [-100, 100], [-2^29, 2^29], huge, near k pi/2 for k < 2^20 and k < 2^50, tiny, bench grid, the 2^19 boundary;
   atan2 random signs with ratios 2^-60..2^60, unit square, y/x just above 2^-k, y near x, bench grid. Verify runs
   1,000 inputs per set on the host (under 30 s); the implementation sessions and the merge run 20,000.
2. **Bits on every target**: `tests/native/math_bits.zt` regenerated at the switch (its expected output changes once);
   it gains a digest per function over seeded inputs from the sets of item 1, so golden on arm64, `--no-opt`,
   x86-64 (`zt-x64-golden`) and wasm proves the same bits everywhere, and item 1's ulp results hold on every target.
3. **Specials**: `tests/native/math_specials.zt` prints the bits of every case of §6 rows 2, 3, 5, 6; the expected
   file is written from the Annex F table, not from a run. The implementation session runs it against today's build
   first and records any difference from Annex F.
4. **Generator**: `mathgen.py --check` byte for byte; its self-checks; a refusal when a budget is lowered by one bit
   (a fixture run of the script with a lowered budget).
5. **Mutation adequacy, before merge**: single-line mutants (as `tools/ec_mutants.py` makes them) of the five
   routines and their rare paths in `lib/runtime.zt`, and 300 random line mutants of `lib/runtime_math.zt` (a
   coefficient's last digit, a table entry), run through `ZONTAN_RUNTIME_DIR` against items 1 (1,000 per set), 2 and 3.
   A mutant must fail; survivors are classified in §8 (a last-digit change of a high-order coefficient may be
   equivalent within the budget).
6. **Walk**: a verdict matrix tool (`tests/capabilities/matrix/`: a shell script that builds a scratch tree with the
   cases of §5.6 and the chain of 41 links, and a Zontan program that runs every operation, read, write, create,
   append, make directory, remove, remove directory, list, exists, `is_dir`, `Command.dir`, on every path and prints
   the verdicts) run with today's compiler and the new one on macOS and in the container; the outputs must be equal.
   The portable new cases (`a2`, `b2`, `sub/deeper`, `dotlink`, `uplink`, `outback`) join `tests/capabilities/tree`
   and `scope_read`. Mutation adequacy before merge: line mutants of the new walk functions run against
   `tests/capabilities` and the matrix (`tools/walk_mutants.py`); survivors classified in §8.
7. **Benches**: `bench/perf/limits/run.py math` on macOS and in the container; the C prototypes, built unfused and
   fused from `mathgen.py --c` headers, for the classification of §4; `bench/perf/scoped_reads` with hyperfine on both
   hosts; `strace -f -c` of a scoped read in the container.
8. Three compiler oracles through golden; the fuzzer; never abort on any Float input (the specials and sweeps cover
   NaN payloads, both zeros, subnormals and infinities).

Expected cost per call. The prototypes' unfused C times are the algorithm's cost; a Zontan build of the same sin, cos
and exp fast paths as a user program (`float_bits` only; the exp table passed in as a list) printed the same bits as
the C prototypes. Measured in one session (seconds, 40,000,000 calls, best of 5, load under 4):

| | Zontan prototype | C prototype, unfused | Zontan today, same binary |
|---|---|---|---|
| sin, macOS / container | 0.173 / 0.164 | 0.135 / 0.122 | 0.190 / 0.185 |
| cos, macOS / container | 0.173 / 0.166 | 0.132 / 0.121 | 0.187 / 0.180 |
| exp, macOS / container (table passed as a heap list) | 0.126 / 0.124 | 0.096 / 0.079 | 0.181 / 0.188 |

Estimates, with log and atan2 at the measured 1.3x of their C prototypes:

| | Estimate macOS | / gate | / today | Estimate container | / gate | / today |
|---|---|---|---|---|---|---|
| exp | 0.126 | 1.68x | 0.70x | 0.124 | 1.82x | 0.66x |
| sin | 0.173 | 1.77x | 0.91x | 0.164 | 1.17x | 0.89x |
| cos | 0.173 | 1.86x | 0.93x | 0.166 | 1.26x | 0.92x |
| log | 0.161 | 1.94x | 0.88x | 0.16 | 2.2x | 0.89x |
| atan2 | 0.220 | 1.24x | 0.87x | 0.22 | 1.25x | 0.86x |

Size: tables 6.2 KB (exp 2,048 B, log 3,072 B, atan 1,040 B, 2/pi 160 B) plus the five routines, against the port's
routines and its 2/pi table. Build: the runtime is compiled with every program, so the build bar is the time of
`build bench/perf/limits/math.zt`; the new code is about as long as the port's.

## 8. Results

Added by the last implementation session: each bar met or missed, misses classified (sources.md §7.2, with the fusion
share), expected against measured cost, mutation survivors.

### Walk

**W0** (c19fc3a): `read_file` of a directory on Linux returned `length + 1` overflow from the 2^63 - 1 that ext4 and
overlayfs give `lseek(SEEK_END)` on a directory. A length at or above 2^31 - 1 is now ignored as a size hint, so
`read()` reports `EISDIR` on every target; `tests/native/fs_env` reads a directory three ways (the negative control
aborts in the container).

**W1, the verdict matrix** (`tests/capabilities/matrix/`): `mktree.sh` builds the tree of §5.6 plus `sub/selfup ->
..`, `rootup -> ..`, `dirlink -> sub`, `tl -> new`, dangling links inside and outside, an empty directory and the chain
`c0..c41`; `matrix.zt` runs 14 operations (read, `read_lines`, list, exists, `is_dir`, write, append, `create` +
`close`, make_dir, remove_file, remove_dir, `Command.dir`, and two sequences: make, stat, list, make again, remove;
make the tail `new/deep` and a file in it, then read, write, list, exists) on 94 paths under 8 policies (`modes.txt`:
directory root, the same by absolute paths, a nested write root, file grants through a link, not-yet-existing tails,
a tail through a dangling link, a start directory beneath the root, the start directory as a root beside another); `run.sh` rebuilds the tree for each policy and operation and
also prints a digest of the tree after the operation, so a write that lands outside shows. Today's verdicts:
`expected/macos.txt` and `expected/linux-arm64.txt` (10,640 lines each, stable across runs; recorded with the
compiler of c19fc3a). The two hosts differ only
where the kernel decides after the walk: `Command.dir` through 39-40 links (macOS's limit of 32 in the child's
`chdir`) and Landlock refusing to remove a file granted by name (`PermissionDenied` without "outside").

Baselines (2026-11-24, before W2): `bench/perf/scoped_reads` (20,000 files of about 38 bytes), macOS M4 Pro, 30 runs,
mean: no policy 238.0 ms, `--allow-read=./orders` 252.8 ms (1.06x), `--allow-read=.` 295.0 ms (1.24x). Container
(hyperfine 30 runs, data copied into the container, load 4.5 during the run so only indicative): 69.9 / 78.2 / 80.0 ms.
`strace -f -c`, whole run: 120,023 / 120,043 / 120,038 calls, six per file in all three (`openat2` beneath the root
in both scoped runs, two `lseek`, two `read`, `close`).

**W2, the new walk**: one engine (`walk` and the `Walk` state in `lib/runtime.zt`) with three modes: before a root
(physical `..`, every link followed, any failure or a target that is not a root is an escape), beneath an unrestricted
root (a stack of names: `..` pops, at the root it escapes; the last name is acted on by the operation's rules; a final
`..` names the directory it lands on in its parent) and beneath a restricted root (the names checked against the tail
at each step with `within_tails`; make-directory and status may stop on a prefix; `..` above the root's directory
escapes; the constraint never dissolves). Points the matrix decided that §5.6 left open: before a root, the final link
is followed for every operation, including removals (`remove_file outback` with a file grant reaches `a.txt`); a
trailing `/` or `/.` makes the last name a directory to enter and the operation acts on `.` there; a final `..` acts
on the landed directory's name (`remove_dir new/deep/..` is `ENOTEMPTY` on `new`, not `EINVAL`). Verdicts: identical
on all 10,640 lines on macOS and in the container, and again in the container after the Linux shortcut lost its "no
`..`" condition. `opened_dir` was rewritten from `openat(2)` and `fstatat(2)` with its signature kept.

Slip, recorded: before the 12 functions were deleted, one grep of `lib/runtime.zt` for the `sys_openat` family
printed five lines inside the replaced bodies (6335 in `opened_dir`, 6659-6669 in `final_op`, 6710 in `climbed`):
the `openat` of a component with the search or directory flags, `mkdirat` with `MAKE_DIR_MODE`, `unlinkat` with 0 and
with `AT_REMOVEDIR`, `openat` with `open_flags` and `NEW_FILE_MODE`, and `openat(.., "..")`. They are the system
calls the man pages and §5.6 already prescribe; the functions were deleted by line ranges right after, unread.

**W3, bars** (2026-11-24; "today" is the port, built by the compiler of c19fc3a; the new walk as of 2e139e2):

| Bar | Result |
|---|---|
| Verdicts | met: the matrix is identical on all 10,640 lines on macOS and in the container after every change; it now runs as the golden job `matrix` on macos-arm64 and linux-arm64 |
| `scoped_reads`, container, hyperfine 30-60 runs | met: `--allow-read=./orders` 61.4 / 61.8 ms against today's 61.1 / 61.3 (two rounds, within sd 1.3-2.1 ms; user time 11.2-11.4 against 11.7-11.9 ms); `--allow-read=.` 61.5 / 60.3 against 62.9 / 62.1; an earlier round at load 3: 66.7 / 66.4 against 67.6 / 67.5, 66.2 / 66.7 against 66.9 / 67.1 |
| `scoped_reads`, macOS, 40 interleaved runs | met: `./orders` 244.6 against 245.6 ms (user 16.4 against 17.3); `.` 244.5 against 274.8 (0.89x, one open per file instead of two); no policy 231.7 |
| System calls per scoped read, container | met: `strace -f -c` 120,043 (`./orders`) and 120,038 (`.`) for the whole run, today's counts |
| Code, `tests/capabilities/scope_read.zt` with `--allow-read=./tree` | **missed**: macOS `__text` 279,248 -> 296,312 (+17,064, +6.1%), linux-arm64 `.text` 265,164 -> 282,212 (+17,048, +6.4%); W2 as committed was +19,880. `.text` is reported because binutils `strip` leaves both ELF files the same size |

W2 as committed missed the time bars by a little: container `./orders` +1.0-2.0 ms and `.` +1.0-1.2 ms, user time
+1-2 ms; on macOS wall time within noise but user +0.7-1.2 ms. W3's changes, all in the walk: `quick_walk` tries the
kernel's beneath open before any `Walk` is built (when the start directory is beneath an unrestricted root, or the
first component of a relative path names one; a failed try sets `quick_tried`, so the walk does not try again);
`Reached` folded into `Walk` (`code`, `escaped`); the `owned` list of descriptors replaced by `borrowed` (the start
directory, `/` and the roots are the only descriptors a walk does not close); `final_op` split into `final_code` and
`follows_final_link`; `pending_names` builds the stack in walk order directly and `pending_path` joins it.

The macOS lever of §5.6 was taken: W2's user time was above today's on macOS, and today's macOS path walked every
component, so a kernel open beneath the root removes most of the walk's own work there. One deviation from §5.6: the
probe opens `/` from the current directory with `O_DIRECTORY | O_RESOLVE_BENEATH` and requires `ENOTCAPABLE` (107),
instead of `..` of a root: `/` is outside every directory, including a current directory that is `/` itself, and the
probe needs no root. Capabilities §4.3 describes both kernels' shortcut now.

The size miss, classified (sources.md §7.2 class 2, compiler gap): the walk functions are about 24 KB against the
port's 13.9 KB. Every helper that returns an updated `Walk` stores a field through a uniqueness check plus an
inlined `rt.clone` path that retains each pointer field (37 clone sites and 272 retain sequences in W2); every early
exit drops all live values on its own (`quick_base`, 10 lines, compiles to 2,368 B with 30 `drop` and 10 `rt.free`
calls); small callees are inlined with those paths. The std-shape levers are taken (the `Reached` fold -2.5 KB, the
`owned` removal and `final_code` -5 KB); the rest is goals.md gap 14 (an outlined clone-and-retain per struct type,
one uniqueness check for consecutive field stores, shared exit drops).

**W3, mutation adequacy** (2026-11-24, `tools/walk_mutants.py`, the walk as of 2e139e2): 431 single-line mutants of
`opened_dir`, `beneath_open`, `darwin_resolves_beneath` and `quick_open_fits` .. `walk`; **killed 259, stillborn 58,
survived 114** (log `~/.cache/zontan-native/s7w-mut/walk_mutants_final.tsv`, the five gap mutants rerun in
`rerun_gaps.tsv`). Killers: linux matrix 246 (16 by timeout), macOS matrix 9, `bare` 1, `.cmd` files 3. Three fixes to
the judges came out of the first run:

- The `.cmd` judge ran every worker in `tests/capabilities` itself, so parallel `scope_write` runs raced on
  `scratch_write/`: 90 of its 93 kills were false. Each `.cmd` now runs in a private copy of the directory.
- The matrix never opened anything through the quick path: every path climbed out of the start directory or began with
  a component that names no root. Three modes were added: `here` (the start directory is the root), `child` (the root
  is a child of the start directory) and `childfile` (file grants under such a child, so restricted roots). Two links
  were added too, `slashfile -> a.txt/` and `slashdir -> sub/`, with the cases `/a.txt`, `slashfile`,
  `slashdir/b.txt` and `slashdir`. The matrix is now 15,246 lines. The macOS matrix of today's walk (main's compiler)
  equals the new walk's on every line except `slashfile`. Today's walk opens `a.txt` through it; the new walk and the
  kernel without a policy both refuse it with `ENOTDIR`. On Linux, today's binary still aborts on `read` of a
  directory (W0), so there it was compared only against the old expected file: unchanged apart from the listings and
  tree digests that the two links change.
- Seatbelt and Landlock hid walk bugs. A quick open beneath a *restricted* root (`quick_base` with its branches
  swapped) survived both matrices because the kernel layer refused the write. The new `bare` judge runs the macOS
  matrix with `kernel_layer` returning `""` against the unmutated compiler's bare output. That output differs from
  `expected/macos.txt` only in `tail` `make_dir`/`after_make`/`made_read`, where the kernel refuses the ancestors of a
  missing grant that the runtime allows. The judge kills this mutant.

Survivors, classified:

| Class | Count | What |
|---|---|---|
| Equivalent | 62 | fd 0 is always open (`fd <= 0`, `fd > 0`, `quick > 0`); a mode without `O_CREAT`; `OP_RESOLVE` reads only `escaped`; `code`, `dev`, `ino` placeholders that are always overwritten or never compared; `-2` for `-1`; `slash` is never 0; `status_at(".")` and `".."` follow flags; `..` of `/` is `/`; a constrained climb out of the root that fails the tail check one step later; names left after the final step |
| Fail-safe quick path and probes | 48 | every wrong base, rest, guard or eligibility test in `quick_base`/`quick_walk`/`quick_open_fits` either skips the quick path or makes a beneath open fail (absolute rest, `..`, wrong name, fd 0 or -1), and any negative result falls back to the walk; the Linux `ENOSYS`/`EPERM` switch-off and the macOS probe only decide whether the quick path is tried |
| Leak only | 3 | `left_all` keeps the bottom directory (owned after `replaced_top`), a finished quick step stepped again, the quick result dropped before the walk: an extra descriptor, same verdicts |
| Host-limited | 1 | `darwin_resolves_beneath` answering true when `/` opens, i.e. on a macOS without `O_RESOLVE_BENEATH`: unsafe there, unreachable on this host |

The first run left five gaps; two modes closed them (`tests/capabilities/matrix/README.md`), and all five are killed by
the linux matrix:

- `deep`: the start directory is a chain 256 levels under `t/data`, past `CLIMB_LIMIT` (255), so `start_climbs` gives
  up and every walk starts before a root; reads are granted `/` and the tail `tabs/deep`, where `tabs` is an absolute
  link to the missing `new`; writes are granted `t/data`. It kills `followed` without `depth = 0` after an absolute
  target when `/` is an unrestricted root (6807 delete: `absin` becomes a refusal), `followed` escaping
  only for more than one constraint root (6803 literal+1: `tabs/deep` becomes `NotFound` instead of a refusal), and
  `climbed_free` setting `depth` to 1 or leaving it negative on climbing into the write root (6926: writes one level
  above the root succeed, or writes beneath it are refused).
- `links`: a constrained walk follows a mid-path link only past the end of a tail (a link inside the tail itself never
  matches the next tail name), so the granted directory must be made after the start. The operation `linked` makes
  `new/deep/inner/f.txt` and runs `ln -sn` for `new/deep/sl -> inner/` and `new/deep/sa -> /etc` under the grants
  `--allow-read=./t/data/new/deep --allow-write=./t/data/new --allow-run=ln`. It kills `entered_constrained` passing
  `final_name = true` for a link met before the last name (6955: `new/deep/sl/f.txt` becomes `ENOTDIR`).

The mode `deep` leaves out the cases that show the host's `/` and `/etc` (`abs`, `abs/...`, `=/...`), whose listings
differ between machines and containers. The matrix is now 17,689 lines; the old lines are unchanged apart from the tree digests of `make_dir`, `after_make`
and `made_read` in the modes that may write where the six new cases make directories. With `/` granted, the start
directory beyond the climb limit is fail-safe: `{up}a.txt` is refused, as no root was found within 255 levels.

### Math

**M3 (exp, log).** Specials: `tests/native/math_specials.zt` (70 cases: exp, log, sin, cos specials and thresholds,
the 30 atan2 cases of F.10.1.4; expected written from Annex F and the decimal oracle) printed the expected text with
today's port before the switch, so the port had no specials difference; the new exp and log print it too, also with
`--no-opt`. NaN results keep fixed bits on every target: a NaN argument is returned unchanged and an invalid
argument returns `QUIET_NAN_BITS`, not the result of an operation (x86-64 and wasm make other NaN bits than arm64).
Accuracy at 20,000 per set, maximum ulp: exp wide 0.582, unit 0.502, tiny 0.500, subnormal results 0.749, near
overflow 0.502, bench grid 0.504; log 0.500 on every set. The fast paths are written out in `exp_float` and
`log_float`; the rare paths call `exp_with_exponent` and `log_normal`, the same code with an exponent adjustment.

Two compiler gaps of M1 found and closed in M3: a table function inlined at every use was still compiled (exp and
log tables: 11.7 KB of dead code that built the lists), and each use of a static table emitted its own copy of the
data. The arm64 backend now compiles only functions that are an entry (main, tests, hooks, runtime roots) or the
target of a call or closure (branch reports still compile all), and identical constant lists share one data block.
`bench/perf/limits/math.zt`: `__text` 91,648 bytes with the port and the old backend, 81,840 now; `__data` 13,680
-> 18,624 (the exp and log tables). wasm still compiles the dead table functions.

**M4 (sin, cos, atan2).** The 21 port functions are gone; sin and cos take the fast path of §5.3 below 2^19 and
Payne-Hanek above; atan2 takes the fast path when both exponent fields are in [64, 2044] and the rare path otherwise
(Annex F specials, fields 60 or more apart through the quotient, otherwise both operands scaled by 2^-64 in the top
binades or 2^64 for small and subnormal ones, not §5.4's 2^54, and the fast path again, at most three rounds). Accuracy
at 20,000 per set, maximum ulp: sin 0.731 ([-100, 100]), cos 0.727 ([-2^29, 2^29]), atan2 0.537 (unit square); every set
of the five functions is below the 0.8 target and the symmetries are exact. Two atan2 sets are new: nonzero operands
anywhere from 2^-1074 to 2^1023 (0.499) and pairs drawn from 2^-1074..2^-1000 or from 2^1015..2^1023 (0.517; over 1,100
of 5,000 pairs have an operand in the top two binades); they found no error but cover the scaling rounds.
`math_specials` (70 cases) prints the same text as before; `math_bits` digests changed for sin, cos and atan2 (new
rounding, and cos of a NaN with a payload now returns that NaN per the M3 rule) and are equal on arm64 with and without
`--no-opt`, wasm and x86-64. `std_math` changed in two places, both now correctly rounded: sin(PI)
1.2246467991473532e-16 (the port printed ...515) and sin(1e22) -0.8522008497671888 (port ...889).
`bench/perf/limits/math.zt`: `__text` 84,864, `__data` 20,288 (M3 81,840 / 18,624; the sin/cos kernels and the 2/pi
words). A compiler crash found on the way: the bit-test pass computed `n + 1` for a mask `n`, which overflowed for
`INT_MAX` (`band(float_bits(x), INT_MAX)` in the runtime); it now uses `wrapping_add`, with the case in
`tests/native/bit_test_compares.zt`. `tools/math_accuracy.py`'s decimal atan looped forever on 0.

**M5 mutation adequacy (`tools/math_mutants.py`).** 616 single-line mutants of `fn exponent_field` to the end of
`fn atan2_rare` in `lib/runtime.zt` (the pow code before it is older, called by none of the new routines and not
measured by the accuracy sets, so it is out of scope) plus 300 random mutants of `lib/runtime_math.zt`, each built
through `ZONTAN_RUNTIME_DIR` and judged by `math_bits`, `math_specials` and `math_accuracy.py` (1,000 per set).
Result: 782 killed, 28 stillborn, 106 survived (98 routines, 8 tables). A boundary section was added to
`tests/native/math_bits.zt` (every threshold constant at -1, 0, +1 ulp, all 128 log table cells in two binades, 64
multiples of pi/2, an exponent sweep with the worst reduction case 6381956970095103 * 2^797, atan2 pairs of those
points); it killed 5 of the 106, and 101 survive it. Classification of the 101, by group, argued from the code and one
dense probe, not proven per mutant:
- 15 threshold constants (`EXP_TINY_INPUT`, `LOG_TABLE_START_BITS`, the trig and atan2 bit limits) and the `<` to
  `<=` style changes at a threshold: both paths return the same bits at the boundary, equivalent.
- `log_normal` lines 1033 and 1035 (`w + r_high` to `w - r_high`): the compensation terms absorb the sign, equivalent
  up to rounding. Line 1038 (the high-order log coefficients): the term is below one ulp of the result; 400,000 inputs
  in [0.9, 1.1] and the same scaled into the subnormal path print the same bits, equivalent in practice.
- `reduced_by_payne_hanek` (26): the normalization branches for `high == 0` need 64 leading zero bits of the fraction
  and a double has at most 61 (the worst case is in the section above), so they are unreachable for doubles; the low
  word and carry changes move the result by less than 2^-64 relative. This group is the weakest part of the
  classification: it is argued, not tested.
- 8 table survivors: last-digit changes of low-order entries, below the budget of §4.
No survivor produced a wrong result larger than 1 ulp. Follow-ups after M5: a coverage mode in the compiler so that
mutants on unexecuted lines are skipped, and a port of the oracle and both mutant runners to Zontan (needs std
bignum/decimal), run side by side with the Python until bit-identical.

**M5 benches and classification** (2026-11-24, `bench/perf/limits/run.py math` on macOS, the same four programs in
`zontan-resources` for the container, best of 5, 40,000,000 calls, seconds, `nice -n 10`; load 3.7-4.3, a little above
the bar of 4 because the load comes from outside). `bench/perf/limits/math_proto/math_proto.c` holds the five
prototypes (the constants come from `tools/mathgen.py --c constants.h`, built by hand with `clang -O2
-ffp-contract=off` and `=on`; their outputs print the same digits as Zontan's, `-ffp-contract=off` bit for bit).

| macOS | exp | sin | cos | log | atan2 | all five |
|---|---|---|---|---|---|---|
| Zontan before (port) | 0.176 | 0.180 | 0.179 | 0.182 | 0.254 | 0.849 |
| **Zontan now** | 0.157 | 0.184 | 0.193 | 0.159 | 0.286 | 0.841 |
| C prototype, unfused | 0.105 | 0.134 | 0.132 | 0.125 | 0.171 | 0.617 |
| C prototype, fused | 0.089 | 0.157 | 0.155 | 0.110 | 0.143 | 0.604 |
| Gate (best std-only) | 0.075 | 0.098 | 0.093 | 0.083 | 0.179 | 0.427 (C) |
| Go | 0.148 | 0.131 | 0.124 | 0.136 | 0.179 | 0.627 |

| container | exp | sin | cos | log | atan2 | all five |
|---|---|---|---|---|---|---|
| Zontan before (port) | 0.186 | 0.185 | 0.178 | 0.179 | 0.256 | 0.849 |
| **Zontan now** | 0.157 | 0.185 | 0.188 | 0.159 | 0.285 | 0.846 |
| C prototype, unfused | 0.084 | 0.122 | 0.123 | 0.116 | 0.161 | 0.565 |
| C prototype, fused | 0.076 | 0.096 | 0.097 | 0.091 | 0.133 | 0.451 |
| Gate (best std-only) | 0.068 | 0.140 | 0.132 | 0.072 | 0.176 | 0.489 (Rust) |
| Go | 0.170 | 0.140 | 0.132 | 0.168 | 0.179 | 0.814 |

Bars:
- **Time against the gate: missed on every function and host except sin and cos in the container, where the gate is
  Go (1.32x, 1.42x) and the C prototypes beat it (0.87x, 0.93x)**. Zontan is 1.34x Go on all five on macOS, 1.04x in the
  container; against the C and Rust libm 1.97x and 1.73x.
- **Merge condition (no worse than the port on every row): missed on four rows**: cos 1.08x (macOS) and 1.06x
  (container), atan2 1.13x and 1.11x, sin 1.02x on macOS. exp and log are 0.89x and 0.87x; all five is 0.99x. The estimates
  of §7 said 0.86-0.93x for sin, cos and atan2; the Zontan fast paths cost more than the prototype estimates, mainly
  atan2 (estimate 0.220, measured 0.286). The port failed accuracy (sin near multiples of pi/2 up to 2289 ulp), so the
  merge is a decision for the user, not a result of the bars.
- **Classification** (sources.md §7.2), shares of the miss against the unfused prototype's algorithm cost, macOS /
  container: compiler gap Zontan against the unfused prototype, same algorithm and same bits: exp 1.50x / 1.87x, sin
  1.37x / 1.52x, cos 1.46x / 1.53x, log 1.27x / 1.37x, atan2 1.67x / 1.77x, all five 1.36x / 1.50x. Fusion (fused
  against unfused prototype): exp 1.18x / 1.11x, log 1.14x / 1.27x, atan2 1.20x / 1.21x, sin and cos none on macOS (the
  fused build is 1.17x slower), 1.27x in the container. The algorithm's remainder (unfused prototype against the gate):
  exp 1.40x / 1.24x, log 1.50x / 1.61x, sin and cos 1.37-1.42x on macOS, atan2 0.97x / 0.91x. So the misses are about
  1.3-1.9x compiler (straight-line float code, with atan2's longest chain the worst), 1.1-1.3x fusion that the
  promise of the same bits on every target forbids, and the libm remainder.
- **Size** (macOS `size -m`, `math.zt`): `__text` 84,864 and `__data` 20,288 = 105,152 against the port's 91,648 +
  13,680 = 105,328 (bar: below the port's, met by 176 bytes; text 6.8 KB lower, tables 6.6 KB more). The same program
  with every call replaced by `x`: 75,536 + 11,136, so the five routines and their tables are 9.3 KB + 9.2 KB.
- Not done: merging the 15 repeated lines of `sin_float` and `cos_float` (the benches show cos 1.08x the port, so a
  rewrite of that code belongs with the compiler gap, not here).

## 9. Implementation steps

Two branches from `s7` after this note, in parallel worktrees: `s7m` (math) and `s7w` (walk). They touch disjoint
regions of `lib/runtime.zt`; the second to merge resolves `THIRD_PARTY.md` and `tools/third_party_files.txt`.

| Step | Work | Routing |
|---|---|---|
| M1 | Compiler: constant list literals as static data (§5.5) with goldens (a 256-entry table read in a loop: IR shape and output; a mutated literal still copies; wasm and x86-64), the range pass's constant length, `mul_high` on wasm, `ZONTAN_RUNTIME_DIR`, `tools/embed.zt` appending `lib/runtime_math.zt`; a bench line for a user lookup table | large, high |
| M2 | `tools/mathgen.py`, `tools/math_accuracy.py`, `tools/math_driver.zt` from the saved scratch scripts; `lib/runtime_math.zt` generated; `--check` in verify | large, high |
| M3 | exp and log in `lib/runtime.zt` (fast and rare paths), the specials program, `math_bits` digests; sweep at 20,000 per set | large, high |
| M4 | sin, cos (leaf fast path, Payne-Hanek) and atan2; delete the 21 port functions; regenerate `math_bits`; remove the math part of the Go row and the "FreeBSD msun (via Go math)" and "Cephes (via Go math)" sections from `THIRD_PARTY.md` | large, high |
| M5 | Mutation adequacy, benches on both hosts, the C prototypes under `bench/perf/limits/math_proto/`, classification, §8, `bench/perf/README.md` "Math routines", goals gap 13 row, direction §6.5 FMA row (the measured fusion share) | mid, medium |
| W0 | `read_opened` on a directory (§6 last row): Err instead of an abort on every target, with a fixture | large, high |
| W1 | The verdict matrix tool; today's verdicts recorded on macOS and in the container; the macOS `scoped_reads` baseline | large, high |
| W2 | The new walk (§5.6), the 12 functions replaced; the Linux shortcut condition revisited; `tools/upstream_sources.txt` row "File scopes beneath a root" and its `tools/third_party_files.txt` `port` line removed, the os part of the Go row in `THIRD_PARTY.md`; capabilities §4.3 rewritten for our rules and the corrected `..` sentence | large, high |
| W3 | Benches and strace counts; the macOS `O_RESOLVE_BENEATH` lever only on a miss; mutation adequacy; walk rows of §8 | large, high |

When both branches have merged: `file lib/runtime.zt` leaves `tools/third_party_files.txt`, `docs/sources.md` §10.3
marks S7 done, and `tools/third_party_check.sh` passes with the runtime clean.

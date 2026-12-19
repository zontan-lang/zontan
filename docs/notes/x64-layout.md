# x86-64 code placement noise (2026-12-08)

## 1. Finding

A single x86-64 Zontan binary's time moves 15-30% with code placement alone. `x64_translate.zt` emits no alignment,
so a change anywhere before a hot loop moves the loop head, and the time follows the loop head's address mod 64.

Measured on the Ubuntu host (i5-13500, one core `taskset -c 2`, best of 7, box idle, stdout equal), brainfuck port
of the Rul head-to-head. The reported regression 634 -> 712 ms between `403f70d7` and `82bf1f7e` was this:

- arm64 (M4) is flat over the same range (428 -> 422 ms).
- Bisect over first-parent `403f70d7..82bf1f7e`: steps at `3eb29f6f` (566 -> 690), `8e426789` (690 -> 606) and
  `9c1775c1` (606 -> 713); every other point gives a binary byte-identical to its neighbour.
- `9c1775c1` emits the same instructions as its parent; only frame-slot displacements change (`[rsp+disp8]` for
  disp32), which moves the hot loop about 45 bytes. Patching the prologue to 16 frame sizes changed nothing (all
  ~717 ms), so it is not stack aliasing.
- Dead bytes after the entry `jmp` (never executed; every later instruction moves by N):

  | commit | p0 | p8 | p16 | p24 | p32 | p40 | p48 | p56 | mean |
  |---|---|---|---|---|---|---|---|---|---|
  | 6d1f0558 (before x64-homes) | 637 | 660 | 696 | 687 | 633 | 599 | 608 | 669 | 649 |
  | 403f70d7 (x64-homes) | 572 | 633 | 564 | 727 | 679 | 650 | 629 | 734 | 648 |
  | 236088b5 (before gate 3) | 572 | 632 | 563 | 728 | 677 | 644 | 625 | 734 | 647 |
  | 3eb29f6f (gate 3) | 692 | 607 | 673 | 693 | 642 | 625 | 627 | 536 | 637 |
  | 8e426789 | 610 | 581 | 598 | 765 | 638 | 629 | 626 | 673 | 640 |
  | 9c1775c1 | 718 | 631 | 591 | 641 | 646 | 634 | 572 | 586 | 627 |

  Repeats agree within 1%; `9c1775c1` p64 = 725 = p0, so the period is 64 bytes. The front-end mechanism (uop
  cache, branch predictor aliasing, 64-byte line crossing) is not measured: `perf` needs root on the host.

## 2. Measurement rule

An x86-64 per-program time is the mean over 8 layouts, not one binary.

- `ZONTAN_X64_PAD=N` (hidden, build time, like `ZONTAN_ALL_SHARED`; 0 to 4096): the x86-64 translator puts N dead
  `nop` bytes after the entry `jmp`. Unset or 0 gives the same binary as before; other targets do not read it. Do
  not export it in a shell that runs goldens or builds the compiler: x86-64 binaries would differ for no visible reason.
- `bench/perf/inside.py --pads K` (default 8 on an x86-64 host, 1 elsewhere): every Zontan program is also built with
  N = 64k/K for k = 1..K-1; time and CPU are the mean of each layout's best of `--runs`, peak the maximum,
  `layout_walls` keeps the K times, and a program whose output differs between layouts fails.
- Baselines (C, Rust, Go) stay one binary each: the knob is the Zontan translator's.
- Cost: K builds per program and K times the Zontan runs in both the one-core and the all-cores column, so a default
  x86-64 goal-4 run takes several times longer than before; `--pads 1` gives the old single-binary run.

## 3. x64-homes gains re-checked

x64-homes (`403f70d7`, user-function homes) against its parent `6d1f0558`, the Rul head-to-head ports, same host and
method as §1 (dead bytes after the entry `jmp`, best of 7 per layout, outputs equal over all 16 binaries, load < 1):

| port | commit | p0 | p8 | p16 | p24 | p32 | p40 | p48 | p56 | mean | claimed on 2026-12-03 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| fib | 6d1f0558 | 895 | 883 | 885 | 916 | 918 | 859 | 914 | 905 | 897 | 890 |
| fib | 403f70d7 | 638 | 642 | 644 | 652 | 587 | 641 | 624 | 654 | 635 (-29%) | 633 (-29%) |
| json_parser | 6d1f0558 | 724 | 758 | 731 | 735 | 700 | 684 | 696 | 705 | 717 | 722 |
| json_parser | 403f70d7 | 673 | 717 | 709 | 702 | 721 | 725 | 714 | 696 | 707 (-1.4%) | 669 (-7%) |
| brainfuck | (§1) | | | | | | | | | 649 -> 648 (0%) | 633 -> 562 (-11%) |

The fib gain holds; the json and brainfuck gains were mostly layout (both claims are the p0 column).

## 4. Loop-head alignment

`x64_translate.zt` pads every loop head to a 64-byte boundary (`LOOP_HEAD_ALIGN`) with the recommended multi-byte
`nop`s (Intel SDM, at most 9 bytes each). A loop head is the target of a backward branch such that no branch from
before the target lands inside the span from target to branch. A cold path that jumps back into a loop body (the
local return from `bytes_unshared`, or a stub at the end of the function such as a slow list push) fails that test
for its join, because the branch into the cold path sits before the join: padding there would run every iteration.
Branches from after the span (those end-of-function stubs) do not stop the loop's own head from being aligned.

## 5. Alignment measured (2026-12-09)

Same host and method as §1: Rul head-to-head ports, 8 layouts each (`ZONTAN_X64_PAD`), best of 7 per layout, all
binaries of a port interleaved, load < 1, outputs equal across all binaries. `base` = main before the change. Each
row is the mean over the 8 layouts and its spread ((max - min) / mean).

First rule (every backward-branch target), loop-head alignment 16, 32 and 64:

| variant | geomean vs base | mean spread | worst port | text |
|---|---|---|---|---|
| base | - | 9.6% | - | - |
| 16 | +0.7% | 7.0% | +5.1% brainfuck | +1% |
| 32 | -1.0% | 6.3% | +1.1% quicksort | +2% |
| 64 | -0.3% | 1.8% | +3.6% sieve, fib | +4.2% |

sieve at 64: 5.8% of PC samples (ptrace sampler, no root) were on `nop`s, all at cold-path joins inside the inner
loop. Second run, a narrower rule: the span may be entered only at the target, from before or after:

| port | base | spread | 32 | spread | 64 | spread |
|---|---|---|---|---|---|---|
| brainfuck | 633.8 | 31.9% | 603.6 (-4.8%) | 22.9% | 670.1 (+5.7%) | 2.3% |
| fib | 650.1 | 9.2% | 649.8 (-0.0%) | 8.0% | 666.2 (+2.5%) | 3.2% |
| json_parser | 671.4 | 5.5% | 670.4 (-0.1%) | 6.1% | 681.2 (+1.5%) | 1.5% |
| kv_store | 247.0 | 5.1% | 245.8 (-0.5%) | 2.4% | 245.4 (-0.7%) | 0.9% |
| quicksort | 175.0 | 4.3% | 177.4 (+1.4%) | 2.1% | 176.2 (+0.7%) | 0.8% |
| sha256 | 716.7 | 1.6% | 720.5 (+0.5%) | 0.2% | 720.9 (+0.6%) | 0.2% |
| sha256_std | 817.2 | 0.8% | 818.5 (+0.2%) | 0.9% | 819.7 (+0.3%) | 0.3% |
| sieve | 388.2 | 3.6% | 386.3 (-0.5%) | 2.1% | 388.1 (-0.0%) | 0.5% |
| wc_grep | 302.2 | 25.4% | 308.4 (+2.1%) | 5.0% | 301.9 (-0.1%) | 1.6% |
| geomean / mean spread | | 9.7% | -0.2% | 5.5% | +1.15% | 1.3% |

That rule (review, large tier) left every loop with an end-of-function stub unaligned: the stub's return into the body is
a branch from after the span. Third run, rule of §4 (`64f`) beside the second rule (`64n`):

| port | base | spread | 64n | spread | 64f | spread |
|---|---|---|---|---|---|---|
| brainfuck | 627.5 | 34.7% | 666.4 (+6.2%) | 0.8% | 703.7 (+12.1%) | 2.8% |
| fib | 625.3 | 10.6% | 643.9 (+3.0%) | 2.0% | 645.2 (+3.2%) | 1.9% |
| json_parser | 658.9 | 5.5% | 669.6 (+1.6%) | 0.3% | 656.1 (-0.4%) | 0.3% |
| kv_store | 246.9 | 5.6% | 245.4 (-0.6%) | 0.9% | 245.4 (-0.6%) | 0.7% |
| quicksort | 174.8 | 3.7% | 176.3 (+0.8%) | 0.8% | 175.8 (+0.5%) | 0.3% |
| sha256 | 716.9 | 1.7% | 721.1 (+0.6%) | 0.2% | 718.7 (+0.2%) | 0.2% |
| sha256_std | 817.7 | 0.9% | 820.4 (+0.3%) | 0.1% | 819.8 (+0.3%) | 0.1% |
| sieve | 388.7 | 3.4% | 388.3 (-0.1%) | 0.6% | 386.1 (-0.7%) | 0.2% |
| wc_grep | 304.8 | 24.8% | 303.5 (-0.4%) | 1.4% | 258.9 (-15.1%) | 1.0% |
| geomean / mean spread | | 10.1% | +1.25% | 0.8% | -0.26% | 0.8% |

PC samples at `64f`, layout 0 (share on `nop`): brainfuck 0 of 2,895, fib 0 of 4,342, sieve 0 of 3,031, wc_grep 2 of
2,101, json_parser 71 of 5,238 (1.4%: heads of inner loops entered once per outer iteration). brainfuck's 703.7 lies
inside base's own range over layouts (510.8-728.4), so it is the layout draw of the interpreter loop, not padding.
In the first run (first rule, 64) brainfuck was 588.8 against base 628.3 (-6.3%).

Text (exec segment, layout 0): brainfuck 180947 -> 183997 (32n) / 187165 (64n) / 187549 (64f), json_parser
220066 -> 222938 / 226362 / 227002, about +1.5% / +3% / +3.4%. x86-64 self-build time on the Mac (best of 3 per compiler): base 9.9-10.3 s, 64n
tree 9.8-9.9 s, 64f tree 9.4-9.5 s (timed later in the session); no slowdown.

Chosen: 64 with the rule of §4 (user picked 64, 2026-12-09; rule after review). Fact: code moved before a loop no
longer moves its time (mean spread 10.1% -> 0.8%). Fact: the geomean (-0.26%) is near zero because two ports move
in opposite directions and both repeat within 3%: brainfuck +12.1%, wc_grep -15.1%. Reading (not measured): the
layout inside a loop is still a fixed draw per program, so one port's mean against base reflects that draw;
brainfuck is -6.3% (first rule, run 1), +6.2% (64n, run 3) and +12.1% (64f, run 3) with no `nop` run in the last. The §2 measurement rule
stays: the spread across layouts is now small, but a change inside a loop body still moves its time.

## Sources read and not opened

Cited, with no section named, for the recommended multi-byte `nop`s (§4): the Intel SDM. Measured as workloads: the nine
"Rul head-to-head ports" (§1, §3, §5: brainfuck, fib, json_parser, kv_store, quicksort, sha256, sha256_std, sieve,
wc_grep), which are by the note's own word ports of another project's (Rul's) benchmark programs; how they were written,
and from which source, is not recorded in this note. The C, Rust and Go baselines of §2 are measured the same way.
`perf` is named only as unavailable (needs root, §1). The mechanism of the layout effect (uop cache, branch predictor
aliasing, line crossing) is stated as not measured and no source on it is named. No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
Decided by the user 2026-12-10 ([sources](../sources.md) §4.2): the head-to-head records of 2026-12-03, outside this
note, say the nine ports were written from Rul's own Rust reference programs (same algorithm, same input and output
bytes). They are code translated from another project, used only as measurement workloads, and stay outside the
repository.

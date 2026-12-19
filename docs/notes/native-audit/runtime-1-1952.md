# Verdicts: lib/runtime.zt lines 1-1952 (branch native-audit, line numbers of bd4b5d0)

Re-issued 2026-12-07 (memory-safety stage 3 part 2, step 5): `new_str`, `put_str`, `set_byte_len`, the `at` forms
of `sys_read` and `sys_read_bytes`, and `sys_pread` no longer exist. Every row below that cites one of them now
stands for a call of `str_with_room`, `zeroed_str`, `append_text`, `shorten`, `sys_read_more` or `sys_pread_more`
at the same site, and its verdict is "checked inside the primitive" (contract table §2 of
[native-audit](../native-audit.md)): the precondition the row argued from the caller's arithmetic is now tested by
the callee, which aborts or returns -EINVAL / -ENOBUFS instead. `put_str_word`, `sys_recvfrom`, `sys_getdents` and
`sys_readlinkat` rows likewise: bound by the length or the capacity of a writable buffer since groups B and C.
Line numbers stay those of the commit named in the title.

Re-issued 2026-12-08 (memory-safety stage 3 part 3, step 7): `raw_byte_at` no longer exists. Every row below that
cites it now stands for `byte_at(s, i)` (a `Str`) or `b[i]` (a `Bytes`) at the same site (steps 2 and 3 of part 3,
which also moved some lines), and its verdict is "checked at the read": the index is tested against the
length unless the bounds analysis proves it, so the caller arithmetic the row argued from is now a proof or a check.
Rows that cite `poke`, `str_from_bytes`, `put_le64`, `put_be64`, `put_le16` or `put_range` likewise: each is
checked since steps 4 to 6 (contract table §2 of [native-audit](../native-audit.md)), so an argument outside the
object aborts at the call instead of reading or writing outside it. Not covered by that: none of the writers tests
that its buffer is writable (§2), so a row that argued "heap, unshared" still holds only by its caller.

Call sites by primitive (each call occurrence is a row; two reads on one line are two rows):

- raw_byte_at: 24
- poke: 24
- new_list: 17
- raw_byte_slice: 8
- str_from_bytes: 4
- put_str: 3
- new_str: 1
- total memory-touching rows: 81
- not in the slice (lines <= 1952): reserved_texts, put_le64, put_be64, put_range, set_byte_len, scan_byte, ascii_range, scan_escape, sys_*, object_at, take_object, keep_object, object_address (they appear only in the import lines 4-14; reserved_texts is first called at L1955, in chars_list, just past the slice)
- skipped by instruction: str_word (L1762, L1814, L1820), mul_high (3 uses), float_from_bits (15 uses)

| line | enclosing fn | primitive | verdict |
|---|---|---|---|
| 174 | int_text | new_list | safe: constant 20 covers the longest result (19 digits of INT_MIN plus a sign); zero-filled |
| 179 | int_text | poke | safe: at starts at 19 and drops once per digit; an Int has <= 19 digits, so at >= 1 here |
| 187 | int_text | poke | safe: sign slot is written after <= 19 digit slots, at >= 0 |
| 189 | int_text | str_from_bytes | safe: 0 <= at <= 20 = len(digits); every item at..19 was poked above |
| 193 | repeated | new_list | safe: every caller passes count >= 0 (positional: -k with k <= 0 and k - count with k >= count; big_text: 9 - len(group) in 0..8; with_point: digits + 1 - len(whole) >= 1 because len(whole) <= digits and digits is in 1..=20 after the to_fixed guard); count <= ~350 |
| 196 | repeated | poke | safe: i < count, same count as the allocation |
| 199 | repeated | str_from_bytes | safe: range 0..count is the whole list, all items written |
| 207 | big_wide | new_list | safe: limbs is the constant LIMBS (40) or WIDE_LIMBS (124) |
| 208 | big_wide | poke | safe: index 0 of a list with >= 2 limbs (callers pass constants 40, 124) |
| 209 | big_wide | poke | safe: index 1 of a list with >= 2 limbs |
| 214 | big_copy | new_list | safe: a.len() |
| 217 | big_copy | poke | safe: i < a.len() = len(xs) |
| 228 | big_mul_small | poke | safe: loop guard i < a.len() |
| 258 | big_add | new_list | safe: a.len() |
| 263 | big_add | poke | safe: i < a.len() = len(out); b[i] is a checked index (aborts if b is shorter) |
| 276 | big_sub | poke | safe: loop guard i < a.len() |
| 279 | big_sub | poke | safe: loop guard i < a.len() |
| 359 | shortest | new_list | safe (argued + fuzzed): 20 slots cover <= 17 generated digits + 1 carry digit; termination within 17 digits is the Steele-White / Burger-Dybvig bound; 300k random doubles + 84k structured doubles (every exponent, mantissa edge cases) through float_text/to_fixed, no crash, run and --no-opt |
| 366 | shortest | poke | safe (argued + fuzzed): count < 17 at this point; slot count <= 19 would still be inside the 20 slots |
| 381 | shortest | poke | safe: 0 <= i < count (loop stops at i >= 0 and i <= count - 1) |
| 384 | shortest | poke | safe: index 0 of a 20-slot list |
| 396 | fill_zeros | poke | safe: i in start..end; callers pass (i + 1, count) with i < count and (1, count + 1) with count <= 17, so i <= 17 < 20 |
| 409 | exact_text | str_from_bytes | safe: 0..digits.count with count <= 18 <= 20 = len(digits.bytes); all items poked in shortest |
| 437 | positional | raw_byte_slice | safe: branch 0 < k < count = byte_len(text); slice(0, k) |
| 437 | positional | raw_byte_slice | safe: branch 0 < k < count; slice(k, count) |
| 503 | float_bytes_only | raw_byte_at | safe: loop guard i < byte_len(s) at L502 |
| 517 | written_exponent | raw_byte_at | safe: guarded by `i < n &&`, n = byte_len(s) |
| 518 | written_exponent | raw_byte_at | safe: inside the same `i < n` branch |
| 526 | written_exponent | raw_byte_at | safe: loop guard i < n |
| 544 | decimal_of | raw_byte_at | safe: guarded by `n > 0 &&`, index 0 |
| 545 | decimal_of | raw_byte_at | safe: guarded by `n > 0 &&`, index 0 |
| 548 | decimal_of | new_list | safe: constant KEPT_DIGITS + 1 = 801 |
| 554 | decimal_of | raw_byte_at | safe: loop condition `i < n &&` short-circuits the read |
| 554 | decimal_of | raw_byte_at | safe: same condition (second read in the same boolean expression) |
| 555 | decimal_of | raw_byte_at | safe: inside the loop, i < n |
| 565 | decimal_of | poke | safe: guarded on L564 by count < KEPT_DIGITS (800); list has 801 slots |
| 587 | decimal_of | raw_byte_at | safe: inside `if i < n` |
| 597 | decimal_of | poke | safe: dropped_nonzero is only set in the else branch where count >= 800, and count never exceeds 800; index 800 < 801 |
| 641 | big_add_small | poke | safe: loop guard i < a.len() |
| 1405 | big_shifted_right | new_list | safe: a.len() |
| 1412 | big_shifted_right | poke | safe: loop guard i + words < a.len() with words = n / 32 >= 0 (n = -power > 0 at the only call, rounded_scaled L1395), so i < a.len() |
| 1423 | big_div_small | poke | safe: i runs a.len() - 1 down to 0 |
| 1465 | with_point | raw_byte_slice | safe: digits in 1..=20 by to_fixed_problem (compiler/closures.zt:207 guarded_routine on every to_fixed, also as a function value: probe p_fixed); len(padded) >= digits + 1 so 1 <= cut <= len; slice(0, cut) |
| 1465 | with_point | raw_byte_slice | safe: same bounds; slice(cut, len(padded)) |
| 1480 | padded | new_str | SUSPECT -> CONFIRMED: pad_left/pad_right with width >= 2^48 (Str `a`, fill `x`). Size = byte_len(s) + missing * byte_len(fill) is exact and overflow-checked, but new_str has no upper bound: size_class (compiler/rt.zt:1637) gives class 4*bits(n+15), CLASS_COUNT is 192 (rt.zt:35), so n > 2^47 reads class_sizes[>= 192] past the table; alloc returns an undersized block (observed header class 0xc4 = 196, length 2^48). Probe p_pad: exit 139 (SIGSEGV) for 2^48..2^52, 2^55, 2^60; exit 133 (brk trap) for 2^46, 2^47, 2^58, 2^61, 2^62, INT_MAX-0..20; run and --no-opt identical |
| 1483 | padded | put_str | safe for the computed size (writes len(s) once, at <= n); but see L1480: the allocation behind `text` is undersized when n > 2^47 |
| 1487 | padded | put_str | CONFIRMED (crash site) when n > 2^47: this fill loop is the store that faults (lldb: runtime.padded+652, `str x13,[x14]` at 0x100077ff9 crossing into unmapped 0x100078000, block started at 0x100074010); otherwise safe: exactly `missing` fills of byte_len(fill) bytes, total = n |
| 1491 | padded | put_str | safe for the computed size (`left` branch writes s last, at + len(s) = n); same L1480 caveat |
| 1508 | chars_before | raw_byte_at | safe: end = at from find_text(s, part, 0), 0 <= at < byte_len(s) (or 0 for an empty part); loop i < end |
| 1532 | parse_int | raw_byte_at | safe: guarded by n > 0, index 0 |
| 1532 | parse_int | raw_byte_at | safe: same guard |
| 1533 | parse_int | raw_byte_at | safe: inside the n > 0 branch, index 0 |
| 1541 | parse_int | raw_byte_at | safe: loop guard i < n |
| 1562 | continuation | raw_byte_at | SUSPECT -> CONFIRMED through trim_text for invalid UTF-8: reads i+1..i+3 past the lead byte with no length check. Safe for valid UTF-8 (a lead byte is followed by its continuation bytes inside s). Invalid Strs are reachable: args() and getenv() are not validated (p_inv2 `padl`/`len`: byte_len 1 len 0 for \x80). Probe: trim(arg \xe2\x80) exits 138 |
| 1566 | code_at | raw_byte_at | SUSPECT (invalid UTF-8 only): i is start < n (L1592) or `at` from the backward walk, which can be < 0 for a string that starts with continuation bytes (reads header bytes before the data); safe for valid UTF-8 |
| 1580 | width_at | raw_byte_at | safe: call sites pass i = start < n (L1593 inside the `start < n` loop) |
| 1598 | trim_text | raw_byte_at | SUSPECT -> CONFIRMED with invalid UTF-8: the walk `at -= 1` over continuation bytes has no lower bound (can go below start and below 0: reads the object header, or before it); with `" \x80"` the walk stops on the space at index 0 < start = 1 and the slice below gets end < start. Safe for valid UTF-8: the last char starts at >= start |
| 1606 | trim_text | raw_byte_slice | CONFIRMED: raw_byte_slice(s, start, end) with start > end. start can pass n (L1593: start += width_at over a truncated lead byte, e.g. \xe2 alone decodes as U+2000) or end can fall below start (L1604: end = at over a continuation byte). Probes: trim of arg \x20\x80 -> exit 138 (SIGBUS); \xe2 -> 138; 20 spaces + \x80 (heap Str) -> exit 139 (SIGSEGV); getenv BADVAL=\x20\x80 -> 138. run and --no-opt identical. Source of invalid Strs: args(), getenv() (std.native arg_text / getenv_result, outside this slice) |
| 1614 | char_count | raw_byte_at | safe: loop guard i < n |
| 1640 | show_str | new_list | safe: 2n + 2 with n = byte_len(s) (no overflow: n <= capacity); every slot used is written |
| 1641 | show_str | poke | safe: index 0 of a (2n+2)-slot list |
| 1645 | show_str | raw_byte_at | safe: loop guard i < n |
| 1648 | show_str | poke | safe: at <= 2i + 1 <= 2n - 1 before the byte, so at < 2n + 2 |
| 1649 | show_str | poke | safe: at + 1 <= 2i + 2 <= 2n < 2n + 2 |
| 1652 | show_str | poke | safe: at <= 2i + 1 <= 2n - 1 |
| 1657 | show_str | poke | safe: closing quote at <= 2n + 1 < 2n + 2 |
| 1658 | show_str | str_from_bytes | safe: at + 1 <= 2n + 2 = len(out); items 0..at all written, each 0..255 |
| 1669 | truncate | raw_byte_at | safe: loop guard at < n |
| 1677 | truncate | raw_byte_slice | safe: at is a loop index stopped in [0, n]; slice(0, at). Only reached from the internal OShow (compiler-fixed limit), not from a user name |
| 1687 | message_lines | raw_byte_at | safe: `end < n &&` short-circuits |
| 1691 | message_lines | raw_byte_at | safe: end < n and line_end > start >= 0, so line_end - 1 in [0, n) |
| 1694 | message_lines | raw_byte_slice | safe: start < n (loop guard), start <= line_end <= end <= n |
| 1758 | str_slot_order | new_list | safe: n = keys.len(); later writes are checked index stores |
| 1759 | str_slot_order | new_list | safe: n = keys.len() |
| 1773 | int_slot_order | new_list | safe: n = keys.len() |
| 1774 | int_slot_order | new_list | safe: n = keys.len() |
| 1838 | sort_words | new_list | safe: n = end - start > SMALL_SORT (32) > 0 |
| 1839 | sort_words | new_list | safe: same n |
| 1885 | digit_counts | new_list | safe: passes * buckets, constants (6 * 2048 or 8 * 256) |
| 1912 | bucket_starts | new_list | safe: buckets, constant 2048 or 256 |
| 1943 | char_run | raw_byte_slice | safe, conditional on the compiler: reached only when end > start and chars(s) was empty (ASCII view). char_run replaces a loop that did `run + cs[i]` for i in start..end, and that loop keeps its checked char_at / checked_byte_at (compiler/char_views.zt fuse_char_run removes only the concat), so any index outside 0..len(s) aborts before the exit. Probes p_runs, p_runs2: out-of-range start/stop abort with `index N is out of bounds`, run and --no-opt. Depends on bounds.zt proofs when the check is elided; not user-reachable by name |

# std.native audit: every unchecked primitive and its call sites

Status: done (branch `native-audit`, as built in §8). Method: capabilities.md §2 (H1-H4): a probe per suspected hole, one
commit per fix with its fixture.

User code cannot break memory safety: no pointers, no `unsafe`, no FFI, every index, overflow and slice checked. The
claim rests on what user code cannot see, and this note audits the part never audited before: the std bodies that
import `std.native` (lib/runtime.zt, lib/std/*.zt) and the compiler passes that lower user code into the same
unchecked primitives.

## 1. Object layout the contracts refer to

- Heap `Str` / `Bytes`: word 0 = header (size class in the top byte, reference count below), word 1 = byte length,
  data from offset 16. Capacity = class bytes - 16 (`capacity_bytes`). The length never exceeds the capacity.
- Inline `Str` (native targets only, bit 63 set): up to 7 bytes in the register itself. A read of an inline string
  at any index is a shift of a register, never a memory access. Routines that need memory box an inline string into
  the scratch block `box_a` first (`box_inline`).
- `List[T]`: word 0 header, word 1 length, 8-byte items from offset 16.
- wasm: no inline strings, same heap layout in linear memory. An access outside an object does not trap there; it
  reads or overwrites the neighbouring object.
- x86-64: translated from the arm64 instruction by instruction (compiler/x64_translate.zt maps the conditions one to
  one), so every arm64 contract below holds there unchanged.

## 2. Contract table

"Checked" means the implementation itself keeps the access inside the object for every argument value.

| Primitive | Reads / writes | Precondition | arm64 + x86-64 | wasm |
|---|---|---|---|---|
| `raw_byte_at(s, i)` | reads 1 byte at data + i | 0 <= i < byte_len(s) | heap: unchecked `ldrb`; inline: register shift | unchecked `load8` |
| `str_word(s, at)` | reads 8 bytes from at | none | checked: at >= len (unsigned) gives the past-end value, short tails read the last 8 bytes of the object | checked |
| `raw_byte_slice(s, a, b)` | copies bytes a..b into a new Str | none (total since dee1ac2) | clamps a and b to [0, len], an empty range gives "" | same |
| `str_from_bytes(xs, a, b)` | copies items a..b of a List[Int] as bytes | 0 <= a <= b <= len(xs) | unchecked (`str_from_words`) | unchecked |
| `new_str(n)` | allocates n bytes, length n, bytes not initialised | n >= 0; caller writes all n bytes before the text escapes | a size class >= CLASS_COUNT aborts with out of memory (859fe1d) | same |
| `new_list(n)` | allocates n zeroed items | n >= 0 | byte count saturates, then the class check aborts (859fe1d) | same |
| `reserved_texts(n)` | allocates room for n items, length 0 | n >= 0 | byte count saturates, then the class check aborts (859fe1d) | same |
| `put_str(dst, at, text)` | writes len(text) bytes at dst data + at, returns at + len | 0 <= at, at + len(text) <= capacity(dst) | inline text: checked against capacity for the 8-byte store; heap text: unchecked `copy_bytes` | unchecked |
| `poke(xs, i, v)` | writes 8 bytes at item i | 0 <= i < capacity(xs) in items | unchecked | unchecked |
| `put_le64` / `put_be64(b, at, v)` | writes 8 bytes at data + at | 0 <= at, at + 8 <= capacity(b) | unchecked | unchecked |
| `put_le16(b, at, v)` | writes the low 2 bytes of v at data + at (std.compress `prev` only) | heap b, 0 <= at, at + 2 <= capacity(b) | unchecked `strh` | none (Bytes is a wasm build error) |
| `put_str_word(s, at, word)` | writes 8 bytes of word, little-endian, at data + at (std.calendar only) | 0 <= at, at + 8 <= capacity(s); caller sets the length after | unchecked | unchecked |
| `put_range(dst, at, src, from, n)` | copies n bytes | 0 <= n, 0 <= at, at + n <= capacity(dst), 0 <= from, from + n <= len(src) | unchecked | unchecked |
| `set_byte_len(s, n)` | writes the length word | 0 <= n <= capacity, bytes 0..n written | unchecked | unchecked |
| `scan_byte(s, byte, a, b)` | reads a..b | none (clamped to [0, len] since dee1ac2) | clamped, b < a scans nothing | clamped |
| `ascii_range(s, a, b)` | reads a..b | none (clamped to [0, len] since dee1ac2) | clamped | clamped |
| `scan_escape(s, a, b)` | reads a..b | none (clamped to [0, len] since dee1ac2) | clamped before the first load | clamped |
| `ascii_case(s)` | reads all of s | none | checked (whole object) | checked |
| `find_byte` (compiler builtin) | reads from i to len | none | checked: stops at len (unsigned) | checked |
| `ascii_char(b)` | none (tags a register) | 0 <= b < 128 for a meaningful char | no memory | reads the static ASCII table at 24 * b: unchecked |
| `sys_read(fd, buf, at, n)` | kernel writes up to n bytes at data + at | 0 <= at, at + n <= capacity(buf) | unchecked | unchecked |
| `sys_write(fd, s, at, n)`, `sys_send(..)` | kernel reads n bytes at data + at | 0 <= at, at + n <= len(s) | unchecked | unchecked |
| `sys_sendto(fd, data, address)` | kernel reads byte_len(data) bytes at data + 16 and byte_len(address) bytes of `sockaddr` (none when `address` is empty: a null address, the connected peer) | none: both lengths come from the objects' own length words; an inline argument is boxed first. Call sites: `udp_send_result` (`""`) and `udp_send_to_result` (each `sockaddr` `socket_addresses` built); both refuse a datagram over 65,507 bytes before the call | total | n/a (std.net datagrams are a wasm build error) |
| `sys_recvfrom(fd, buffer, address)` | kernel writes at most byte_len(buffer) bytes at buffer + 16 and at most byte_len(address) - 8 bytes of `sockaddr` at address + 24; the first 8 bytes of `address` hold the `socklen_t` the kernel updates | `address` on the heap and at least 8 bytes long, else -EINVAL (-22) before any system call; `buffer` length from its length word (an inline buffer is boxed into the scratch block, so the kernel writes only there). Call site: `receive_from_result`, `new_str(65,536)` and `new_str(SOCKADDR_SLOT + SOCKADDR_SPACE)` | checked (address), total (buffer) | n/a |
| `sys_terminal(fd, request, buffer)` | kernel reads (set) or writes (get) 80 bytes of `termios` at buffer + 16, or writes 8 bytes of `winsize` (window) | request 0 (get), 1 (set) or 2 (window), compared unsigned so a negative request is refused too; `buffer` on the heap and at least 80 bytes long (get, set) or 8 (window); else -EINVAL (-22) before the `ioctl`. Call sites: `raw_mode_result` (`new_str(TERMINAL_SETTINGS_BYTES)`, 80) and `terminal_size_value` (`new_str(WINDOW_SIZE_BYTES)`, 8) | checked | n/a (raw terminal is a wasm and web build error) |
| `terminal_keep(settings)` | copies 80 bytes from settings + 16 into the runtime's `.bss` copy that every restore path writes back | `settings` on the heap and at least 80 bytes long, else -EINVAL (-22); keeps only the first call (an armed word), later calls return 0. Without a terminal function in the program the `.bss` copy does not exist and the call returns -ENOSYS (-38). Call site: `raw_mode_result`, the buffer `sys_terminal` just filled | checked | n/a |
| `terminal_restore()`, `terminal_hold(signo, hold)`, `key_wait(millis)` | `ioctl` set from the `.bss` copy when armed; `sigaction` for one signal; a `ppoll` / `kevent` wait on stdin and SIGWINCH | no address argument. Call sites pass only `held_signals()` (Interrupt, Terminate, Hangup) and `millis_left` / `SEQUENCE_WAIT_MILLIS`; a direct `std.native` call with another `signo` is NOT audited | total: nothing is read or written through an address the program supplied | n/a |
| `sys_pread(fd, buffer, at, count, offset)` | kernel writes up to count bytes at buffer + 16 + at | `buffer` on the heap (an inline one is refused), 0 <= at, 0 <= count, 0 <= offset, count <= byte_len(buffer), at <= byte_len(buffer) - count; else -EINVAL (-22) before the system call. Call site: `file_read_at_result`, a `new_str(wanted)` buffer where `wanted` is `count` up to 64 KiB, otherwise `min(count, size - offset)` from `sys_fstat` (§5.4 item 7) | checked | n/a (§5.1 is a wasm and web build error) |
| `sys_pwrite(fd, data, at, count, offset)` | kernel reads count bytes at data + 16 + at (an inline `data` is boxed first) | 0 <= at, 0 <= count, 0 <= offset, count <= byte_len(data), at <= byte_len(data) - count; else -EINVAL. Call site: `file_write_at_result` | checked | n/a |
| `sys_ftruncate(fd, size)`, `sys_fsync(fd)` | none (no buffer) | size >= 0, else -EINVAL. Call sites: `file_truncate_result`, `file_sync_result`, `checked_sync_dir` | checked | n/a |
| `sys_file_lock(fd, kind, offset, length)` | builds `struct flock` in its own 32-byte frame; kernel reads it | kind 0, 1 or 2 compared unsigned (a negative kind is refused too), offset >= 0, length >= 0; else -EINVAL. Call sites: `file_lock_result`, `file_unlock_result` (kind from an immediate) | checked | n/a |
| `sys_fstat(fd, buffer)` | kernel writes `statx` (Linux) or `stat` (macOS) at buffer + 16 | `buffer` on the heap and at least 256 bytes long (what `info_of` reads), else -EINVAL. Call sites: `descriptor_size`, `checked_sync_dir` (`new_str(STAT_BUFFER_BYTES)`) | checked | n/a |
| `sys_getdents`, `sys_accept`, `sys_getsockname`, `sys_readlinkat` | kernel writes into the buffer | none | size taken from the buffer's own length word | n/a |
| `sys_pipe`, `sys_wait4`, `sys_stat_at`, `sys_fcntl_path`, `sys_poll(fds, n, ..)` | kernel writes a fixed-size record (poll: n records) | buffer at least that size | unchecked | n/a |
| `sys_signal_claim(signo)`, `signal_take(mask)`, `signal_sleep(seen, millis)` | one runtime word (pending bits) and `sigaction` / futex or ulock wait on that word; no heap object, no caller buffer | no address argument. Call sites (`signal_before`) pass only the five numbers of the `Signal` enum and `millis` clamped by `millis_left`; the result of a direct `std.native` call with another `signo` or `mask` is NOT audited | total: nothing is read or written through an address the program supplied | n/a (signals are not on wasm) |
| `sys_exit_descriptor(pid)` | Linux `pidfd_open`; macOS shim `_kqueue_for_child_exit`: one 32-byte `kevent` record in its own stack frame | none (pid only). Call sites: `reaped_before` (`run` with a deadline) and `started_child`; a result < 0 falls back to `run`'s `wait4(WNOHANG)` backoff | total: no address argument; the record has a fixed size the shim allocates | n/a (std.process is a wasm build error) |
| `child_enter(pid)`, `child_leave(slot)` | one word of the program's child table (`.bss`, `CHILD_LIMIT` words): claim by compare-and-swap of an empty word, clear by a release store | none. Call sites: `started_child` (a result < 0 kills and reaps the child and returns `Err`) and `child_left` (passes the slot `child_enter` gave, then sets it to -1) | checked: `child_enter` scans only indexes below `CHILD_LIMIT` and returns -1 when full; `child_leave` ignores a slot outside [0, `CHILD_LIMIT`) (unsigned compare) | n/a |
| path arguments (`sys_open*`, `sys_stat_at`, `sys_mkdir*`, `sys_unlink*`, `sys_access`, `sys_connect` address, ..) | kernel reads a NUL-terminated name or a sized record | text ends in a NUL / record has the stated size | unchecked | n/a |
| `sys_getrandom(b, at, n)` | kernel writes n bytes at data + at | 0 <= at, at + n <= capacity(b) | unchecked | n/a |
| `hex_encode`, `hex_decode`, `base64_encode`, `base64_decode` | write the output buffer | output capacity fits the encoded / decoded size | kernel contract table in native-audit/std-crypto-json-sandbox.md | same file |
| hash and AEAD kernels (`*_blocks`, `*_final`, `gcm_aes_*`, `expand_key_asm`, `encrypt_block_asm`) | read `data` from at, write `out` / `state` | at, count inside `data`; fixed sizes for state, key, tag; `gcm_aes_enc` / `gcm_aes_dec` read and write up to 15 bytes past the last full 16-byte block of the object they are given, so every caller passes a heap block of at least 16 bytes; `gcm_aes_dec`'s source is not boxed | kernel contract tables in native-audit/std-tls-crypto.md and std-crypto-json-sandbox.md | n/a |
| `object_address`, `object_at`, `take_object`, `keep_object` | reinterpret an address as a value of type T | the slot was written with a T and is still alive | no check (type confusion family, §5) | same |
| `mul_high`, `float_from_bits`, `set_dit`, `clear_dit`, integer-only syscalls (`sys_close`, `sys_kill`, `sys_fcntl`, `sys_lseek`, `sys_listen`, ..), `arg_count`, `next_random`, `task_identity`, `running_task` | no memory | none | n/a | n/a |

`raw_byte_at` and `scan_byte` are also declared on `Bytes` (lib/native.zt, for std.text's `Bytes` forms of
`byte_index_of`). `erase_bytes` (pass 3) turns a `Bytes` into the same object as a `Str` before any backend sees it,
so both rows hold unchanged for a `Bytes` argument, with `b.len()` for `byte_len(s)`.

## 3. Compiler passes that emit unchecked primitives

| Pass | Emits | Verdict |
|---|---|---|
| lower.zt `for b in bytes` (listed_items) | `raw_byte_at(items, at)` | safe: `length = byte_len(items)` of the same SSA value, the hidden counter starts at 0, steps by 1 and the body runs only under `at < length`; user code cannot assign the counter |
| char_views.zt `rewrite_for_ascii` | `raw_byte_slice(text, a, b)` from `char_run` | safe: `char_run` is fused only from `run = run + char_at(text, view, i); i += 1` loops (`run_at`: initial "" , counter stepped by exactly 1); the per-iteration `char_at` stays (only a dominated identical `char_at` is removed, `next_shadowed_char_at`), so every index in [start, counter) was bounds-checked before the run is cut; `char_run` returns "" for end <= start |
| joined.zt `without_trailing_sep` | `raw_byte_slice(text, 0, max(byte_len(text) - k, 0))` | safe: k = byte_len(sep) > 0 (the empty separator takes the other branch), so 0 <= end <= byte_len(text) |
| split_loops.zt `fuse` | `find_byte(text, b, at)` then `raw_byte_slice(text, at, end)` | safe: `find_byte` returns a value in [at, len] when at <= len and returns at itself otherwise (unsigned compare), so the slice length end - at is never negative and a slice at at > len has length 0 and reads nothing; `at` only ever takes 0 or end + 1 (`plan` rejects any other header argument) |
| pipelines.zt `lone_stage_func` | `unfilled_list(count)`, `reserved_texts(count)` | **finding F1** (§6): `count = range_count(low, high)` is `wrapping_sub(high, low)`, negative on overflow; and `unfilled_list` computes `(n + 2) << 3` without an overflow check |
| maps.zt, bounds.zt | `new_list(capacity)` | maps: capacity is a power of two from the table growth rule; bounds: reads facts only |

## 6. Findings

### F1. Item counts wrap the allocation size (allocator, `range`, `unfilled_list`, `reserved_texts`)

Probes (macOS arm64, 2026-11-25, main a4a9ce8):

- `let xs = range(-1, 9_223_372_036_854_775_807).map(fn(x) { x + 1 })` then `xs.len()` prints
  -9223372036854775808 and `xs[3]` prints 0: a read outside the 16-byte block (optimized; `--no-opt` segfaults).
- `range(0, 2305843009213693952).map(fn(x) { x + 1 })` segfaults, optimized and `--no-opt`.

Root causes, all in the trusted base:

1. `rt.range` (compiler/rt.zt `emit_range`): `subs` high - low overflows for spans above INT_MAX and `csel GT`
   keeps the wrapped negative count (N == V after a signed overflow). The same shape is `range_count` in
   pipelines.zt (`wrapping_sub` + `OpGt`).
2. Item counts become byte sizes with `(n + extra) << 3` (`words_to_bytes` in rt.zt, the inline `reserved_texts` /
   `unfilled_list` code in codegen.zt, wasm `words_to_bytes`): n >= 2^61 wraps to a small size while the length word
   keeps n, so the fill loop (`cmp` / `b.hs` unsigned) writes past the block.
3. `rt.alloc` large path: sizes with a class >= CLASS_COUNT (192, i.e. >= 2^47 bytes, and every "negative" size)
   index `large_cache` past its 1 + 2 * LARGE_SLOTS words before `mmap` gets the chance to fail.

Fix (planned): the allocator rejects a class >= CLASS_COUNT on the large path only (no cost on the paged path) with
an "out of memory" abort; every count-to-bytes conversion saturates (count unsigned above 2^44 becomes a size that
hits that check); `range` and `range_count` treat a span that overflows as an allocation that cannot succeed.
Fixtures: tests/native/range_span_overflow.zt (both probes, expect the abort).

### F2. `entry_name` slices to `find_text(entry, "=", 0)` = -1 (lib/runtime.zt ~L7546, via `granted_environment` ~L7562)

A startup environment entry without `=` (`FOO`, legal in an envp) makes `raw_byte_slice(entry, 0, -1)` copy 2^64 - 1
bytes: SIGBUS (exit 138), optimized and `--no-opt`. Reached by any `std.process` `run` / `command` in a program built
with `--allow-run` and an `--allow-env` that is not all (or none). `cmd.env` entries are safe (command_problem
rejects them before L7551). Probe: build `env_noeq.zt` with `--allow-run=true`, exec it with envp
`PATH=/usr/bin:/bin FOO` (ctypes execve, `exec_env.py`). Fix: skip (or keep whole) entries with no `=`; and make
`raw_byte_slice` total (b < a gives "").

### F3. The policy object graph is shared by tasks without the SHARED bit (`active_policy`, ~L5966 `object_at`)

`object_at` does `inc_rc` on the Policy written once by `policy_start`; field copies and drops in two threads then run
the non-atomic refcount path on main-heap objects and free live policy objects. Probe `env_race.zt` (main + 2 tasks,
300k `getenv("HOME")` each, `--allow-env=HOME`) crashes 3/3 (also `--no-opt`); `exists()` under `--allow-read=.` the
same; no policy: clean. lldb: EXC_BAD_ACCESS in `drop` on a freed header. d1-threads.md (~L145) covered the table word,
not the refcounts behind it. Fix options: mark the policy graph SHARED at `policy_start` (same as the TLS root store,
threads.zt share_kept_store), or read it without counting (borrow).

Full verdict table for lib/runtime.zt 5901-7852: native-audit/runtime-5901-7852.md (102 rows).

### F4. `execve_arrays` builds the argv/envp pointer array on the stack with no bound (codegen.zt ~L4460-4482)

`spawned_output` (runtime.zt ~L5665) calls `sys_spawn` with argc = args + 1; `execve_arrays` subtracts
16 * ((argc + envc + 3) / 2) from SP with no limit or probe. From about 134.08M arguments the array starts below the
1 GiB task span's stack: the stores run through the context block into the PROT_NONE guard (SIGBUS 138 at 134.09M,
SIGSEGV 139 at 140M, same with `--no-opt`; up to 134.07M the kernel's E2BIG comes back as `Err`). Probe
`spawn_args.zt N` (`run("/usr/bin/true", range(0, N).map(fn(i) { "" }))`, peak RSS 2.3 GB). Same pattern in
`rt_emit_exec` (rt.zt ~L4303, `sys_exec`), not probed. Fix: `Err` (E2BIG text) in the std body when argc + envc or the
blob passes an ARG_MAX-like bound, before `sys_spawn` / `sys_exec`.

### Not memory: checked aborts where the docs promise `Err`

- `chunk_size` (runtime.zt ~L4730) multiplies size * 16 before its 15-digit check: a chunk-size line of >= 16 hex
  digits with value >= 2^63 aborts with integer overflow instead of `Err` (remote, via read_response / http_get /
  read_request). Probe `chunk_abort.zt`.
- `run("  ", [])` aborts in `arguments_hint` (~L5401, `words[0]` after dropping empty words). Probe `hint_abort.zt`.
- `reaped_status` (~L5073) ignores sys_wait4's result and reads an uninitialised new_str(8) when wait4 fails (in
  bounds; garbage status only; no trigger found).

Full verdict table for lib/runtime.zt 3944-5900: native-audit/runtime-3944-5900.md (152 rows).

### F5. Invalid UTF-8 from `args()` / `getenv()` breaks the char decoders (runtime.zt ~L1562-1606, from the stopped slice-1 audit)

`args()` and `getenv()` do not validate UTF-8, so a Str can hold `\x80` or a truncated lead byte. `trim_text` then
steps past the end (`start += width_at` over a lone `\xe2`) or walks continuation bytes below start / below 0, and
`raw_byte_slice(s, start, end)` gets end < start: `trim` of arg `\x20\x80` or `\xe2` exits 138 (SIGBUS), 20 spaces +
`\x80` exits 139, getenv `BADVAL=\x20\x80` 138; run and `--no-opt` identical. `continuation` (~L1562) and `code_at`
(~L1566) read i+1..i+3 / below 0 with no length check. Probes p_trim.zt, p_inv.zt, p_inv2.zt. Fix to decide in part
2: validate (lossy-decode) at the two entry points, so every Str stays valid UTF-8, plus total raw_byte_slice.

### F6. `pad_left` / `pad_right` with width >= 2^47 hit the allocator hole of F1.3 (runtime.zt ~L1480 `padded`)

The size is exact and overflow-checked, but new_str(n) for n > 2^47 gets a class >= CLASS_COUNT: undersized block,
the fill loop (`put_str` ~L1487) faults (lldb: padded+652). Exit 139 for 2^48..2^52, 133 (brk) for 2^46/2^47 (real
OOM). Probe p_pad.zt. Same fix as F1 point 3.


## 7. Mutation adequacy (macOS arm64 + wasm, 2026-11-25, on main d7fb36c)

Each new guard removed alone, compiler rebuilt, the fixtures named below rerun (driver kept with the part-5 handoff,
`2026-11-25-native-audit-mutate.py`). 17 of 19 caught; the two F2 guards survive alone because the total
`raw_byte_slice` (F5) already turns `raw_byte_slice(entry, 0, -1)` into "", which names no variable, the same result
as the guard. Removing the F2 guard and the arm64 `raw_byte_slice` bound together makes probe env_noeq exit by SIGBUS,
so F2 is defense in depth and the probe covers it; a golden fixture cannot pass an envp entry without `=`.

| Guard removed | Caught by |
|---|---|
| F1 words_to_bytes saturation (arm64) | native range_huge_count, range_span_overflow |
| F1 alloc class check (arm64) | native range_huge_count, range_span_overflow, pad_huge_width |
| F1 count_to_bytes saturation (wasm) | wasm range_huge_count (memory access out of bounds), range_span_overflow |
| F1 alloc class check (wasm) | wasm range_huge_count, range_span_overflow, pad_huge_width |
| F2 entry_name without `=` | survives alone (equivalent behind F5); with the slice bound also removed: probe env_noeq SIGBUS |
| F2 granted_environment empty name | survives alone, same reason |
| F3 share_object(policy) | capabilities policy_tasks, 3 of 3 runs |
| F4 fits_exec in spawned_output | net process_limits |
| F4 fits_exec in exec_problem | net process_limits (macOS: the kernel answers an empty image with Exec format error) |
| F5 valid_text in args() / getenv() | capabilities invalid_utf8 |
| F5 raw_byte_slice bound (arm64 / wasm) | std.json test "raw_byte_slice outside the text is empty" (SIGBUS / wasm trap) |
| F5 scan_byte, ascii_range, scan_escape clamps (arm64), scan clamps (wasm) | std.json test "scans clamp their bounds to the text" |
| chunk_size digit cap | net http_client ("huge chunk") |
| arguments_hint with no words | net process_limits ("blank") |
| child table bound in `child_enter` (os-primitives stage 2, 2026-12-04, macOS arm64) | probe child_limit (with `ulimit -n 8192`): "started 1030, refused 0" instead of "started 1024, refused 6"; the 6 extra claims write past the table without a crash, so only the probe's output shows it. No golden test can reach the bound: every live child holds 3 descriptors and the default soft limits are 256 (macOS) and 1024 (Linux) |
| slot bound in `child_leave` | not reachable alone: its only caller (`child_left`) passes `child_enter`'s slot or nothing; the runtime's `slot >= 0` guard and the assembly bound cover each other (defense in depth, as F2); argued, not run |
| address bound in `sys_recvfrom` (os-primitives stage 3, 2026-12-04, macOS arm64) | probe recvfrom_address.sh (a test added to a copy of std.csv, which may import `std.native`): with the length compare in `recvfrom_address` replaced by a branch, `received_with(new_str(4))` is 8 instead of -22 (the kernel wrote a 16-byte `sockaddr` into a 4-byte object; no crash, the size class has room). User code cannot reach it: `std.native` is not importable outside std, and the one call site passes a 36-byte buffer (8 + 28, room for `sockaddr_in6`) |
| request, settings, window and inline bounds in `sys_terminal`, size bound in `terminal_keep` (os-primitives stage 4, 2026-12-04, macOS arm64) | probe terminal_bounds.sh (tests added to a copy of std.csv, stdin `/dev/null`; a valid call on fd 999 returns -EBADF, a refused one -EINVAL): unmutated 18 passed. One mutant per bound, each 17 passed and 1 failed in its own test: the `HI` branch on the request removed (request 3 reaches the `ioctl`), the 80-byte settings bound set to 0 (`new_str(79)` reaches it), the 8-byte window bound set to 0 (`new_str(7)` reaches it), the 80-byte bound in `terminal_keep` set to 0 (`new_str(79)` is kept); the inline check removed: the inline buffer is read as an address, signal 11 (2 tests). User code cannot reach them: `std.native` is not importable outside std, and the call sites pass 80- and 8-byte heap buffers |
| bounds in `sys_pread`, `sys_pwrite`, `sys_ftruncate`, `sys_file_lock`, `sys_fstat` (os-primitives stage 5, 2026-12-04, macOS arm64) | probe file_offset_bounds.sh (tests added to a copy of std.csv, stdin `/dev/null`; a valid call on fd 999 returns -EBADF, a refused one -EINVAL): unmutated 27 passed. 13 mutants, one per bound; 10 caught in their own test: pread inline, pwrite inline boxing (2 tests), at < 0 (pread and pwrite), offset < 0, at > len - count (2), lock kind, lock offset, lock length, fstat 256-byte bound, fstat inline. 3 not caught on macOS: count > len is equivalent (at > len - count already refuses it for at >= 0); count < 0 and size < 0 reach a kernel that answers -EINVAL itself before -EBADF (Darwin refuses a size_t count past INT_MAX and a negative length), so on macOS they are defended twice. Linux arm64 (Docker, the same probe with compilers built from the branch): unmutated 27 passed; count < 0 is caught in 2 tests (`sys_pread` and `sys_pwrite`: the kernel answers -EBADF for fd 999 before it looks at the count); size < 0 is not caught there either, since `do_sys_ftruncate` refuses a negative length before it looks up the descriptor, so that bound is defended twice on both systems. User code cannot reach them: `std.native` is not importable outside std, and the call sites pass non-negative values (the `*_problem` aborts run first) |

Linux check of the F4 guard in `exec_problem` (arm64 container): with the `fits_exec` guard removed, `exec([], too_many)`
prints the same text, the kernel's own E2BIG (the arguments are copied before the image format is checked), so on Linux
this mutant survives `process_limits`; macOS catches it (Exec format error). The `fits_exec` guard in `spawned_output`
is caught on both.

## 8. As built

Fix commits (all on `native-audit`, each with its fixture): F1 859fe1d (allocation sizes that cannot exist abort with
out of memory; also closes F6), F2 6cc871d, F5 208693b (args() / getenv() decode lossily) and dee1ac2 (raw_byte_slice
and the byte scans are total), F3 844ae50, F4 c14b57c, chunk size fd867c5, blank program name 1c533bd, N1 70f2ef1
(`parse_json` of a word cut inside a character is `Err`). Fuzz coverage of std calls at edge arguments: 22d5038.

Re-run for os-primitives stage 6 (2026-12-04, main c400084f): the probes `recvfrom_address.sh` (13 passed),
`terminal_bounds.sh` (18), `file_offset_bounds.sh` (27) and `child_limit.zt` ("started 1024, refused 6") give the
same results on macOS arm64 and on Linux arm64 (Docker). The mutants above were not run again: since the commits
they were measured on, no change touched the bounds they remove. The signal intrinsics have no bound to mutate (no
address argument); what they are not audited for is in their row.

Verdict tables (one row per memory-touching call site; no row left a hole beyond the findings above):

| File | Rows |
|---|---|
| native-audit/runtime-1-1952.md | 81 |
| native-audit/runtime-1953-3943.md | 209 |
| native-audit/runtime-3944-5900.md | 152 |
| native-audit/runtime-5901-7852.md | 102 |
| native-audit/std-tls.md | 42 |
| native-audit/std-tls-crypto.md | 44 |
| native-audit/std-crypto-json-sandbox.md | 75 |

Latent internal preconditions, safe by their callers today: `aes_gcm_seal_in_place` and `aes_gcm_open_range` check
nothing about `at` / `len` themselves (their two callers in tls.zt pass constants); the GCM kernels need a heap block of
at least 16 bytes.

A/B against main 7ee7da0 (compiler built from each tree, 16 benches, arm64 container, best of N): geomean 1.009x
(bar <= 1.01x met), binaries +0.09% (about +120 bytes of 149 KB, bar <= +1% met), peaks equal. One program misses the
per-program bar of 1.02x: binary_trees 1.04-1.05x (word_freq 1.009x and pipeline 0.997x on a quiet rerun). Bisect:
F1 alone (859fe1d) is 0.999x, the step to dee1ac2 (F5, plus F2 and the lossy decoding) is 1.035x. The hot functions of
binary_trees (`make`, `count`, `rt.alloc`, `rt.free`) have the same instruction counts in both binaries; the 120
bytes of new runtime code (the clamps in `raw_byte_slice` and the scans, `valid_text`) shift every later code address,
so the slowdown is classified as a code layout shift, not as a cost of a guard; not proven by a layout experiment.

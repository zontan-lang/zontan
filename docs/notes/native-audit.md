# std.native audit: every unchecked primitive and its call sites

Re-issued 2026-12-19 (memory-safety stage 8, [memory-safety](memory-safety.md) §8): §2 and §3 against main b84eded6;
see the note at the head of §2. §6 and §7 stay as history.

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

Re-issued 2026-12-19 (memory-safety stage 8). Every routine, call-site helper and primitive the rows below name was
looked up in `compiler/` and `lib/` on main b84eded6, and each row's primitive was read in `lib/native.zt`, its
`codegen.zt` branch and its `wasm_codegen.zt` branch. What changed since the drafts of 2026-12-08 and 2026-12-12:
no row's primitive is gone from `lib/native.zt` except `raw_byte_at` (removed 2026-12-08, as the row text says);
`encrypt_block_asm` and `expand_key_asm` are now `emit_encrypt_block` and `emit_expand_key` in
`compiler/gcm_kernels.zt` (the AEAD row says they are gone from the runtime); fixture names in the rows are history
and were not re-run here. The primitives `lib/native.zt` has and the table did not list are in §2.1. Since stage 4 of
memory-safety every row is also a row of the operand table `compiler/safe_builtins.zt`, which the checker reads: a
primitive with no row there is rejected by rule V1.13 of the checker, so a primitive added later cannot skip the
classification unseen.

"Checked" means the implementation itself keeps the access inside the object for every argument value.

Re-issued 2026-12-08 (memory-safety stage 3 part 3, step 7, [memory-safety](memory-safety.md) §5.1.3): `raw_byte_at`
is gone (std and the runtime read with `byte_at` or `b[i]`, the passes emit `checked_byte_at`); `poke`,
`str_from_bytes`, `put_le64`, `put_be64`, `put_le16` and `put_range` are checked. "Proven" below means the bounds
analysis showed the access inside the object at compile time, so no test is emitted for that site.

Re-issued 2026-12-12 (memory-safety stage 3 part 4, step 7 draft, [memory-safety](memory-safety.md) §5.1.4, branch
`memsafe-s3p4`, written against 3133c58b): the rows of groups A (path arguments), B (buffers the kernel reads), C
(records the kernel writes) and F (engine host, process, open and argument builders) are now "checked". Each names the
shared routine (compiler/rt.zt `path_pointer_a`, `path_pointer_b`, `span_pointer`, `record_room`; compiler/wasm_native.zt
`emit_span_test` and `emit_words_test`, label `wasm.text_span`) and the call-site helper (compiler/codegen.zt `path_argument`, `second_path_argument`,
`span_argument`, `sized_text_argument`, `record_argument`, `written_record_argument`, `poll_entries_argument`), and the
fixture or test module that fails on the base compiler. A refusal answers -EINVAL (-22) before the system call, as
`sys_pwrite` does; the routines test a text that is inline, too short or not writable, and the unsigned compares refuse
a negative `at` or `count` with no sign test. Mutation results are in §7. Groups D (the kernels, step 5) and E (`ascii_char`, step 6) are re-issued below from the same part 4 work.

| Primitive | Reads / writes | Precondition | arm64 + x86-64 | wasm |
|---|---|---|---|---|
| `str_word(s, at)` | reads 8 bytes from at | none | checked: at >= len (unsigned) gives the past-end value, short tails read the last 8 bytes of the object | checked |
| `raw_byte_slice(s, a, b)` | copies bytes a..b into a new Str | none (total since dee1ac2) | clamps a and b to [0, len], an empty range gives "" | same |
| `str_from_bytes(xs, a, b)` | copies items a..b of a List[Int] as bytes | none | checked: `str_from_words` refuses `b >u len(xs)` and `a >u b` (a negative a or b fails the same unsigned tests) and the call site aborts with "range outside the list" (step 5); the inline path does not mask an item to 0..255 (wrong text, no access outside the object) | checked (the same two tests in `wasm_rt.zt` `str_from_words`) |
| `str_with_room(n)`, `zeroed_str(n)` | allocate a heap text: length 0 and capacity >= n, or length n with every byte 0 | none | checked: n < 0 aborts as out of memory before n + 16 is computed, a size class >= CLASS_COUNT aborts (859fe1d); always heap, also for n <= 7 (memory-safety §5.1.2, step 0, 2026-12-06) | same |
| `new_list(n)` | allocates n zeroed items | none | checked: `words_to_bytes` (wasm `count_to_bytes`) tests the count itself, so every n < 0 aborts with "out of memory: allocation too large" (aba58564, before part 4; fixtures `new_list_negative`, `new_list_minus_two`, `range_map_span_wrap`); a count whose byte count is huge saturates and the class check aborts (859fe1d) | same |
| `reserved_texts(n)`, `unfilled_list(n)` | allocates room for n items: length 0 (`reserved_texts`) or n (`unfilled_list`), items not yet written | none | checked: the same `words_to_bytes` as `new_list` (codegen.zt `"reserved_texts" \|\| "unfilled_list"` branch), so n < 0 aborts since aba58564 and a huge count saturates into the class check (859fe1d) | same |
| `append_text(dst, text)` (Str and Bytes) | copies len(text) bytes at dst data + length, then stores the new length | none | checked: aborts at the call site unless dst is writable ("writable" = heap, not static, SHARED only when this task owns it) and length + len(text) <= capacity; clears the text-kind bits | checked (same test, `shared` + `capacity_bytes`) |
| `poke(xs, i, v)` | writes 8 bytes at item i | xs writable (heap, not shared) | checked: 0 <= i < len(xs), the test `xs[i]` makes, or proven (step 4); writability not tested | checked (`bounds` before the store); writability not tested |
| `put_le64` / `put_be64(b, at, v)` | writes 8 bytes at data + at | b writable (heap, not shared) | checked: aborts unless 0 <= at and at + 8 <= length(b) (an inline `Bytes` is refused), or proven, alone or as the later put of an ordered pair (step 6); writability not tested | n/a (`Bytes` is a wasm build error) |
| `put_le16(b, at, v)` | writes the low 2 bytes of v at data + at (std.compress `prev` only) | b writable (heap, not shared) | checked: aborts unless 0 <= at and at + 2 <= length(b); an inline `Bytes` is refused ("put cannot write into an inline Bytes") even where the span is proven (step 6); writability not tested | n/a (`Bytes` is a wasm build error) |
| `put_str_word(s, at, word)` | writes 8 bytes of word, little-endian, at data + at (std.calendar, the runtime's fixed records) | none | checked: aborts unless s is writable, 0 <= at and at + 8 <= length (group C, 2026-12-07) | checked |
| `put_range(dst, at, src, from, n)` | copies n bytes | dst writable (heap, not shared) | checked: the builder routine `emit_put_range` tests `n <=u length(dst)`, `at <=u length(dst) - n`, `n <=u length(src)`, `from <=u length(src) - n` (an inline dst has length 0, an inline src is boxed) and the call site aborts with "range outside the bytes" (step 5); writability not tested | n/a (`Bytes` is a wasm build error) |
| `room(s)`, `shorten(s, n)` (Str and Bytes) | room: none (capacity minus length, 0 when not writable); shorten writes the length word | none | checked: shorten aborts unless s is writable and 0 <= n <= length, so a length only falls and every byte below it was written | checked |
| `scan_byte(s, byte, a, b)` | reads a..b | none (clamped to [0, len] since dee1ac2) | clamped, b < a scans nothing | clamped |
| `ascii_range(s, a, b)` | reads a..b | none (clamped to [0, len] since dee1ac2) | clamped | clamped |
| `scan_escape(s, a, b)` | reads a..b | none (clamped to [0, len] since dee1ac2) | clamped before the first load | clamped |
| `ascii_case(s)` | reads all of s | none | checked (whole object) | checked |
| `find_byte` (compiler builtin) | reads from i to len | none | checked: stops at len (unsigned) | checked |
| `ascii_char(b)` | none (tags a register) | 0 <= b < 128 for a meaningful char | no memory | reads the static ASCII table at 24 * b: checked since step 6: `refuse_outside_ascii` (codegen.zt) tests `b <u 128` (`cmp_imm x9, 127`, `b.hi`) and refuses statically with "ascii_char outside 0..127" unless `index_checks_below` (bounds.zt) proves 0..127; wasm_codegen.zt tests `I64_GT_U` before the table read. Fixtures `ascii_char_128`, `_negative`, `_large`, `_byte_below_129`, `_below_128_negative`, `_list_*`; `char_views` `classify_ascii_bytes` rewrites `is_alpha`/`is_digit`/`is_space` to take the byte and drops an `ascii_char` left unused, so an out-of-range byte fed only to those classifiers returns false instead of aborting (no memory access) |
| `sys_read_more(fd, buf, n)`, `sys_read_more_bytes`, `sys_pread_more(fd, buf, n, offset)` | kernel writes at most min(n, room) bytes at data + length; a result > 0 is added to the length | none | checked: n < 0, an offset < 0 or a buffer that is not writable gives -EINVAL, no room gives -ENOBUFS, both before the system call (step 0 and group B, 2026-12-06) | checked (`env_read_fd` asks for room >= 1, group D) |
| `sys_write(fd, s, at, n)`, `sys_send(fd, s, at, n, flags)`, `sys_send_bytes(..)` | kernel reads n bytes at data + at | none | checked (group B, step 3): `span_argument` calls `span_pointer` (an inline text is boxed into slot a; `count <=u length`, then `at <=u length - count`, so a negative `at` or `n` is refused too), a refusal answers -22 before the system call and nothing is written | checked: the wasm form tests the same two compares and answers -22 without the host call (plan said trap) |
| `sys_sendto(fd, data, address)` | kernel reads byte_len(data) bytes at data + 16 and byte_len(address) bytes of `sockaddr` (none when `address` is empty: a null address, the connected peer) | none: both lengths come from the objects' own length words; an inline argument is boxed first. Call sites: `udp_send_result` (`""`) and `udp_send_to_result` (each `sockaddr` `socket_addresses` built); both refuse a datagram over 65,507 bytes before the call | total | n/a (std.net datagrams are a wasm build error) |
| `sys_recvfrom(fd, buffer, address)` | kernel writes at most capacity(buffer) bytes at buffer + 16 and at most byte_len(address) - 8 bytes of `sockaddr` at address + 24; the first 8 bytes of `address` hold the `socklen_t` the kernel updates | `address` on the heap and at least 8 bytes long, else -EINVAL (-22) before any system call; `buffer` length from its length word (an inline buffer is boxed into the scratch block, so the kernel writes only there). Call site: `receive_from_result`, a room buffer and `zeroed_str(SOCKADDR_SLOT + SOCKADDR_SPACE)`. Since group B (2026-12-06) the kernel writes the buffer from byte 0 up to its capacity (a buffer that is not writable gives -EINVAL) and the length becomes the result | checked (address), checked (buffer) | n/a |
| `sys_terminal(fd, request, buffer)` | kernel reads (set) or writes (get) 80 bytes of `termios` at buffer + 16, or writes 8 bytes of `winsize` (window) | request 0 (get), 1 (set) or 2 (window), compared unsigned so a negative request is refused too; `buffer` on the heap and at least 80 bytes long (get, set) or 8 (window); else -EINVAL (-22) before the `ioctl`. Call sites: `raw_mode_result` (`zeroed_str(TERMINAL_SETTINGS_BYTES)`, 80) and `terminal_size_value` (`zeroed_str(WINDOW_SIZE_BYTES)`, 8) | checked | n/a (raw terminal is a wasm and web build error) |
| `terminal_keep(settings)` | copies 80 bytes from settings + 16 into the runtime's `.bss` copy that every restore path writes back | `settings` on the heap and at least 80 bytes long, else -EINVAL (-22); keeps only the first call (an armed word), later calls return 0. Without a terminal function in the program the `.bss` copy does not exist and the call returns -ENOSYS (-38). Call site: `raw_mode_result`, the buffer `sys_terminal` just filled | checked | n/a |
| `terminal_restore()`, `terminal_hold(signo, hold)`, `key_wait(millis)` | `ioctl` set from the `.bss` copy when armed; `sigaction` for one signal; a `ppoll` / `kevent` wait on stdin and SIGWINCH | no address argument. Call sites pass only `held_signals()` (Interrupt, Terminate, Hangup) and `millis_left` / `SEQUENCE_WAIT_MILLIS`; a direct `std.native` call with another `signo` is NOT audited | total: nothing is read or written through an address the program supplied | n/a |
| `sys_pwrite(fd, data, at, count, offset)` | kernel reads count bytes at data + 16 + at (an inline `data` is boxed first) | 0 <= at, 0 <= count, 0 <= offset, count <= byte_len(data), at <= byte_len(data) - count; else -EINVAL. Call site: `file_write_at_result` | checked | n/a |
| `sys_ftruncate(fd, size)`, `sys_fsync(fd)` | none (no buffer) | size >= 0, else -EINVAL. Call sites: `file_truncate_result`, `file_sync_result`, `checked_sync_dir` | checked | n/a |
| `sys_file_lock(fd, kind, offset, length)` | builds `struct flock` in its own 32-byte frame; kernel reads it | kind 0, 1 or 2 compared unsigned (a negative kind is refused too), offset >= 0, length >= 0; else -EINVAL. Call sites: `file_lock_result`, `file_unlock_result` (kind from an immediate) | checked | n/a |
| `sys_fstat(fd, buffer)` | kernel writes `statx` (Linux) or `stat` (macOS) at buffer + 16 | `buffer` on the heap and at least 256 bytes long (what `info_of` reads), else -EINVAL. Call sites: `descriptor_size`, `checked_sync_dir` (`zeroed_str(STAT_BUFFER_BYTES)`) | checked | n/a |
| `sys_getdents`, `sys_readlinkat` | kernel writes from byte 0 of the buffer; the length becomes the result | none | checked: bound is the capacity of a writable buffer (else -EINVAL), length stored after the kernel returns (group B, 2026-12-06) | `getdents` through `room_at_most` in wasm_host |
| `sys_accept`, `sys_getsockname` | kernel writes a `sockaddr` into the buffer and the `socklen_t` word in its first 8 bytes | none | checked (group C, step 4): `address_slot` takes the record through `record_room` (heap, writable, length >= 8; text-kind bits cleared), then the length word is length - 8 as before; a refusal answers -22 before the system call | n/a |
| `sys_pipe`, `sys_wait4`, `sys_stat_at`, `sys_fcntl_path`, `sys_sandbox_init`'s error slot, `sys_poll(fds, n, ..)` | kernel writes a fixed-size record (poll: n records) | buffer at least that size | checked (group C, step 4): `written_record_argument` calls `record_room` with the size: pipe 8, wait4 4, `stat_at` 256 (as `sys_fstat`), `fcntl_path` 1,024, the `sandbox_init` slot 8; poll tests `count >>u 60 == 0` then `length >=u 8 * count`, and count 0 passes a null address with no room test (the entries are read by `idle_poll` too, so the test runs before it); a refusal answers -22 before `fd_enter`, so no descriptor slot is taken | n/a |
| `sys_signal_claim(signo)`, `signal_take(mask)`, `signal_sleep(seen, millis)` | one runtime word (pending bits) and `sigaction` / futex or ulock wait on that word; no heap object, no caller buffer | no address argument. Call sites (`signal_before`) pass only the five numbers of the `Signal` enum and `millis` clamped by `millis_left`; the result of a direct `std.native` call with another `signo` or `mask` is NOT audited | total: nothing is read or written through an address the program supplied | n/a (signals are not on wasm) |
| `sys_exit_descriptor(pid)` | Linux `pidfd_open`; macOS shim `_kqueue_for_child_exit`: one 32-byte `kevent` record in its own stack frame | none (pid only). Call sites: `reaped_before` (`run` with a deadline) and `started_child`; a result < 0 falls back to `run`'s `wait4(WNOHANG)` backoff | total: no address argument; the record has a fixed size the shim allocates | n/a (std.process is a wasm build error) |
| `child_enter(pid)`, `child_leave(slot)` | one word of the program's child table (`.bss`, `CHILD_LIMIT` words): claim by compare-and-swap of an empty word, clear by a release store | none. Call sites: `started_child` (a result < 0 kills and reaps the child and returns `Err`) and `child_left` (passes the slot `child_enter` gave, then sets it to -1) | checked: `child_enter` scans only indexes below `CHILD_LIMIT` and returns -1 when full; `child_leave` ignores a slot outside [0, `CHILD_LIMIT`) (unsigned compare) | n/a |
| path arguments (`sys_openat`, `sys_openat2`, `sys_stat_at`, `sys_mkdir*`, `sys_unlink*`, `sys_access`, `sys_renameat`, `sys_symlinkat`, `sys_readlinkat`, `sys_sandbox_init` profile, .. 14 primitives) | kernel reads a NUL-terminated name | text ends in a NUL | checked (group A, step 2): `path_argument` / `second_path_argument` call `path_pointer_a` / `path_pointer_b` (box into slot a or b, length >= 1 and the last byte is 0, else -22 before `fd_enter`; slot b where slot a already holds another argument, and for the second path of `renameat` and `symlinkat`). An interior NUL stays the runtime's `has_nul` rule: it only shortens the name the kernel sees. Fixtures: `builders_arguments` (13 tests at step 2) | wasm guest path: the engine passes the whole text with its NUL (`text_span`); a hand-written guest without a NUL gets -22 |
| `sys_open(path, flags)` (`rt.open_path`) | copies the path into the context's `path_buf` (4,096 bytes) and writes a NUL after it | none | checked (group F, step 1): an inline path is boxed, a length of `PATH_BUFFER` or more answers -EINVAL before the copy; `sys_open` stays out of `path_pointer` because its callers (`open_path` in runtime.zt after its own `has_nul` and length tests, `env_open` and `write_file_fully` in wasm_host.zt) pass no NUL | n/a |
| `sys_connect(fd, address)`, `sys_bind`, `sys_setsockopt(fd, level, name, value)`, `sys_landlock_create_ruleset`, `sys_seccomp_filter`, `sys_landlock_add_rule`, `sys_futimens`, `sys_utimensat`, `sys_openat2` how record | kernel reads a sized record | the stated length / record size | checked (group B, step 3): the `length`, `size` and `count` arguments are gone from the primitives (13 call sites in `lib/`); `sized_text_argument` passes `byte_len` of the text, and `seccomp_filter` passes `byte_len / 8`, refusing a length that is not a multiple of 8 or 65,536 entries or more (`sock_fprog.len` is 16 bits). Fixed records go through `record_argument`: length >=u 32 (futimens, utimensat), 24 (openat2), 12 or 16 (landlock_add_rule, path or port rule, any other kind refused); no writability test, the kernel only reads | n/a |
| `sys_fcntl(fd, command, value)`, `sys_prctl(option, ..)`, the (level, name) pair of `sys_setsockopt` | the kernel reads or writes memory for some commands (a `struct flock`, a pointer argument) | command / option / pair is one std passes | checked (group B, step 3): allow-lists inline at each call site, else -22 before the system call: `fcntl_command_test` accepts `F_SETFD` to `F_SETFL` (2 to 4) and dup-above (1030 Linux, 67 macOS); `sys_prctl` accepts option 38 (`PR_SET_NO_NEW_PRIVS`) only; `socket_option_test` accepts socket level (1 Linux, 65535 macOS) with names [20, 21, 2] / [4102, 4101, 4, 4130, 4097], else (6, 1). The value of `sys_fcntl` is a number for all four commands, so it is not tested. This corrects the old "no memory" entry for `sys_fcntl` | n/a |
| `arg_text(i)` | walks the process's `argv` pointer array, the NULL slot and `envp` up to its NULL, then the NUL-ended string | none | checked (group F, step 1): slot i + 1 is compared (unsigned) with argc; below it the entry is read, from argc on the walk stops at the NULL of `envp` and the answer is "" (so i < -1 and i past the environment give "", -1 is argv[0]); the string length stops at the NUL. `getenv` and `startup_environment` walk the same way, O(n^2) over the entries | n/a |
| wasm engine host functions (`wasm_text`, `wasm_put`, `wasm_put_byte`, `wasm_trace`, `wasm_call`, `env.*` imports) | read or write the guest's linear memory | the guest's pointer and count | checked (group F, step 1): `guest_span(at, count)` (`emit_span_test`, `emit_words_test` in wasm_native.zt): size = pages << 16 from the bss word `emit_grow` updates, `count <=u size` and `at <=u size - count`, else the engine traps (exit 134) with a message that names the host function; `wasm_put` also tests count <= the text's length; `wasm_trace` tests depth against (size - at) >> 3; `wasm_call` traps when the list has fewer than 7 items; the translator refuses an import whose type differs from its host function's (`checked_import_types`, zontan.zt, in `engine_image`). Cases: `tools/mutants/engine_cases.sh` (11 host cases, among them `host_trace_far`) | the engine itself |
| `sys_smc_call(record, reply)` (`smc_call` in std, macOS arm64 only; a constant -1 elsewhere) | IOKit reads the 80-byte record and writes the 80-byte reply (`IOConnectCallStructMethod`, selector 2, 80 bytes each way); the shim `darwin_smc_call` (compiler/rt.zt) holds the service and connection ports in its own frame | record and reply are 80 bytes, the reply writable | checked (smc-charge stage 1, 2026-12-18): `record_argument` and `written_record_argument` (group C) test both lengths and the reply's writability, a refusal answers -22 before the shim; the shim runs as a task critical section (a `stop` cannot leave a connection open), tested by `tests/smc_real` (350 stops, Mach port count flat) | n/a |
| `sys_getrandom(b, at, n)` | kernel writes n bytes at data + at | 0 <= at, n <= length(b) - at | checked (step 5): count <= 256, then `span_room` (writable, 0 <= at, count <= length, at <= length - count, text kind cleared); a refusal answers -22 | n/a |
| `hex_encode`, `hex_decode`, `base64_encode`, `base64_decode` | write the output buffer | output capacity fits the encoded / decoded size | checked (step 5): `hex_encode_entry`, `hex_decode_entry`, `base64_encode_entry`, `base64_decode_entry` in rt.zt, called by `kernel_entry_check` (codegen.zt) before the kernel; refusal "<kernel>: arguments outside their buffers". Encode is an appending form: `appended_room` tests writable and size <= capacity - length (unsigned), loads the old length, raises the length by size (base64 padded (n + 2) / 3 * 4, url (4n + 2) / 3) and clears the text kind. Tests `builders_kernels`, `kernel_*` abort fixtures | not applicable (kernels are native only) |
| hash kernels (`*_blocks`, `*_final`) and AEAD kernels (`gcm_kernel_seal`, `gcm_kernel_open`, `gcm_kernel_check`, `gcm_kernel_seal_append`, `gcm_kernel_open_append`, `equal_constant_time`) | read `data` from at, write `out` / `state` / `dst` | at, count inside `data`; fixed sizes for state, key, tag | checked (step 5): one entry per shape (`hash_blocks_entry`, `hash_final_entry`, `gcm_seal_entry`, `gcm_open_entry`, `gcm_seal_append_entry`, `gcm_open_append_entry`, `gcm_check_entry`) with `writable_holding`, `heap_holding`, `span_with_tag` (0 <= at <= length, tag room, len <= rest, unsigned) and `gcm_key_size` (16 or 32); hash `_blocks` adds count >= 1 and count <= (length - at) >> shift; GCM nonce length >= 12 (`aes_gcm_open_framed` passes the sealed buffer); `equal_constant_time` answers false on unequal lengths without reading. `gcm_aes_*`, `expand_key_asm`, `encrypt_block_asm` are gone (compiler/gcm_kernels.zt); verdicts in native-audit/std-tls-crypto.md. On Linux x86-64 the hash and GCM kernels abort as before | n/a |
| `mul_high`, `float_from_bits`, `set_dit`, `clear_dit`, integer-only syscalls (`sys_close`, `sys_kill`, `sys_lseek`, `sys_listen`, ..), `arg_count`, `next_random`, `task_identity`, `running_task` | no memory | none | n/a | n/a |

### 2.1 Primitives the table did not list (re-issued 2026-12-19)

`lib/native.zt` declares 205 primitives. These were not rows above, each read against its `codegen.zt` and, where it
has one, `wasm_codegen.zt` branch.

| Primitive | Reads / writes | Verdict |
|---|---|---|
| `sys_spawn(blob, argc, envc, ..)`, `sys_exec(image, blob, count)` | the kernel reads the NUL-separated argument blob as argv and envp arrays built on the stack or in a heap block | checked (stage 3 part 4, group F; F4 of §6 was the first form): `spawn_blob_test` (codegen.zt) and `rt_emit_exec` (rt.zt) call `count_blob_nuls`, which refuses a blob whose last byte is not NUL, then compare the NUL count with `argc` plus `envc` (`count` for exec); a refusal answers -EINVAL. Fixture module `tests/builders/std/builders_arguments.zt` |
| `swap_item(xs, at, value)` | reads and writes item `at` of a list of one-word items | checked: `swap_item_code` calls `bounds_check` on `at` first (a proven index skips it); refuses lists of multi-word items and `Float` at build time |
| `text_is_ascii(s)` | reads all of `s` | total: `text_is_ascii_code`, whole object, an inline text is a register test |
| `text_address(text)` | none: the address as an `Int` | no memory access; the `Int` cannot be turned back into a reference |
| `slot_full`, `slot_get`, `slot_take`, `slot_put`, `task_slots`, `share_object`, `keep_boxed`, `box_holds`, `unboxed`, `closure_code`, `same_object`, `owned_here` | task slots, shared objects and boxed closures | no caller-supplied address or length: the slot is a text constant (`slot_named` refuses anything else) and its type is fixed at the first use (`slot_problem`); the walks behind `share_object` refuse an unwalkable type at build time (`share_object of an unwalkable type`); the type identity of stage 3 part 1 covers the rest. wasm: the same names in `wasm_codegen.zt` |
| `crc32_word`, `crc32_byte` | none (register arithmetic, the CRC instruction) | total |
| `md5_blocks`, `sha1_blocks`, `sha256_blocks`, `sha512_blocks` and the `_final` forms | as the hash kernel row of §2 | covered by that row (`hash_blocks_entry`, `hash_final_entry`) |
| `crypto_kernels()` | none | a constant: 0 on Linux x86-64 (std then takes its source path and never calls a kernel), the hardware capability bits on arm64 |
| `archive_open`, `archive_read`, `archive_write`, `archive_root`, `archive_dir`, `archive_link`, `archive_file`, `archive_file_done`, `archive_same_file` | files under the archive root | Zontan code in `lib/runtime.zt` (`archive_read_result` and its neighbours) over the checked `sys_*` primitives above: no memory primitive of their own |
| `sys_close_range`, `sys_fchmod`, `sys_fchmodat`, `sys_mkdirat`, `sys_unlinkat`, `sys_rmdir`, `sys_socket`, `sys_sigpipe`, `sys_landlock_abi`, `sys_landlock_restrict_self` | integers, or a path text | integers: no memory. Path arguments go through the path rows of §2 |
| `disown_fd`, `own_fd`, `fail`, `session_exit`, `serve_reap`, `connection_task`, `policy_text`, `smc_reached`, `test_manifest`, `spawn_test`, `wait_test`, `stdin_chunks`, `stdin_lines` | runtime state words, constants, or an abort | no address or length from the caller; `fail` and `session_exit` stop the program |
| `tls_*_hook` (read, write, close, handshake, failure, parse_roots, embedded_roots) | a function value kept in a runtime word | `std.tls` installs closures; the hook is called through the closure rules of memory-safety §5.1 (typed slot), no raw address |
| `wasm_instantiate`, `wasm_invoke`, `wasm_entropy`, `web_*` (apply, fetch, focus, go, hosted, item_get, item_remove, item_set, listen, park, path, print, read, send, timer, title) | the wasm engine and the web page host | the host reads the guest's linear memory through `guest_span` (row of §2: `count <=u size`, `at <=u size - count`); a browser host reads the same spans through its imports; `--target web` is not part of the native claim |
| `desktop_*` (open, watch, next, replace, press, who, status, front, text, page, window, close) | the `std.desktop` shims of `compiler/desktop.zt`, macOS arm64 only, native code emitted only into a program that imports it | NOT re-audited here. The shims are in the trusted list of memory-safety §8 (feature shims, 2,725 lines in `desktop.zt`); [desktop-shell](desktop-shell.md) §7 and §9 name a native-audit re-run at its stage 5, and that stage was not started (the user stopped the shell at stage 4). Open until a concrete program needs a new stage |

`scan_byte` is also declared on `Bytes` (lib/native.zt, for std.text's `Bytes` forms of `byte_index_of`). `erase_bytes` (pass 3) turns a `Bytes` into the same object as a `Str` before any backend sees it,
so its row holds unchanged for a `Bytes` argument, with `b.len()` for `byte_len(s)`.

## 3. Compiler passes that emit unchecked primitives

| Pass | Emits | Verdict |
|---|---|---|
| lower.zt `for b in bytes` (listed_items) | `checked_byte_at(items, at)` (re-issued 2026-12-08: was `raw_byte_at`) | checked: the read tests `at` against the length unless proven; it is proven by the loop header (`length = byte_len(items)` of the same SSA value, the hidden counter starts at 0, steps by 1, the body runs only under `at < length`, user code cannot assign the counter), so the binaries keep no test there |
| char_views.zt `rewrite_for_ascii` | `raw_byte_slice(text, a, b)` from `char_run`; `checked_byte_at(text, i)` for a `char_at` on an ASCII text (re-issued 2026-12-08) | the read: checked, as `byte_at`. The slice: safe: `char_run` is fused only from `run = run + char_at(text, view, i); i += 1` loops (`run_at`: initial "" , counter stepped by exactly 1); the per-iteration `char_at` stays (only a dominated identical `char_at` is removed, `next_shadowed_char_at`), so every index in [start, counter) was bounds-checked before the run is cut; `char_run` returns "" for end <= start |
| joined.zt `without_trailing_sep` | `raw_byte_slice(text, 0, max(byte_len(text) - k, 0))` | safe: k = byte_len(sep) > 0 (the empty separator takes the other branch), so 0 <= end <= byte_len(text) |
| split_loops.zt `fuse` | `find_byte(text, b, at)` then `raw_byte_slice(text, at, end)` | safe: `find_byte` returns a value in [at, len] when at <= len and returns at itself otherwise (unsigned compare), so the slice length end - at is never negative and a slice at at > len has length 0 and reads nothing; `at` only ever takes 0 or end + 1 (`plan` rejects any other header argument) |
| pipelines.zt `lone_stage_func` | `unfilled_list(count)`, `reserved_texts(count)` | **finding F1** (§6), fixed (859fe1d): a negative or huge `count` (`range_count` is `wrapping_sub(high, low)`) saturates the byte count and the allocator's class check aborts |
| maps.zt, bounds.zt | `new_list(capacity)` | maps: capacity is a power of two from the table growth rule; bounds: reads facts only |
| closures.zt text slice `slice(s, a, b)` (added 2026-12-08) | `raw_byte_slice(whole, ..)` on three of its four paths, `checked_byte_at(whole, first)` for the width of a one-character slice | safe: `raw_byte_slice` is total (clamped to [0, len], dee1ac2); each path tests `0 <= start <= end` and then `end <= byte_len` (ASCII), `-1 < first < byte_len` (one character) or `last >= 0` from `seek_char_from` (two or more characters) before it slices; the fourth path (`seek_char` gives -1) tests `end <= len` and calls `slice_chars`, which walks the text; and a failed test aborts with the slice's out-of-bounds message; the lead-byte read is checked, and proven by `first < byte_len` |
| hoist.zt (loop hoist of `byte_len` and `byte_data`) | `bytes_at(bytes, index, length, data)` with the hoisted length and data | checked by the checker, not by this note: rule V3.H of `safe_ir.zt` rejects a `bytes_at` whose data operand is not `byte_data` of the same bytes; the code generator tests `index` against the hoisted length unless the witness proves it |
| elements.zt (a list filled by stores) | `unfilled_list(count)` | the same primitive as the pipelines row (F1 fix: the count saturates, the class check aborts) |
| bytes.zt (`Bytes` word writes), char_views.zt (`poke`, `put_str_word`, `shorten`, `zeroed_str`, `str_with_room`, `append_text`), fast_paths.zt and unroll.zt (`checked_byte_at` reads) | the primitives named | each is a checked row of §2 (`at + width <= length`, writable, or proven by the witness); nothing here relies on the pass |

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

Memory-safety stage 3 part 3 (2026-12-07 and 2026-12-08, branch `memsafe-s3p3`, Docker arm64 and macOS arm64): the
checks that replaced the unchecked rows of §2, each mutated alone with the `zt-mutants` harness (specs
`refusal_step0.py`, `memsafe_s3p3_step1.py` to `_step6.py` and `_newlist.py`, kept outside the repo), the unmutated copy clean every
time. Detail and the fixture names are in [memory-safety](memory-safety.md) §5.1.3, "As built" of each step.

| Step: check | Mutants | Survivors |
|---|---|---|
| 0: compact refusal pads and shared tails | 11 of 11 killed | none |
| 1: pass reads emit `checked_byte_at`, `zeroed_str` and literal lengths, fast-path callers | 14 of 16 killed | `slice_first_test_minus_two` equivalent (`seek_char` returns -1, taken to the walk path before the test, or -2, refused by `> -1` and by the mutated `> -2` alike); `transparent_callers_empty` unreachable (no transparent fast-path callee) |
| 2: `zeroed_str(constant)` length, `low_byte` | 3 of 4 killed by the suites, the fourth (`zeroed_any_size_constant`) by a bounds unit test added for it; 2 hand mutants of `first_invalid_utf8` killed; 3 hand mutants of the TLS write-timeout fix, 2 killed | dropping only the empty-code guard in `tls_failure`: no path reaches it with "" once `write_data` keeps the code |
| 3: `ubfx` inline length, x86-64 bit-field decode and translation, negative literals | 9 of 10 killed | `>= 0` to `> 0` in the negative-literal guard, equivalent (`-0` is 0) |
| 4: `poke` checked native and wasm, constant `new_list`/`unfilled_list` length | 5 of 5 killed | none |
| before 5: `new_list` refuses a negative count (native and wasm) | 5 of 5 killed (recorded in commit aba58564, not in the step 5 block) | none |
| 5: `str_from_bytes` and `put_range` routine tests | 19 of 19 killed | none |
| 6: `put_le64`, `put_be64`, `put_le16` checks, ordered spans | 14 of 15 killed | `joined_offset_plus_one` (an unsound proof), killed by the fixture added for it, `bytes_put_chain_third_past`, checked by hand, not by a re-run of the harness |
| 7: `raw_byte_at` deleted | none run: the step removes a primitive and adds no check; a source that still names it does not build | n/a |

Memory-safety stage 3 part 4 (2026-12-11, branch `memsafe-s3p4`; draft 2026-12-12, step 7): the checks that replaced
the unchecked rows of groups F, A, B and C, each mutated alone with the `zt-mutants` harness (specs
`tools/mutants/memsafe_step1.jsonl` to `memsafe_step4.jsonl`, in the repository), the unmutated copy clean every time.
Detail and the fixture names are in [memory-safety](memory-safety.md) §5.1.4, "As built" of each step. Counts are those
the As built sections record, not a re-run for this draft.

| Step: check | Mutants | Survivors |
|---|---|---|
| 0: routines `path_pointer_a`/`_b`, `span_pointer`, `record_room`, `emit_span_test`/`emit_words_test`, test module `builders_arguments` | none run: no call site yet; the step compares byte identity (1,484 of 1,509 builds identical to 93303367, the other 25 fail to build on both sides) | n/a |
| 1: group F, engine host span tests and import types, `open_path` length, `arg_text` bound, exec and spawn blob test | 20 of 23 killed (macOS and Docker) | `span_sum_form` (the sum cannot wrap: a typed guest passes zero-extended 32-bit values), `copy_in_length_dropped` (the count of `wasm_put` is the host's own), `put_byte_span_dropped` (guest-reachable only on macOS through `env_getdents`; one shared expected stderr cannot pin both systems); by reasoning also the `wasm_call` length test (`call_export` pads to 7), not in the spec |
| 2: group A, path arguments through `path_pointer` | 8 of 8 killed | none |
| 3: group B, spans, sized texts, fixed records, fcntl / prctl / setsockopt allow-lists | 43 mutants: macOS 29 killed, Linux x86-64 40, union 42 | `seccomp_bound_one_past`, equivalent (65,536 entries reach the kernel as a 16-bit length 0, which it refuses with the same -22 and reads nothing). Linux-only code (Landlock rules, seccomp, prctl, `span_count_signed`) dies only on Linux; `setsockopt_darwin_name_changed` and `compare_with_wide_constant_as_immediate` only on macOS |
| 4: group C, `record_room` at pipe, wait4, stat_at, seatbelt, accept, getsockname, poll | 19 mutants: macOS 19 killed, Linux x86-64 16, union 19 | none (`sandbox_slot_size_short`, `fcntl_path_size_short`, `seatbelt_untested` are macOS-only code); count 0 keeping the boxed address dropped as equivalent (nfds 0, the kernel reads nothing) |
| 5: group D, kernel entries, appending forms | first spec 40 mutants (before the appending forms): macOS 40 killed, Ubuntu x86-64 19 (the 21 survivors are hash and GCM kernels whose tests do not run there), union 40; final spec `memsafe_step5.jsonl` 50 mutants, macOS 50 killed | none; five dropped as unreachable or equivalent (base64 url flag bound, base64_decode end signed, hash count signed, `span_room` count signed, `appended_room` signed) |
| 6: group E, `ascii_char` | `memsafe_step6.jsonl`, 14 mutants (macOS): 12 killed first run; `below_low_dropped` and `below_fact_limit_loose` survived until the two `_list_` fixtures (byte from a list), which killed both when built by hand; the full spec was not re-run | none after the hand-built runs |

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

## Sources read and not opened

Read: this repository for the audit itself (lib/runtime.zt, lib/std/*.zt, lib/native.zt, the passes of §3, the
notes capabilities, memory-safety and d1-threads). Operating-system behaviour was probed as a black box with the
programs of §6 and §7 on macOS arm64 and Linux arm64 (Docker): the -EBADF and -EINVAL answers on fd 999 and the Darwin
kernel's refusal of a negative length or a count past INT_MAX. The system calls and records the audited code uses
(`statx`, `stat`, `termios`, `winsize`, `struct flock`, `sockaddr`, `kevent`, `pidfd_open`, `ARG_MAX`) are named with no
record of which manual or header was read. §7 says "`do_sys_ftruncate` refuses a negative length before it looks up the
descriptor" for Linux without saying whether a probe, a manual or the kernel source showed it. Commit 0e9ab099 records
the new x86-64 halfword encodings as "checked against clang". The directory `docs/notes/native-audit/` was not part of
this reading.
No record of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.
Decided by the user 2026-12-10 ([sources](../sources.md) §4.2): recorded; the name `do_sys_ftruncate` has no recorded
origin, and the refusal of a negative length is what the fd 999 probe of §7 sees (a refused call returns -EINVAL).

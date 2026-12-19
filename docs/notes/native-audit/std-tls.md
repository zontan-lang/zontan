# Verdicts: lib/std/tls.zt and lib/std/tls_ec.zt (branch native-audit, line numbers of 55b360c)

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

Re-issued 2026-12-12 (memory-safety stage 3 part 4, step 7 draft, against 3133c58b of `memsafe-s3p4`): rows that cite
`sys_write`, `sys_send`, `sys_send_bytes`, `sys_open`, a path-taking primitive (`sys_access`, `sys_stat_at`,
`sys_openat`, ..), `sys_pipe`, `sys_wait4`, `sys_poll`, `sys_accept`, `sys_getsockname`, `sys_connect`, `sys_bind`,
`sys_setsockopt`, `sys_fcntl`, `sys_prctl` or `arg_text` as "unchecked" or as safe by the caller's arguments now stand
for a checked primitive: the argument is tested by a shared routine before the system call and a refusal answers -22
(groups A, B, C and F of the contract table in [native-audit](../native-audit.md) §2). The `length`, `size` and `count`
arguments of connect, bind, setsockopt, `landlock_create_ruleset` and `seccomp_filter` no longer exist (the primitive
takes `byte_len` of the text), so a row that argued from them is moot. Rows that cite `hex_encode`, `hex_decode`,
`base64_encode`, `base64_decode`, `sys_getrandom`, a hash kernel or `equal_constant_time` keep their old verdict until
steps 5 and 6 are built (native-audit.md §2): a kernel row below now holds through its entry routine (`<kernel>: arguments outside their buffers`), an `ascii_char` row through `b <u 128` or a static refusal. Line numbers stay those of the commit
named in the title.

Line numbers are those of 55b360c (lib/std/tls*.zt and lib/native.zt are unchanged since 5fc5a45). Verdicts take the fixed primitives as given: `raw_byte_slice` is total and `scan_byte` / `ascii_range` clamp to [0, len] on every target, every Str is valid UTF-8 (the only Bytes-to-Str conversion in std.tls and std.tls_x509 is `to_text`, which validates; the one error text that quotes wire bytes, `quote_start` L1125, escapes everything outside printable ASCII), and allocation sizes no heap can hold abort.

Call sites (one row per occurrence, 42 rows): lib/std/tls.zt 37 rows: put_range 8, new_str 5, poke 4, take_object 3, put_le64 3, keep_object 3, sys_read 2, str_from_bytes 2, object_at 2, sys_send 1, sys_poll 1, sys_connect 1, set_byte_len 1, object_address 1; lib/std/tls_ec.zt 5 rows: put_le64 4, new_str 1.

Memory-free calls, no row: tls.zt fail 26, sys_close 2, sys_socket 1, task_identity 1; tls_ec.zt fail 9, crypto_kernels 1, set_dit 1, clear_dit 1.

Resolution: every name above comes from the `import std.native (..)` line (tls.zt L3, tls_ec.zt L8); neither file declares a function, const, `let`, `for` variable or parameter with one of these names, and no other import brings one in (grep of both files). The other two modules of the family: lib/std/tls_x509.zt imports only `fail` (7 calls); its `next_random` (L4957, called at L4963, 4964, 4969, 5010) is not the std.native intrinsic but a local function (`state * 48271 % 2147483647`, checked arithmetic) used by the test mutator `mutated`. lib/std/tls_ec_curves.zt imports only `mul_high` (764 calls, no memory). lib/std/tls_crypto.zt imports memory primitives and is another slice; what this slice hands it: every AEAD call gets a range inside the record, `at + len = 5 + n <= raw.len()` for `aes_gcm_open_range` (L284-291, from `decrypt` L1210 and `open_tls12` L1261 with n <= 18432 and `read_from_until` having filled 5 + n bytes), the sealing calls get a buffer of exactly `at + count + 16` bytes (L1285-1286, L1296-1305), and the kernels' own `len < 16` check (tls_crypto L142, L176) returns None for a short record.

Result: no hole. Every row is safe by a fixed size, a loop guard or a length computed in the same function, or by a caller fact named in the row.

Remote input. No wire length reaches a memory primitive in tls.zt. The record length n is read from the header (L1411) and rejected above MAX_CIPHERTEXT 18432 (16640 in TLS 1.3, L1422) before the body is requested (L1425); the only native on the receive path is `received`, whose size is `max(at_least, 32768)` with at_least <= 5 + 18432, so it is the constant 32768 for `new_str`, `sys_read` and `set_byte_len`. Handshake lengths (uint24, up to 16 MB) never reach a native: messages are accumulated from already-bounded records and checked against MAX_HANDSHAKE 65536 / 262144 for Certificate (L1616-1623) before they are parsed with the checked read_uint / slice operations. The sealing side (put_range, new_str) is sized by the caller's data in records of at most 16384 bytes. tls_ec.zt sizes are constants (the window table is 16 * 96 bytes); a peer point only changes field-element values.

Session table (the object_at family). `state` is a 3-word List[Int] made by runtime.zt `connect_tls_result` (L7805, `new_list(3)`), reachable by user code only as a hidden field: `conn.tls` is E0208 (`Conn` has no field `tls`), a `Conn` literal is E0247, assigning through a field is E0234, `import std.tls` is E0204, and a task result cannot hold a Conn (E0224, so a Conn made in task A never reaches a later task that could reuse A's stack mapping and its `task_identity`); probes stdtls_forge.zt, stdtls_forge_literal.zt, stdtls_forge_assign.zt, stdtls_reuse.zt. The hooks are called only from runtime.zt (L7807-7872). Slot 0 is only ever written with `keep_object` of a `Session` (hook_handshake L2799, re-keeps at L2844 and L2868 of the same object after `take_object`) or 0 (hook_close L2895); runtime.zt reads it only as `!= 0` (L7870). Every hook but hook_handshake starts with the owner check `state[2] == task_identity()` (slot 2 is the creating task's context base, written once at L7806) and the `!= 0` check, so a borrower task (a captured copy of the Conn) returns an empty result or an error code before it reaches take_object / object_at, and a closed session (slot cleared on the line after `take_object` in hook_close, before any call that can abort) is never seen again. Between `take_object` and `keep_object` in hook_read and hook_write nothing returns early: failures are Result values stored in `last_failure`; only an abort leaves the slot holding a moved-out object, and an abort ends the owner task (nobody else may use the slot) or the process. Slot type, owner and lifetime therefore hold at every read.

Probes (macOS arm64, 2026-11-25, 55b360c; every program ran optimized and with `--no-opt`: no crash, no hang, equal output except where the input is random: the bytes some error texts quote, and the per-class counts of the sweeps, which move by a few because ephemeral keys and signature lengths change the stream layout):

- stdtls_raw_server.py + stdtls_raw_client.zt: a raw TCP server answering the ClientHello with 20 scripted first flights (record lengths 65535 and 18433, a truncated 18432 record, handshake length 0xFFFFFF, empty handshake record, 100 KB of random bytes, alerts of length 1 and 2, SSLv2 hello, ServerHellos with a 255-byte session id, empty and wrong-sized key shares, valid-looking 1.3 ServerHellos followed by a CCS and AEAD garbage of length 0, 3, 16 and 300, a TLS 1.2 ServerHello with a bogus Certificate, 1000 warning alerts, a header written byte by byte): 40 connections, every one an `Err` with the expected text.
- stdtls_mutating_proxy.py + stdtls_sweep_client.zt: a proxy in front of the Go fixture of tests/tls that, per connection, passes, flips one bit, cuts, trickles in 1-5 byte writes, or trickles with a flip, at every offset 0..(connections / 5) of the server's stream (an offset past the end of the stream leaves the connection untouched); the client connects, writes a request and reads once. Optimized: 70,000 connections (TLS 1.3 echo 7,000, P-256-only 6,000, RSA 12,000; TLS 1.2 AES-128 10,000, AES-256 10,000, ChaCha20 10,000, RSA 12,000; TLS 1.1 3,000), `--no-opt`: 27,000 (echo, tls12, tls12-chacha). Outcomes are echoed replies or `Err` (record failed authentication, record over the limit, handshake message over the maximum, malformed message, unexpected_message, decode_error, closed inside a record, ...).
- stdtls_sweep_http.zt: the same proxy through `http_get("https://..")` (runtime conn_chunk / next_record / hooks): 8,000 connections (TLS 1.3 2,000, TLS 1.2 AES 3,000, TLS 1.2 ChaCha20 3,000 with `--no-opt`).
- stdtls_sizes_write.zt: `http_post` echo of bodies of 0, 1, 15, 16, 17, 100, 16383, 16384, 16385, 32767, 32768, 32769, 49152, 100000 and 1,000,000 bytes on six fixture sites (TLS 1.3 AES and P-256, TLS 1.2 AES-128, AES-256, ChaCha20 and RSA): all 90 bodies come back identical, in both modes.
- stdtls_tasks.zt: 20 rounds of one TLS connection used by main while 8 spawned tasks use the captured copy (each gets the "a TLS connection cannot be used from another task" error, on its write and on its write after its own `close`) and 8 other tasks open, echo and close their own connections: 160 borrowed uses and 160 own connections per mode, main's connection works before and after.
- tests/tls/connect.zt against the fixture: output equals tests/tls/expected/connect.stdout, optimized and `--no-opt`.

lib/std/tls.zt (37 rows)

| line | enclosing fn | primitive | verdict |
|---|---|---|---|
| 1276 | sealed_record_tls12 | new_str | safe: size = 5 + explicit + count + 16 with explicit in {0, 8} (explicit_nonce_len) and count = m <= 16384 (caller fact: write_record_locked (L1556) calls encrypt (L1566, the only non-test caller) with n from 0 and m = min(data.len() - n, 16384) >= 1, so 0 <= from and from + count <= data.len(); the test helpers pass (0, payload.len()) and (0, 1)), at most 16413 bytes, no wrap; every byte is written before the Bytes escapes: header (1277), nonce (1284), data (1285), tag (aes_gcm_seal_in_place writes it at body_at + count, tls_crypto L1544-1545; ChaCha: the sealed put_range at 1281) |
| 1277 | sealed_record_tls12 | put_range | safe: at 0, n 5 = RECORD_HEADER_LEN inside the 5 + explicit + count + 16 byte record; src is `b"".push(typ) + be16(vers) + be16(..)` = exactly 5 bytes, from 0 |
| 1281 | sealed_record_tls12 | put_range | safe: ChaCha branch (explicit == 0, exactly the ChaCha suites): sealed = ciphertext + tag of `count` bytes = count + 16 bytes (tls_crypto L987-996); at 5 + n (count + 16) = the record length 5 + count + 16; from 0, n = sealed.len() |
| 1284 | sealed_record_tls12 | put_range | safe: AES branch (explicit == 8): at 5, n 8; be64(seq) is 8 bytes, from 0; the record has at least 5 + 8 + 16 bytes |
| 1285 | sealed_record_tls12 | put_range | safe: at body_at = 13, n = count, 13 + count <= 13 + count + 16 (the record length); src: from + count <= data.len() (the caller fact of row 1276) |
| 1292 | sealed_record_tls13 | new_str | safe: size = 5 + (count + 1) + 16, count = m <= 16384 (the caller fact of row 1276), at most 16406 bytes; every byte is written: header (1293), data (1294), inner type (1295), tag (seal_record, 1296: aes_gcm_seal_in_place at 5 + count + 1, or the put_range at 1305 for ChaCha) |
| 1293 | sealed_record_tls13 | put_range | safe: at 0, n 5 inside the record of 5 + count + 1 + 16 bytes; src is exactly 5 bytes (type, be16, be16), from 0 |
| 1294 | sealed_record_tls13 | put_range | safe: at 5, n = count: 5 + count <= 5 + count + 1 + 16; src: from + count <= data.len() (the caller fact of row 1276) |
| 1295 | sealed_record_tls13 | put_range | safe: at 5 + count, n 1: 5 + count + 1 <= the record length; src b"".push(typ) is 1 byte, from 0 |
| 1305 | seal_record | put_range | safe: ChaCha branch, only caller sealed_record_tls13 (L1296) with len = count + 1: sealed = len + 16 bytes, at 5 + sealed.len() = 5 + count + 1 + 16 = the record length; from 0, n = sealed.len() |
| 2711 | bytes_view | object_address | safe: no memory access: takes the address word of the live Bytes parameter (an inline Bytes keeps its tag bits) |
| 2711 | bytes_view | object_at | safe: T = Str over a Bytes object, same layout (header, length, data); the address is that of `data`, a borrowed parameter alive for all of sent_all (the only caller, L2756); object_at takes its own reference and the Str is dropped at the end of sent_all, so the count is balanced; the Str is only passed to sys_send (data_pointer boxes an inline one), never decoded as text, so its non-UTF-8 content is never seen by a char routine |
| 2719 | poll_entry | str_from_bytes | safe: (0, 8) on a literal 8-item list; items are band(.., 255) or constants below 256; 8 bytes is one pollfd (int fd, short events, short revents) |
| 2726 | wait_readable | sys_poll | safe: n = 1 record and `entry` has 8 bytes (a heap Str, inline strings hold at most 7), the size of one pollfd; the kernel writes revents into this private, unshared Str; the timeout is ceil(left / 1e6) under the loop guard left > 0 |
| 2743 | received | new_str | safe: size = max(at_least, 32768); at_least = n - raw_input.len() with n = 5 or 5 + record length, and read_record_or_ccs (L1422) rejects a record length over MAX_CIPHERTEXT (18432) before it asks for 5 + n, so at_least <= 18437 and size is always 32768; no byte is visible unwritten (2744, 2751) |
| 2744 | received | sys_read | safe: at 0, n = size, the length new_str gave `buffer` at 2743 (capacity >= size); buffer is fresh and unshared |
| 2751 | received | set_byte_len | safe: n is sys_read's result with n < 0 returned above, so 0 <= n <= size <= capacity (n == 0 gives an empty Bytes); bytes 0..n were just written by the kernel |
| 2759 | sent_all | sys_send | safe: loop guard at < data.len(); n = data.len() - at, so at + n = data.len() = byte_len(text) (text is a view of data, 2711); the kernel returns at most the requested count, so at never passes data.len() |
| 2799 | hook_handshake | keep_object | safe: stores the Session struct literal, the only type slot 0 holds (slot 0 is only ever written with keep_object of a Session (2799, 2844, 2868) or 0 (2895; runtime L7705 NOTHING_KEPT), and runtime.zt reads it only as `!= 0`, never as an object); written once, on a state the runtime just made with new_list(3) (runtime L7805) whose slot 0 is 0 |
| 2799 | hook_handshake | poke | safe: SESSION_SLOT = 0 < 3 words (TLS_STATE_WORDS); every state comes from runtime L7805 new_list(3), and the hooks are called only from runtime.zt (L7807-7872), never from user code (std.tls is E0204, Conn has no `tls` field for user code: E0208, no literal: E0247, probes stdtls_forge*.zt) |
| 2842 | hook_read | take_object | safe: T = Session (slot type as at 2799); reached only when !from_other_task(state) and state[0] != 0 (L2839-2841); the slot owns one reference since the keep_object of the last hook or the handshake, so the object is alive; the reference moves to the local `session` |
| 2844 | hook_read | keep_object | safe: re-keeps the Session taken at 2842 (same type, same object); session_read has no early exit between take and keep (failures are Result values stored in last_failure), so the slot is left holding a moved-out object only by an abort, which ends the owner task or the process, and no other task may touch the slot (owner check) |
| 2844 | hook_read | poke | safe: SESSION_SLOT 0 < 3 words |
| 2855 | hook_failure | object_at | safe: T = Session; owner check (L2849-2851) and `!= NO_SESSION` (L2852-2854) come first; the slot is cleared only by hook_close, which runs in the owner task, and hooks of one task run one at a time; object_at takes its own reference for the read of last_failure and drops it at return; a non-owner task returns the "cannot be used from another task" code before this line (probe stdtls_tasks.zt: 160 borrowed uses per mode, error text only) |
| 2866 | hook_write | take_object | safe: T = Session; reached only when !from_other_task(state) and state[0] != 0 (L2860-2865); the slot owns one reference since the keep_object of the last hook or the handshake, so the object is alive; the reference moves to the local `session` |
| 2868 | hook_write | keep_object | safe: re-keeps the Session taken at 2866; session_write returns normally on every path (the failure is stored in last_failure), same argument as 2844 |
| 2868 | hook_write | poke | safe: SESSION_SLOT 0 < 3 words |
| 2878 | zero_in_place | put_le64 | safe: returns early when secret.len() < 8 (inline Bytes, <= 7 bytes, never get here); loop guard at < len - 8, so at + 8 < len <= capacity; callers zero_half pass key, iv, traffic_secret, fresh heap Bytes from hmac / PRF slices (slice copies; empty b"" is below 8) |
| 2881 | zero_in_place | put_le64 | safe: len >= 8 here (early return above), at = len - 8 >= 0 and at + 8 = len <= capacity |
| 2894 | hook_close | take_object | safe: T = Session; guarded by `from_other_task || == NO_SESSION` (L2891-2893); the slot is cleared on the next line (2895), before any call that can abort, so a second close, or any hook after close, sees 0 and a copy of the Conn finds NO_SESSION (EBADF code) |
| 2895 | hook_close | poke | safe: SESSION_SLOT 0 < 3 words; stores 0 = NO_SESSION |
| 4437 | bogo_dial | str_from_bytes | safe: (0, address.len()); reachable only from the std.tls test `BoGo shim` (bogo_shim L4513 is private and called from a test block gated on ZONTAN_BOGO_FLAGS, not from user programs) |
| 4437 | bogo_dial | sys_connect | safe: the address Str is the 16 or 28 byte sockaddr of bogo_address (asserted by the test at L4589-4590) and its own length is passed; test-only as above |
| 4441 | bogo_dial | new_str | safe: constant 8, all 8 bytes written by put_le64 at 4442; test-only |
| 4442 | bogo_dial | put_le64 | safe: at 0 + 8 <= 8 = byte length of `id` (capacity >= length); test-only |
| 4484 | bogo_drain | new_str | safe: constant MAX_PLAINTEXT = 16384; written only by sys_read (4489) before any use; test-only |
| 4489 | bogo_drain | sys_read | safe: at 0, n = 16384 = the length of `buffer` (4484); test-only |

lib/std/tls_ec.zt (5 rows)

| line | enclosing fn | primitive | verdict |
|---|---|---|---|
| 217 | store_fe | put_le64 | safe: only caller store_point (L229-231), whose only caller is window_table (L243, 244, 253): at = entry * 96 + {0, 32, 64} + 0 with entry in {0, 1, 2..15}, so the write ends at most at 15 * 96 + 64 + 8 = 1512 <= 1536 = the length of `table` (242); table is fresh and unshared |
| 218 | store_fe | put_le64 | safe: only caller store_point (L229-231), whose only caller is window_table (L243, 244, 253): at = entry * 96 + {0, 32, 64} + 8 with entry in {0, 1, 2..15}, so the write ends at most at 15 * 96 + 64 + 16 = 1520 <= 1536 = the length of `table` (242); table is fresh and unshared |
| 219 | store_fe | put_le64 | safe: only caller store_point (L229-231), whose only caller is window_table (L243, 244, 253): at = entry * 96 + {0, 32, 64} + 16 with entry in {0, 1, 2..15}, so the write ends at most at 15 * 96 + 64 + 24 = 1528 <= 1536 = the length of `table` (242); table is fresh and unshared |
| 220 | store_fe | put_le64 | safe: only caller store_point (L229-231), whose only caller is window_table (L243, 244, 253): at = entry * 96 + {0, 32, 64} + 24 with entry in {0, 1, 2..15}, so the write ends at most at 15 * 96 + 64 + 32 = 1536 <= 1536 = the length of `table` (242); table is fresh and unshared |
| 242 | window_table | new_str | safe: constant WINDOW_ENTRIES * POINT_BYTES = 1536, no peer input in the size; all 16 entries are written before the table is read or escapes (entries 0 and 1 at 243-244, then 2..15 in order at 253; the load at 248 reads entry i / 2 < i) |

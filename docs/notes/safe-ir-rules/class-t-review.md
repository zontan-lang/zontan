# Class T review of the builtin table (safe-ir-rules §16 item 7)

Status: done 2026-12-13 on main 923f14ac (branch memsafe-s5-prep), docs only. Of 500 rows read, 33 are not total as
built and one is class C; they are listed in §3. The table file `compiler/safe_builtins.zt` does not exist yet: this
review is the input stage 5 writes it from.

Stage 4 (merged later, cb9bbfdf) changes where the generators' checks come from, not what any template tests: its bar
was byte-identical binaries (5,262 of 5,332 identical, 70 refused by both, 0 different). The line numbers below are
those of 923f14ac.

## 1. Method

- Row list: `python3 rows.py <repo> > rows.tsv` (a private tooling script, kept outside the repo) (columns name, class, native,
  wasm, source, signatures, where). It takes every body-less declaration of `lib/prelude.zt`, `lib/native.zt` and
  `lib/std/{io,fs,env,time,rand,net,task,process}.zt`, plus every name either code generator dispatches on. 522
  names: T 459, C 7, U ruled 5, R1 10, R2 32, R3 7, R4 2. §10 said "about 370" T; the difference is pass-made and
  dispatch-only names (`word_*`, `region_*`, `shared_*`, `task_*`, `*_text`, float math, web imports) and the names
  part 4 added.
- Reviewed: the 459 T rows and the 41 R2/R3/R4 rows (500). The C, ruled U and R1 rows are fixed by §10 and were not
  read again.
- Split into 9 template families (§5): a prelude methods 69, b text and bytes 49, c arithmetic 53, d1 syscalls and
  kernels 56, d2 other std.native 28, e io/fs/env/time/rand 70, f1 net 56, f2 process and task 76, g wasm host, web
  and desktop 43.
- One read-only agent per family, model tier large, with one brief: the class T definition of §10, where the templates are
  in both generators, the record format below, and the clean-room line (no upstream compiler or runtime source, no
  copies on disk). Per row: native template and its tests, wasm template and its tests, the operand values that reach
  memory untested, the verdict with the deciding line.
- Verdicts: `T holds`; `not in final IR` (lowered or renamed before code generation, with the pass's line);
  `now T per part 4 step N` (R2/R3/R4 rows that part 4 made total); `should be C`; `should be U` or `still U`.
- Spot-checks by hand against the code: every row that is not `T holds` or `not in final IR` (§3), and an
  independent second read of a 1-in-10 sample of the other two verdicts (§4).

## 2. Counts

| Verdict | a | b | c | d1 | d2 | e | f1 | f2 | g | All |
|---|---|---|---|---|---|---|---|---|---|---|
| T holds | 36 | 43 | 42 | 34 | 24 | 62 | 47 | 46 | 26 | 360 |
| not in final IR | 32 | 3 | 9 | 0 | 0 | 8 | 0 | 9 | 6 | 67 |
| now T per part 4 | 0 | 0 | 0 | 18 | 3 | 0 | 8 | 4 | 6 | 39 |
| should be C | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| should be U / still U | 1 | 2 | 2 | 4 | 1 | 0 | 1 | 17 | 5 | 33 |
| Rows | 69 | 49 | 53 | 56 | 28 | 70 | 56 | 76 | 43 | 500 |

`set_timeout` and `close` count as `T holds`: see §3.3.

## 3. Rows that are not total

All checked by hand against the code (lines of 923f14ac).

### 3.1 Class U on both targets or on native

| Row | Operand value that is not tested | Lines |
|---|---|---|
| `seek_char_from` (a) | any start: native has no inline test and walks backward without a bound; only slice lowering emits it, after `seek_char` found a heap offset | rt.zt:2012, 2201-2209; closures.zt:686 |
| `put_range` (b) | a static or shared, not owned `dst`: the four range tests are there, no writability test before `copy_bytes` | rt.zt:5162-5204; not dispatched on wasm |
| `word_rotr`, `funnel_shr` (c, native) | a shift amount outside 1..31 / 1..63: it is ORed into the instruction word unmasked; 32..63 on `ror_w` is SIGILL, >= 64 spills into other fields (a branch, say). Only `words.zt` makes them, with 1..31 / 1..63 | codegen.zt:8821-8830; arm64.zt:1276-1290 |
| `hex_encode`, `base64_encode` (d1) | `out` and `data` the same object: `appended_room` raises out's length, then the kernel re-reads data's length and writes past capacity; `erase_bytes` makes the alias possible | rt.zt:5505-5535, 8200-8215, 8398; bytes.zt:104 |
| `sys_fstat`, `sys_terminal` (d1) | a static or shared buffer: `branch_unless_buffer_holds` tests inline and length only. Part 4 listed them total; native-audit.md:68, :74 say "on the heap" | codegen.zt:5843-5848 |
| `swap_item` (d2) | a static list (a literal, or `task_slots`'s list over the live task table, F5): bounds test only, on both targets | codegen.zt:8274-8290; wasm_codegen.zt:2106-2111 |
| `sys_recvfrom` (f1) | a static buffer: `recvfrom_address` tests inline and length >= 8, then writes the length word, and the kernel writes the address; memory-safety.md:1300 calls it total | codegen.zt:6667-6683; runtime.zt:4858 |
| `task_take`, `task_report` (f2) | the pid of a task that has not ended: no `TASK_STATE` test before `discard_record` frees its record and stacks under the running thread. `task_take` also moves `TASK_RESULT` as the result type after an abort, when it holds the report text | threads.zt:1173-1206; codegen.zt:7477-7499 |
| `task_slots` (f2) | no operand; its result is a static list whose items are the live task table, and the writers (`poke`, `swap_item`) test only the index. Listed U so its result cannot reach a writer unchecked (F5) | codegen.zt:7367-7373 |
| 14 `shared_*` protocol builtins (f2): `shared_deliver`, `shared_discard`, `shared_enter`, `shared_lock`, `shared_made_here`, `shared_pass`, `shared_root`, `shared_set_root`, `shared_sleep`, `shared_unlock`, `shared_wait_keep`, `shared_wait_reply`, `shared_wait_step`, `shared_wait_take` | an Int operand used as a record or waiter address: stack switch, indirect call. User source cannot forge them (E0247, E0224); `shared_copy`, `shared_make`, `shared_waiter` are T | threads.zt:1471, 1508, 1520-1543, 1654, 1831; codegen.zt:7196-7217 |
| `wasm_call`, `wasm_invoke`, `wasm_spawn_test` (g) | an item or argument >= 2^32: it goes raw into an i32 parameter register (x0-x6, d0-d6), and the translated guest builds addresses from i32 values with a 64-bit add. Only the caller masks (`low_32`) | wasm_native.zt:1960-1970, 1982-2000, 2046, 902; wasm_host.zt:431-436 |
| `web_apply` (g) | a text slot item of the op list: read as an address of guest memory. Reads stay in the guest's memory (JS typed arrays, span-tested host primitives) but outside the object given | web_host.js:200-215; wasm_host.zt:470-480 |
| `web_read` (g) | a static text: the length is tested against its capacity word, writability is not; the answer is written into it | web_host.js:353-357; wasm_host.zt:582-589 |

### 3.2 Wasm only, and class C

- `char_at` still U on wasm: with an empty chars list (the text is ASCII by invariant) the loaded text byte indexes
  the 128-entry ASCII table (`ascii + 24 * byte`) with no byte < 128 test; a byte 128..255 yields an address past the
  table as a Char. Native ORs the byte into a tag (no memory). wasm_codegen.zt:2239-2249.
- `ascii_char` should be C: part 4 step 6 put the test in both generators (`refuse_outside_ascii` codegen.zt:1034-1043,
  wasm_codegen.zt:1661-1669); `index_checks_below` (bounds.zt:1066) drops it when 0..127 is proven. Stage 4 step 5
  already wrote this row in §3.1, §8.4 and V1.14.
- `write_bytes` was U on wasm when reviewed (`byte_range_problem` for `List[Int]` read 8n bytes of an n-byte
  `Bytes`, wasm_codegen.zt:1839); fixed by fix-wasm-write-bytes e2441619 (merged into local main), now T.

### 3.3 Row signatures

- `set_timeout` and `close` are T for `Conn` only. Their `UdpSocket` forms are renamed `udp_set_timeout` and
  `udp_close` (lower.zt:1335) and `File`'s `close` is renamed `file_close` (lower.zt:1332) before code generation;
  rows.py lists all declarations under the bare name. The table must give the bare row the `Conn` signature only, or
  a `UdpSocket` would reach `set_timeout_result`, which reads `conn.peer` (runtime.zt:4713).

### 3.4 Wasm engine holes found beside the review

- N1: a module's initial page count was never capped (wasm_load.zt:401-405); above 131,072 pages the mprotect of
  instantiate ran into the host heap on Linux and a host primitive with a 64-bit length read it (probe:
  probes/n1_module.zt, read the host heap's first 4 MiB on arm64 and x86-64). Fixed by fix-wasm-initial-pages
  e2798d8a, merged into local main ea4e5339; the same branch makes `read_uleb` u32, which closed memarg offsets up to
  2^35.
- Hole A (engine bounds probe): `i32.wrap_i64` feeding a store's address was skipped by the wide-store fold while
  the scan passed `local.tee`, `i64.extend_i32_u` or a load, so a raw 64-bit value reached an i32 local and a later
  load added it in full. Fixed and merged into local main edc5cb05. The same probe found memory.copy/fill, host spans
  and call_indirect clean.
- N2, by reading only, not probed: `translate_module` checks `start`'s type but not the arity of `run_test` or of the
  web exports (wasm_native.zt:1625, 1636-1638, 1710-1716). An export declared with more parameters takes the rest
  from leftover registers or from the host's stack above the caller's frame (`param_offset` FP + 16 + 8i,
  wasm_native.zt:289-291), host words that are not zero-extended i32 values, so the 64-bit address add escapes as in
  `wasm_call`. A module given to `zontan build x.wasm` controls its export types. The fix is to check them against
  `web_export_params` and `(i32)` for `run_test`, as `start` is checked.

### 3.5 Notes the agents raised (not memory holes)

- `char_views.zt:517` makes an `(Int) -> Bool` form of `is_alpha`, `is_digit`, `is_space`: the row needs it.
- `slot_*` type tests compare bare type names (types.zt:546).
- Invariant-only T rows: the `next_line` / `next_chunk` state word (codegen.zt:8660), the `KeyRead` and
  `TerminalSizeRead` layouts, wasm `read_line` trusting the host's count (wasm_rt.zt:1565), `keep_boxed` with
  `Float2` (codegen.zt:2828), `sys_sigpipe` taking a Bool as handler.
- `desktop_replace` is T since part 4 step 1 (desktop.zt:2385-2392, no fixture); `desktop_next` since aad20407;
  `wasm_text`, `wasm_put`, `wasm_put_byte`, `wasm_trace` since step 1 (wasm_native.zt:2099, 2111-2114, 2120, 2201),
  two tests without a fixture.
- `str_with_room`, `zeroed_str`, `append_text`, `room`, `shorten`, `put_str_word` come from stage 3 part 2 (§5.1.2),
  not part 4 as the agent brief said.
- The gcm `_append` kernel forms and the `out` = `data` alias of `hex_encode`: closed by §7.

## 4. Spot-check sample

A second agent (large tier), given only the row names, the brief and no access to the first reviews, read 50 rows: every
10th `T holds` row and every 10th `not in final IR` row of each family (41 + 9; `abs` is T for `Float` and lowered
for `Int`, so it sits in both). Its verdicts agree with the first read on all 50: 42 `T holds`, 8 `not in final IR`,
no other class. Its table is §6. What it added:

- `terminal_hold` stays T with a wart: the routine shifts by `signal` mod 64, so a signal >= 64 sets the wrong bit of
  `signal_claimed` (terminal.zt:163), and when sigaction refuses it reads an unset word of its own frame
  (terminal.zt:153). Both stay inside its frame and its own bss words; only runtime.zt:10230 and 10247 call it.
- Runtime bodies that call a class U builtin directly: `accept_result` (`sys_accept`, runtime.zt:4612) and
  `exec_problem` (`sys_exec`, runtime.zt:3446).
- The `not in final IR` rows are lowered by passes 2 and 6 of the user program only; the runtime program skips
  those passes (zontan.zt:555-557) and calls none of these names except `abs` on `Float`, which has a template on
  both targets.
- `read_key` returns `KeyRead` against std.io's `Key`, `read_response_bytes` `HttpResponse` against
  `HttpResponseBytes`: different names, the same layout once `Bytes` is `Str`.

## 5. Family tables

The tables are the agents' output, edited only where §3 or §4 corrected a verdict. Rows not named in §3 or §4 were
not read by hand. Each family defines its own short names for files at its top.

### Class T review, slice a: prelude methods

Tree: main at 923f14ac. Read-only; nothing was built or run.

How the prelude names leave the IR (all line numbers are on this tree):

- Pass 2 (`zontan.zt:234-237`) runs `lower_bytes` and then `lower_closure_builtins`. Pass 6 (`zontan.zt:246`) runs
  `lower_closure_builtins` again on the helpers that passes 3-5 made. In `closures.zt:89-108`, `runtime_routine`
  (`ir.zt:255-272`) renames the Str and Float forms first (`*_text`, `*_float`, `parse_float`, `pow_float`,
  `index_of_text`). Then `wanted` (`closures.zt:100-103`) turns the list helpers, the variant helpers and
  `lowered_scalar` (`closures.zt:58-63`) into `OCall`s of made helpers (`closures.zt:162-214`).
- Pass 3 (`zontan.zt:238-242`) runs `expand_composites`, which lowers list `contains` (`legalize.zt:188-191`), and
  `erase_bytes`.
- Pass 5 (`zontan.zt:245`) runs `lower_maps`, which lowers every builtin whose first operand is a map
  (`maps.zt:312-358`) and also `empty_map` (`maps.zt:361-368`).
- Passes 2, 3, 5 and 6 are lowering passes and also run under `--no-opt` (`zontan.zt:323-325`). Pass 4
  (`take_map_values`) runs only when optimizing, and pass 5 always runs after it.
- The runtime program skips passes 2, 3 and 6 (`zontan.zt:579-587`, `runtime_optimizing_passes`
  `zontan.zt:555-557`). It only runs `lower_runtime_maps` (`zontan.zt:581`). Grepping `lib/runtime.zt` finds no call
  of a pre-rename prelude name of this slice. The only ones present are map methods (lowered),
  `List[Str].sort()` (`runtime.zt:3138`), `push`, `unwrap_or` and `is_none`.
- A name that is left over reaches the final `else` of each generator, which fails the build (`codegen.zt:8186-8190`,
  `wasm_codegen.zt:2117-2122`). That is a compile error, not code.
- The `*_text`, `*_float`, `parse_float`, `*_problem`, `slice_chars` and `*_slot_order` rows are in `runtime_routines()`
  (`ir.zt:198-202`). They are dispatched at `codegen.zt:7885-7890` (`call_runtime`, `codegen.zt:3239-3243`). Its
  arguments go in IR order: register i is x or d by type (`load_owned_args`, `codegen.zt:3245-3272`), and the callee
  takes its parameters the same way (`passing_register`, `codegen.zt:1967-1972`). On wasm they are dispatched at
  `wasm_codegen.zt:1939-1940`. No earlier branch of either if-chain matches these names; grep finds them only in
  that list. In each such row, "U in body" means class U builtins reached through the runtime body, found by a
  call-graph scan of `lib/runtime.zt` (C rows noted only when present).

| name | native template (file:line) + tests | wasm template (file:line) + tests | operand values reaching memory untested | verdict |
|---|---|---|---|---|
| all | none: lowered | none: lowered | n/a | not in final IR: `closures.zt:100` (`is_list_helper` `ir.zt:274-276`, first operand always a list) -> `any_all` `closures.zt:177`, `356-372` |
| and_then | none | none | n/a | not in final IR: `closures.zt:101` (`is_variant_helper` `ir.zt:278-280` and an ADT operand) -> `variant_builtin` `closures.zt:211`, `449-486` |
| any | none | none | n/a | not in final IR: `closures.zt:100`, `177` -> `any_all` `closures.zt:356-372` |
| atan2_float | made by `ir.zt:265-267`; `codegen.zt:7885-7890` -> runtime `atan2_float(y: Float, x: Float) -> Float` `runtime.zt:1294`; result `stf` | `wasm_codegen.zt:1939-1940` -> same runtime fn | none (Floats only); no U in body | T holds: call to runtime.atan2_float, body checked as IR (`codegen.zt:7885`) |
| contains | none | none | n/a | not in final IR. Str: `ir.zt:256` via `closures.zt:96-98` -> `contains_text`. Bytes: `bytes.zt:60` (pass 2) -> `contains_text`. List: `legalize.zt:188-191` -> `contains_func` `legalize.zt:473-500` (T is ComparableType, `types.zt:133`, `162`) |
| contains_text | `codegen.zt:7885` -> `contains_text(s: Str, part: Str) -> Bool` `runtime.zt:2150` (`find_text` `2121-2137`: `byte_at` (C), `scan_byte`) | `wasm_codegen.zt:1939` | none; no U in body | T holds: call to runtime.contains_text, body checked as IR |
| cos_float | made by `ir.zt:265`; `codegen.zt:7885` -> `runtime.zt:1168` `(Float) -> Float` | `wasm_codegen.zt:1939` | none; no U | T holds: call to runtime.cos_float |
| empty_map | none | none | n/a | not in final IR: `maps.zt:361-368` -> `OTuple` of three `OList([])` (user pass 5; runtime `zontan.zt:581`) |
| ends_with | none | none | n/a | not in final IR: Str `ir.zt:256`, Bytes `bytes.zt:60` -> `ends_with_text` |
| ends_with_text | `codegen.zt:7885` -> `runtime.zt:2144` `(s: Str, suffix: Str) -> Bool` (`m <= n && matches_at`, `byte_at` (C)) | `wasm_codegen.zt:1939` | none; no U | T holds: call to runtime.ends_with_text |
| entries | none | none | n/a | not in final IR: `maps.zt:296-299` (entries view) or `323-330` (`HelperEntries`); the made form from `lower.zt` is lowered the same way |
| enumerate | none | none | n/a | not in final IR: `closures.zt:100`, `185` -> `enumerate_helper` `closures.zt:317` |
| exp_float | made by `ir.zt:265`; `codegen.zt:7885` -> `runtime.zt:994` | `wasm_codegen.zt:1939` | none; no U | T holds: call to runtime.exp_float |
| fail | `codegen.zt:7605-7608`: message in x1, `abort_with_site` `3757-3764` -> `rt.abort` `rt.zt:9087`, which renders through runtime `render_abort(sites, site, message: Str, trace)` `runtime.zt:1793` (`rt.zt:9158-9162`, label `codegen.zt:712`) | `wasm_codegen.zt:2034-2042`: `RAbort(site, message, caller, depth)` + `UNREACHABLE` | none (any Str goes to the runtime renderer); returns never | T holds (`codegen.zt:7605`) |
| filter | none | none | n/a | not in final IR: `closures.zt:100`, `173` -> `filter_helper` `closures.zt:285`; chains fused earlier by `pipelines.zt:225` (pass 1) |
| find | none | none | n/a | not in final IR: `closures.zt:100`, `179` -> `find_helper` `closures.zt:374-387` |
| fold | none | none | n/a | not in final IR: `closures.zt:100`, `175` -> `fold_helper` `closures.zt:336-344`; `pipelines.zt:215` |
| get | none | none | n/a | not in final IR. List: `closures.zt:100`, `189` -> `get_helper` `closures.zt:488-507` (tests `0 <= i < len` before `OIndex`). Map: `maps.zt:336-339`. Bytes: `bytes.zt:54-55` -> `bytes_get` (another slice) |
| has_key | none | none | n/a | not in final IR: `maps.zt:352-355` (`find_slot >= 0`) |
| hash | made by `maps.zt:603-606` on Int or Str keys (keys restricted at `declare.zt:628-636`; Bytes erased in pass 3). `codegen.zt:8108-8118`. Str -> `rt.str_hash` `rt.zt:2487-2533`: inline handled `2492-2502`; heap loop bounded by `len/8` (`2512-2513`); the tail word is read inside the 8-byte-padded object (`arm64.zt:243-247` for static data). Int: mul/xor | `wasm_codegen.zt:2063-2069` -> `wasm_rt.zt:1722-1739` (same loop; data padded `wasm_rt.zt:336-343`) | none; the result is masked and then used through `OIndex` (`maps.zt:645`, `741-743`), not trusted | T holds (`codegen.zt:8108`) |
| index_of | none | none | n/a | not in final IR: `ir.zt:268-270` -> `index_of_text` |
| index_of_text | `codegen.zt:7885` -> `runtime.zt:1573` `(s, part) -> Option[Int]` (`find_text`, `chars_before` with `byte_at`) | `wasm_codegen.zt:1939` | none; no U | T holds: call to runtime.index_of_text |
| insert | none | none | n/a | not in final IR: `maps.zt:340-342` -> `find_slot` + `insert_entry` `maps.zt:409` |
| int_slot_order | made by `maps.zt:520-526`, `992-1005`; `codegen.zt:7885` -> `int_slot_order(keys: List[Int]) -> List[Int]` `runtime.zt:1852` (`new_list`, `sort_words`) | `wasm_codegen.zt:1939` | none; result only indexes through `OIndex` (`maps.zt:903-905`) | T holds: call to runtime.int_slot_order; no U |
| is_err | `codegen.zt:7674-7679`: loads the tag at offset 8 of the ADT object | `wasm_codegen.zt:1762-1764` (same) | none | T holds |
| is_none | `codegen.zt:7674-7679` | `wasm_codegen.zt:1762-1764` | none | T holds |
| is_ok | `codegen.zt:7674-7679` | `wasm_codegen.zt:1762-1764` | none | T holds |
| is_some | `codegen.zt:7674-7679` | `wasm_codegen.zt:1762-1764` | none | T holds |
| keys | none | none | n/a | not in final IR: `maps.zt:346-351`. The user program uses `HelperKeys` (slot orders on, `maps.zt:91-93`). The runtime program without slot orders gets a `sort` of the keys field (`maps.zt:349-351`), covered by the `sort` row |
| last | none | none | n/a | not in final IR: `closures.zt:100`, `191` -> `last_helper` `closures.zt:509-525` (tests `len == 0`) |
| log_float | made by `ir.zt:265`; `codegen.zt:7885` -> `runtime.zt:1045` | `wasm_codegen.zt:1939` | none; no U | T holds: call to runtime.log_float |
| lower | none | none | n/a | not in final IR: `ir.zt:256` -> `lower_text` |
| lower_text | `codegen.zt:7885` -> `runtime.zt:2164` -> `ascii_case(s, 65)` (T row) | `wasm_codegen.zt:1939` | none; no U | T holds: call to runtime.lower_text |
| map | Option/Result forms lowered (`closures.zt:101` -> `variant_builtin`); a List with inline items lowered (`closures.zt:102`, `117-119` -> `map_helper` `302`). Other lists: `codegen.zt:7978-7995` -> `rt.list_map` `rt.zt:6536-6584` (n read once, result of n allocated, loop `i < n` (`6553-6554`), reads `src[i]`, writes `dst[i]`, depth test `6565`) | `wasm_codegen.zt:1971-1982` -> `map_routine` `wasm_rt.zt:842-869` (same loop; `call_indirect` is typed) | none: static or empty source is only read | T holds (List form, `rt.zt:6553`); Option/Result forms not in final IR |
| map_err | none | none | n/a | not in final IR: `closures.zt:101` -> `variant_builtin` `closures.zt:449-486` |
| ok_or | `codegen.zt:7645-7664` -> `rt.ok_or` `rt.zt:7385-7403` (payload at 16 read only when tag == 0, `7396-7398`) | `wasm_codegen.zt:1757-1758`, `2222-2237` -> `wasm_rt.zt:1513-1522` | wasm reads offset 16 of the option even for None (a 16-byte object). See the note below | T holds (`rt.zt:7396`). The wasm extra read is noted below |
| pad_left | none | none | n/a | not in final IR: `closures.zt:61`, `208-209` -> `guarded_routine` `closures.zt:616-631` (`pad_problem(fill)` and then `pad_left_text`, or `TAbort`) |
| pad_left_text | made by `closures.zt:626` with `(s, width, fill)`; `codegen.zt:7885` -> `runtime.zt:1550` -> `padded` `1530-1548` (`str_with_room`, `append_text`; `append_text` refuses "no room in the text" `codegen.zt:1024`) | `wasm_codegen.zt:1939` | none, also without the guard (fill `""` gives room 0 and empty appends); no U | T holds: call to runtime.pad_left_text, body checked as IR |
| pad_problem | A builtin in final IR: made by `closures.zt:617` (`guarded_routine`), in `runtime_routines` (`ir.zt:201`). `codegen.zt:7885` -> runtime fn `pad_problem(fill: Str) -> Str` `runtime.zt:1523` (`char_count`, `show_str`, which uses `poke` (C)) | `wasm_codegen.zt:1939` | none; the result only feeds `byte_len` and the `TAbort` message (`closures.zt:618-630`) | T holds: an IR builtin whose template calls runtime.pad_problem |
| pad_right | none | none | n/a | not in final IR: `closures.zt:61`, `208-209` -> `guarded_routine` |
| pad_right_text | `codegen.zt:7885` -> `runtime.zt:1554` -> `padded` | `wasm_codegen.zt:1939` | none; no U | T holds: call to runtime.pad_right_text |
| parse_float | made by `ir.zt:259-261` (`to_float` on Str); `codegen.zt:7885` -> `parse_float(s: Str) -> Option[Float]` `runtime.zt:788` | `wasm_codegen.zt:1939` | none; body uses `poke` (C) in `big_*`, no U | T holds: call to runtime.parse_float |
| pow_float | made by `ir.zt:262-264`; `codegen.zt:7885` -> `runtime.zt:948` `(Float, Float) -> Float` | `wasm_codegen.zt:1939` | none; no U | T holds: call to runtime.pow_float |
| push | Bytes lowered (`bytes.zt:79-83` -> `byte_char` + `OConcat`). List, one word: `codegen.zt:8010-8011` -> `push_inline` `5640-5663` (in place only if the refcount field is 1 (`5646-5649`) and `(len+3)*8 <= class size` (`5650-5657`), else `rt.list_push` `rt.zt:6218-6256`, which copies when shared). Inline items: `codegen.zt:8006-8007` -> `push_items_code` `3121-3155` (same tests, slow path `list_reserve` `codegen.zt:3919-3926`, `rt.zt:6259`) | `wasm_codegen.zt:2016-2023`: `push_code` `2147-2161` (`room_to_push` `wasm_rt.zt:678-680`: not shared and room for len+1), else `RListPush`; `push_items` `666-683` (`room_for_item` `wasm_rt.zt:674-676`) | none: a static header (`STATIC_RC` `rt.zt:35` includes `SHARED_BIT`, `rt.zt:9721`) always takes the copy path | T holds (`codegen.zt:5646`) |
| remove | none | none | n/a | not in final IR: `maps.zt:319-320` (`HelperRemove`) |
| replace | none | none | n/a | not in final IR: `ir.zt:256` -> `replace_text` |
| replace_text | `codegen.zt:7885` -> `runtime.zt:2154` `(s, from, to) -> Str` | `wasm_codegen.zt:1939` | none; U in body: `ascii_char` (R4, wasm) through `chars_list` `runtime.zt:2041` | T holds: call to runtime.replace_text, body checked as IR |
| reverse | none | none | n/a | not in final IR: `closures.zt:100`, `193` -> `reverse_helper` `closures.zt:527-551` |
| seek_char | made by `closures.zt:670`; `codegen.zt:7932-7933` -> `rt.zt:1992-2000`, core `2053-2106`: inline returns -1 (`2063-2065`); ASCII returns target if `<= length` (unsigned), else -2 (`2101-2105`); text-table anchors are checked against length and a char boundary (`2155-2164`); `walk_to_char` forward is bounded by length (`2190-2191`) | `wasm_codegen.zt:1904-1905`: constant -1 | none | T holds (`rt.zt:2063`) |
| seek_char_from | made only by `closures.zt:686`; `codegen.zt:7934-7935` -> `rt.zt:2003-2018` | `wasm_codegen.zt:1904-1905`: constant -1 | native: an inline `s`; `from_char > target`; `from_byte > byte_len(s)` or negative | should be U (native, `rt.zt:2012`, `2201-2206`); wasm total |
| show_text | made by `legalize.zt:251-260` (`piece`); `codegen.zt:7680-7681` -> `show_str(s: Str) -> Str` `runtime.zt:1698` (`new_list(2n+2)`, `poke` (C), `str_from_bytes`) | `wasm_codegen.zt:1765-1766` | none; no U | T holds: call to runtime.show_str |
| sin_float | made by `ir.zt:265`; `codegen.zt:7885` -> `runtime.zt:1147` | `wasm_codegen.zt:1939` | none; no U | T holds: call to runtime.sin_float |
| slice_chars | made by `closures.zt:692` (char path of a Str slice); `codegen.zt:7885` -> `slice_chars(s, start, end) -> Str` `runtime.zt:2182` (`char_offset` steps by `width_at`, which uses `byte_at` (C) `1636-1639`; `raw_byte_slice` (T row)) | `wasm_codegen.zt:1939` | none; no U | T holds: call to runtime.slice_chars |
| sort | Float lists lowered to `sort_by` (`closures.zt:59`, `195-199`); Bytes erased to Str; ordered types `types.zt:156`. `codegen.zt:7996-8003` -> `list_sort_int`/`list_sort_str` (`rt.zt:1804-1814`) = `emit_merge_sort` `6944-7017`: always copies first (`copy_list_for_sort` `6604-6622`); merge bounded by `i < mid`, `j < hi` (`7111-7114`) | `wasm_codegen.zt:1983-1991` -> `sort_routine` `wasm_rt.zt:1058` / `keyed_sort_routine` `994`, both `copy_for_sort` (`871-880`, called `1021`, `1083`) | none: the input (static or shared) is never written | T holds (`rt.zt:6962`) |
| sort_by | `codegen.zt:7965-7995`. Inline items: `inline_sort_code` `8755-8786` (`views_of`/`boxes_of` `rt.zt:6395-6453`, sort copy, `gather` `6455-6490` frees the views list and the sorted copy, distinct because the sort copies). Keyed: `rt_emit_keyed_sort` `rt.zt:6642-6690` (copies first, `6657`). Else `list_sort_by` = merge sort above. The comparator only picks a side (`7116-7126`) | `wasm_codegen.zt:1992-2014`: `inline_sort` `685-705`, `keyed_sort_routine`, `sort_routine` (copy first) | none: an inconsistent comparator cannot move indices out of `[lo, hi)` | T holds (`rt.zt:7111`) |
| starts_with | none | none | n/a | not in final IR: Str `ir.zt:256`, Bytes `bytes.zt:60` -> `starts_with_text` |
| starts_with_text | `codegen.zt:7885` -> `runtime.zt:2139` | `wasm_codegen.zt:1939` | none; no U | T holds: call to runtime.starts_with_text |
| str_slot_order | made by `maps.zt:520-526`, `992-1005`; `codegen.zt:7885` -> `str_slot_order(keys: List[Str]) -> List[Int]` `runtime.zt:1837` (`str_word` (T row), `new_list`) | `wasm_codegen.zt:1939` | none; result only indexes through `OIndex` | T holds: call to runtime.str_slot_order; no U |
| sum | none | none | n/a | not in final IR: `closures.zt:100`, `181-184` (`float_sum` `389`, `int_sum` `398`, which aborts on overflow) |
| take_map_value | none | none | n/a | not in final IR: made by `map_takes.zt:233` (pass 4), lowered by `maps.zt:314-316` -> `take_value` `maps.zt:436` (pass 5) |
| take_map_value_or_abort | none | none | n/a | not in final IR: made by `map_takes.zt:232`, lowered by `maps.zt:314-316` |
| to_fixed | none | none | n/a | not in final IR: `closures.zt:62`, `206-207` -> `guarded_routine(to_fixed_problem, to_fixed_text)` |
| to_fixed_problem | A builtin in final IR: made by `closures.zt:617`, in `runtime_routines` (`ir.zt:201`). `codegen.zt:7885` -> runtime fn `to_fixed_problem(x: Float, digits: Int) -> Str` `runtime.zt:1402` | `wasm_codegen.zt:1939` | none; result only feeds `byte_len`/`TAbort`; body uses `poke` (C), no U | T holds: an IR builtin whose template calls runtime.to_fixed_problem |
| to_fixed_text | `codegen.zt:7885` -> `to_fixed_text(x: Float, digits: Int) -> Str` `runtime.zt:1409` (`raw_byte_slice` (T row), `poke` (C)) | `wasm_codegen.zt:1939` | none in the template; no U | T holds: call to runtime.to_fixed_text, body checked as IR |
| unreachable | `codegen.zt:8022-8026`: `unreachable_message(reason)` `runtime.zt:1833` -> `abort_with_site` | `wasm_codegen.zt:2034-2042` | none; returns never | T holds |
| unwrap_or | `codegen.zt:7665-7673`: payload at 16 read only when tag == 0 (`cbnz` `7669`) | `wasm_codegen.zt:1759-1761`: if/else on the tag | none | T holds |
| upper | none | none | n/a | not in final IR: `ir.zt:256` -> `upper_text` |
| upper_text | `codegen.zt:7885` -> `runtime.zt:2168` -> `ascii_case(s, 97)` | `wasm_codegen.zt:1939` | none; no U | T holds: call to runtime.upper_text |
| values | none | none | n/a | not in final IR: `maps.zt:321-322` (`HelperValues`) |

#### seek_char_from: should be U (native)

Native template `rt.zt:2003-2018`, called with `(s, target = end, from_char = start, from_byte = first)`
(`codegen.zt:7934-7935`, operands from `closures.zt:686`).

- **Inline `s`.** The template loads `ldr(SEEK_LENGTH, x0, 8)` (`rt.zt:2012`) with no `INLINE_BIT` test, unlike
  `seek_core` (`rt.zt:2063`). An inline Str (bit 63 set) is dereferenced as an address.
- **Backward walk.** When `from_char > target` (unsigned, `walk_to_char` `rt.zt:2189`), the backward walk
  (`rt.zt:2201-2209`) decrements `from_byte` and reads `SEEK_BYTES[from_byte - 1]` (`branch_if_continuation`
  `rt.zt:2174-2179`). Nothing compares `from_byte` with the length on this path. A `from_byte` past `byte_len(s)` reads
  past the object, and a negative one reads before it, until it meets a byte that is not a continuation byte. (The
  forward walk is bounded at `rt.zt:2190-2191`, and the answer is clamped at `2211-2212`.)

The template tests none of these. The made IR meets the precondition only through facts no rule checks:

- `first` comes from `seek_char(whole, start)` and has passed `first > -1` (`closures.zt:670-676`). That holds only for
  a heap Str, and then `first` is a char boundary at most the length.
- `0 <= start <= end` was tested at `closures.zt:659-660`, so the backward branch is not taken.

So the row's fact is "`s` is a heap text, `from_byte` is the byte offset of char `from_char` and at most `byte_len(s)`".
User source cannot reach it: the name is declared nowhere in `lib/` (grep), and only the Str `slice` lowering emits it
(`closures.zt:686`). Wasm is total: the template is the constant -1 (`wasm_codegen.zt:1904-1905`), so wasm never takes
this path.

#### Other observations (no class change)

- **wasm `ok_or`.** `ok_or_routine` (`wasm_rt.zt:1513-1522`) evaluates `addr(option) + load(16)` before `SELECT`.
  For None, which is always the 16-byte static `[STATIC_RC, 1]` (`wasm_codegen.zt:1031-1032`, `wasm_rt.zt:534-536`,
  `455`), that reads the next 8 bytes of the data segment, and the value is discarded. The read stays inside linear
  memory and never reaches the result. Native branches first (`rt.zt:7396`). A checker fact would not change this;
  only a template edit would. It is listed because it is literally an out-of-object read.
- **`push` with a view item.** For an inline list, `push` copies `words` words from a view (`copy_item_words`
  `codegen.zt:3047-3051`). This is sound only while the list the view points into is alive and unwritten. That is
  V1.9 with stage 6 (V5/V6), not an operand-value hole in the template.
- **`sort` / `sort_by` parallel mode.** `sort_mode` (`codegen.zt:8747-8753`) may pick a parallel sort from the
  comparator. That is a compile-time choice, not an operand value. I did not read the region driver.

### Class T review, slice b: text and byte builtins

Repo main at 923f14ac (branch memsafe-s5-prep). Read only. "cg" = compiler/codegen.zt,
"wcg" = compiler/wasm_codegen.zt, "rt" = compiler/rt.zt, "wrt" = compiler/wasm_rt.zt, "run" = lib/runtime.zt, "audit row N" =
line N of docs/notes/native-audit.md (its §2 contract table), "ms" = docs/notes/memory-safety.md. Shared facts used below:

- Native writable test: `branch_unless_writable` rt:5206-5214 refuses inline (INLINE_BIT 63), STATIC_BIT 52, and SHARED_BIT 53 unless
  owned. wasm `writable` wrt:1172-1174 refuses any of header bits 53-55 (wasm STATIC_RC = bits 53-55, wrt:13).
- Allocation of a negative or >= 2^44 count: `words_to_bytes` rt:1357-1362 and the `tst SATURATED_WORD_BITS` of
  `emit_str_with_room` rt:5231-5233 turn the request into 0 bytes; `size_class` rt:2625-2631 maps 0 to class 256 >= CLASS_COUNT 192
  (rt:61), which the allocator refuses (audit row 49, fix 859fe1d). wasm: `count_to_bytes` wrt:720-723, `alloc` wrt:1621-1628
  aborts on class >= CLASS_LIMIT.
- Size classes from `size_class` are powers of two >= 16 bytes (rt:2606-2614, MIN_CLASS 16, rt:2714-2717), so data capacity is a
  multiple of 8.
- Runtime calls (`runtime_into` cg:3400, `call_runtime`; wasm `call_runtime`): operands passed in declared order; the body is
  checked as IR (safe-ir-rules P2/P4). "U names" below = class U builtins named directly in the body's source (pass-made ones not
  visible from source were not checked).

| name | native template (file:line) + tests | wasm template (file:line) + tests | operand values reaching memory untested | verdict |
|---|---|---|---|---|
| append_text | cg:7609 -> `builder_code` cg:940-964; fast path `append_inline_piece_in_place` cg:968-993 (dst heap, piece inline, header bits 52-55 clear cg:966, length + 8 <= capacity); routine `emit_append_text` rt:5246-5302: writable, length + added <= capacity (unsigned) before any store, inline piece boxed; refusal "no room in the text" cg:1023-1026 | wcg:2100 -> `builder_code` wcg:1638-1659; `append_text` wrt:1195-1205: writable, length + len(text) <=u capacity | none (dst inline/static/foreign-shared refused; rc > 1 aliasing not tested, by design ms:384, no access outside the object) | T holds (audit row 51; rt:5258 writable, rt:5262-5264 and rt:5273-5275 end <= capacity) |
| ascii_case | cg:7593 `rt_call` -> `emit_ascii_case` rt:8063-8137: inline handled in register, heap <= 7 bytes gathered from length word, longer copied into a fresh len + 16 object, word loop next <= length, tail at length - 8 | wcg:2078 -> `ascii_case` wcg:2440-2456: alloc len + 16, loop at <u len | none (`low` only feeds arithmetic) | T holds (audit row 61; rt:8089 short heap, rt:8118 and rt:8128-8130 long loop bounds). Not memory: wasm flips bit 5 of any byte with byte - low <u 26 (wcg:2453), so a `low` >= 103 can turn a byte >= 128 into invalid UTF-8; only callers pass 65 and 97 (run:2165, run:2169) |
| ascii_char | cg:8142-8147: `refuse_outside_ascii` cg:1034-1043, `cmp_imm x9, 127` + `b.hi` (unsigned) to "ascii_char outside 0..127", then INLINE_CHAR_TAG or b (no memory) | wcg:2080-2082: `refuse_outside_ascii` wcg:1661-1669 (`I64_GT_U` 127, abort) before the table read ascii + 24 * b | none while the test is emitted; it is dropped when `index_checks_below` (bounds.zt:1066) proves 0..127 | should be C (no longer U: part 4 step 6, ms:1788-1819; cg:1035, wcg:1662) |
| ascii_range | cg:7580-7586: x0 boxed (cg:7584), `emit_ascii_range` rt:7875-7911: `clamp_range_to_length` rt:7817-7821 clamps start and end to [0, len] (signed), word loop next <=u end | wcg:1932 -> `ascii_range` wcg:2405-2415 via `clamped_scan` wcg:2387-2398 | none | T holds (audit row 59) |
| byte_char | cg:7560-7567: b >u 255 aborts "byte_range_error", then INLINE_CHAR_TAG or b (no memory) | wcg:1795 -> `byte_char` wcg:2178-2186: b >u 255 aborts; b < 128 indexes the 128-entry table (wrt:451-457), else alloc 17 | none | T holds (wcg:2179, wcg:2182) |
| byte_len | cg:7936-7939 `str_len` rt:1085-1095 (inline length bits, else length word) | wcg:1963 length word | none | T holds |
| byte_slice | cg:7696 -> `byte_slice_code` cg:8309-8325: end >u len, start >u end abort, char boundaries, then copy | wcg:1785-1787: `byte_slice_check` wcg:2213-2219 (same two unsigned tests + boundaries), then clamped `raw_byte_slice` | none | T holds (cg:8318-8321, wcg:2217) |
| bytes_from_list | cg:7570-7574: "byte_range_problem" unless literal, then `runtime_into("bytes_of_list", [xs])` | wcg:1799-1801 same | none: run.bytes_of_list(xs: List[Int]) run:2744, calls `str_from_bytes(xs, 0, xs.len())`; no U names | T holds (call to runtime.bytes_of_list, body checked as IR) |
| bytes_get | rename of Bytes `get` (bytes.zt:54-55); cg:7885-7891 `runtime_routines` (ir.zt:198-203) -> run.bytes_get(b: Str, i: Int) run:2736 | wcg:1939 same | none (body tests 0 <= i < byte_len) ; no U names | T holds (call to runtime.bytes_get) |
| bytes_set | made from Bytes `b[i] = v` (bytes.zt:70-71); cg:8092 -> `bytes_set_code` cg:9039-9071: index <u len unconditional (`text_bounds_check` cg:4504-4512), value test removable by `ranges_within` (not a memory test: strb stores the low byte), store only into a unique non-static heap object (header << 8 == 256), else `bytes_unshared` copy | wcg:1797 -> `bytes_set` wcg:2201-2211: index >=u len and value >u 255 abort, `shared` (wrt:661-663, covers static) copies first | none | T holds (cg:9043, cg:9053-9057, wcg:2206-2208) |
| bytes_slice | rename of Bytes `slice` (bytes.zt:56-57); cg:7568 -> `bytes_slice_code` cg:8327-8338: end >u len, start >u end abort | wcg:1791-1794: same two unsigned tests, then clamped slice | none | T holds |
| bytes_text | made by `erase_bytes` for Bytes `to_str`/`show` (bytes.zt:119-127); `runtime_routines` cg:7885 -> run.bytes_text(b: Str) run:2777 | wcg:1939 | none; body uses `new_list`, `poke` (C), `str_from_bytes`; no U names | T holds (call to runtime.bytes_text) |
| bytes_to_text | rename of Bytes `to_text` (bytes.zt:58-59); `runtime_routines` -> run.bytes_to_text(b: Str) run:2740 | wcg:1939 | none; no U names | T holds (call to runtime.bytes_to_text) |
| char_at | cg:7690 -> `char_at_code` cg:4369-4393: empty chars list: index <u str_len (cg:4378, unconditional), byte ORed into INLINE_CHAR_TAG (no memory); else index <u len(list) (`bounds_check` cg:5172-5180) | wcg:1775 -> `char_at` wcg:2239-2249: index bounds tested, but the loaded text byte indexes the ascii table (ascii + 24 * byte, wcg:2247) with no byte < 128 test | wasm: a text byte 128..255 with an empty chars list | still U (wasm, wcg:2247); native T |
| char_run | cg:7688-7689 `runtime_into("char_run", [s, cs, start, end])` | wcg:1773-1774 | none: run.char_run(s, cs, start, end) run:2022 (order as made, char_views.zt:717); raw_byte_slice clamps, `cs[i]` checked; no U names | T holds (call to runtime.char_run) |
| chars | cg:7684-7685 -> run.chars_list(s) run:2034 | wcg:1769-1770 | none; U name in body: `ascii_char` (run:2040, guarded by b < 128) | T holds (call to runtime.chars_list) |
| chars_view | cg:7686-7687 -> run.chars_view(s) run:2017 | wcg:1771-1772 | none; no U names (callee chars_list uses ascii_char) | T holds (call to runtime.chars_view) |
| concat | cg:8018 -> `list_concat_code` cg:3159-3166 -> `emit_list_concat` rt:6153-6206: in place only when unique (`branch_if_shared` rt:1162-1174, static counts as shared) and total <= capacity_words, else fresh copy (`remap_unique_large` re-tests unique, rt:5014-5025) | wcg:2028 -> `list_concat` wrt:1308-1335 (`unique_with_room` wrt:725-728) | none (lengths are the objects' own) | T holds |
| drop | cg:8020 -> `take_drop` cg:8790-8817: n clamped to [0, len] (signed csel), slice [n, len) -> `emit_list_slice` rt:6308-6355 (in place only when unique) | wcg:2032 -> `take_drop` wcg:2302-2316 (same clamp) -> `list_slice` wrt:1365-1393 | none | T holds (cg:8798-8802, wcg:2309-2310) |
| find_byte | cg:8124-8141: text boxed, loop exits on at >=u len before each load | wcg:2072 -> `find_byte` wcg:2469-2478: at >=u len exits | none (negative start exits at once, returns start; its user `raw_byte_slice` clamps, split_loops.zt:298-299) | T holds (audit row 62; cg:8133-8134) |
| join | cg:7876-7877 -> run.join_texts(items, sep) run:2097 | wcg:1934-1935 | none; no U names | T holds (call to runtime.join_texts) |
| join_wrapped | made by joined.zt:115 ([pre, items, sep, post]); `runtime_routines` cg:7885 -> run.join_wrapped run:2101 | wcg:1939 | none; body uses `str_with_room`, `append_text` (both T, tested); no U names | T holds (call to runtime.join_wrapped) |
| len | list: cg:7927-7929 length word; Str: cg:7940-7962 inline count or length word when TEXT_ASCII_BIT, else `emit_str_chars` rt:1873 (boxes inline; `mark_text` rt:2279-2291 skips static and shared headers); Map lowered to the keys list (maps.zt:343-345); Bytes renamed `byte_len` (bytes.zt:52-53) | wcg:1963 (list), wcg:1965-1967 RStrChars | none | T holds |
| list_capacity | cg:8016-8017 -> `list_capacity` cg:5694-5704: reads header word 0 only, (class_sizes[class] - 16) >> 3 | wcg:2026-2027 constant 0 | none for memory. The result is a count `push_at` trusts; on a static list (class byte 0, class_size 1, rt:2606-2609) it is about 2^61 (F10, safe-ir-rules:952). Only emitter: counted_push.zt:165, on a `reserve` result; not declared, so user source cannot name it | T holds (template); trust of the result stays with V4.6 (safe-ir-rules:697-699) |
| new_list | cg:8166-8170 -> `emit_new_list` rt:5111-5121: `words_to_bytes` saturates n < 0 or >= 2^44 to a refused class, then n zeroed words | wcg:2089-2093 -> `new_list` wrt:1158-1166 (`count_to_bytes`, then fill) | none | T holds (audit row 49, fixtures new_list_negative, new_list_minus_two) |
| put_range | cg:7609 -> `builder_code` cg:940-964 (refusal "range outside the bytes", cg:995-997, cg:1023-1026) -> `emit_put_range` rt:5162-5204: count <=u len(dst), at <=u len(dst) - count, count <=u len(src), from <=u len(src) - count (inline dst has length 0, inline src boxed) | not in wasm: no dispatch (`is_builder` wcg:1616-1618 omits it), falls to the error branch wcg:2117-2123 | dst static (read-only data) or SHARED and not owned: no writability test before `copy_bytes` writes count bytes at dst + 16 + at (rt:5188-5195) | should be U (rt:5162-5204 has no `branch_unless_writable`; audit row 56 "writability not tested") |
| put_str_word | cg:7609 -> `builder_code`; fast path `put_word_in_place` cg:999-1021 (heap, at >= 0, header bits 52-55 clear, at + 8 <=u len); routine `emit_put_str_word` rt:5333-5354: writable, at sign bit, at + 8 <=u length | wcg:2100 -> `put_str_word` wrt:1219-1225: writable, at <s 0, at + 8 >u length refuse | none (at + 8 cannot wrap for 0 <= at < 2^63) | T holds (audit row 55) |
| raw_byte_slice | cg:8148-8153: `empty_unless_within` cg:8292-8298 (end >u len -> 0, start >u end -> end), copy `slice_loaded_bytes` cg:8300-8307 | wcg:2083 -> `raw_byte_slice` wcg:2164-2170 (same clamp) | none | T holds (audit row 46, dee1ac2) |
| reserved_texts | cg:8171-8181: `words_to_bytes(n, 2)` (saturating), alloc, length 0 | wcg:2094-2099: `count_to_bytes(n, 2)`, alloc, length 0 | none (an ordinary empty list with capacity, safe-ir-rules:711) | T holds (audit row 50) |
| room | cg:7609 -> `builder_code` (no refusal) -> `emit_room` rt:5304-5315: capacity - length when writable, else 0; reads only | wcg:2100 -> `room` wrt:1207-1210 | none | T holds (audit row 57) |
| scan_byte | cg:7580-7586: x0 boxed, `emit_scan_byte` rt:7825-7873: start, end clamped to [0, len] (rt:7827), word loop next <= end (signed, both >= 0), byte tail at < end | wcg:2074 -> `scan_byte` wcg:2417-2425 via `clamped_scan`; Bytes form is the same object after `erase_bytes` (audit line 92) | none | T holds (audit row 58) |
| scan_escape | cg:7587-7592 (no box) -> `emit_scan_escape` rt:7941-8027: `str_len`, both bounds clamped (rt:7962-7964) before the first load, inline path in register, heap tail word at end - 8 only when end >= 8 | wcg:2076 -> `scan_escape` wcg:2427-2438 via `clamped_scan` | none | T holds (audit row 60) |
| shorten | cg:7609 -> `builder_code` (refusal "cannot shorten the text") -> `emit_shorten` rt:5317-5331: writable, n <=u length | wcg:2100 -> `shorten` wrt:1212-1217: writable, n >u length refuse | none | T holds (audit row 57) |
| slice | not dispatched by either generator; List and Str: helper `bounded_slice` closures.zt:633-648 (0 <= start <= end <= len, then `take`/`drop`) and `bounded_text_slice` closures.zt:650-699 (`raw_byte_slice`, `seek_char`, `slice_chars`); Bytes renamed `bytes_slice` bytes.zt:56-57 | same passes | n/a | not in final IR (closures.zt:100-107, closures.zt:204-205, bytes.zt:56-57) |
| split | cg:7878-7884: empty separator aborts "split_empty", then run.split_text(s, sep) run:2076 or run.split_prefix(s, sep, limit) run:2080; Bytes form is Str after `erase_bytes` (zontan.zt:242) | wcg:1936-1938 same | none; no U names | T holds (call to runtime.split_text / split_prefix) |
| str_from_bytes | cg:8154-8161 -> `emit_str_from_words` rt:5856-5908: end >u len(xs) or start >u end returns 0, call site aborts "range outside the list" (cg:8161); inline path does not mask items (wrong text, register only) | wcg:2085 -> `str_from_bytes_code` wcg:1671-1680 -> `str_from_words` wrt:1263-1281 (same two tests) | none | T holds (audit row 47) |
| str_with_room | cg:7609 -> `builder_code` -> `emit_str_with_room` rt:5225-5244: n with bits >= 2^44 or negative becomes a 0-byte request (refused class); always heap, length 0 | wcg:2100 -> `builder_code` wcg:1643-1647 -> `str_with_room` wrt:1180-1193 (same saturation via SATURATED_WORD_SHIFT wrt:58) | none | T holds (audit row 48; ms §5.1.2 As built, ms:477-507) |
| str_word | cg:8119-8123 -> `load_word_big_endian` cg:4467-4502: inline at >=u 8 -> 0, heap at >=u len -> 0, len - at < 8 reads the 8 bytes ending at the text's end (inside header + data) | wcg:2070 -> `str_word` wcg:2458-2467: each byte read only when at <u len | none | T holds (audit row 45) |
| take | cg:8020 -> `take_drop` cg:8790-8817 (slice [0, n), n clamped) | wcg:2032 -> `take_drop` wcg:2302-2316 | none | T holds |
| text_address | cg:7727 -> `box_code` cg:2105-2116: returns the operand word as Int, no memory access | wcg:1750 -> `box_code` wcg:386-393 | none (the Int is an address the web host reads through the web imports, lib/std/web.zt:647-651, 1749-1755: rows of slice g) | T holds |
| text_is_ascii | cg:7930 -> `text_is_ascii_code` cg:5583-5604: inline payload bits or header TEXT_ASCII_BIT; with check_text first `str_chars` | wcg:1901-1902 constant 0 | none | T holds |
| text_of_bytes | declared lib/std/fs.zt:32; `runtime_routines` cg:7885 -> run.text_of_bytes(xs) run:2748 | wcg:1939 | none (body refuses items outside 0..255, then `bytes_of_list`); no U names | T holds (call to runtime.text_of_bytes) |
| to_bytes | Str form aliased away (bytes.zt:105, `erase_bytes`); List[Int] form renamed `bytes_from_list` (bytes.zt:76-77) | same passes | n/a | not in final IR (bytes.zt:76-77, bytes.zt:105) |
| to_int_or | made by parse_defaults.zt:106 ([text, fallback]); cg:7896 -> `int_or_default` cg:8669-8700: inline text parsed in registers, else run.parse_int_or(s, fallback) run:1581 | wcg:1945 run.parse_int_or | none; no U names | T holds |
| to_str | cg:7900-7902 -> `text_of` cg:5486-5521: Int `small_int_text` rt:5910 (unsigned bound, registers) then run.int_text; Float run.float_text; Str itself; Bool/Unit static texts | wcg:1949 -> `text_of` wcg:1518-1538 | none | T holds |
| to_text | Bytes form renamed `bytes_to_text` (bytes.zt:58-59) | same | n/a | not in final IR (bytes.zt:58-59) |
| trim | cg:7892-7893 -> run.trim_text(s) run:1646 | wcg:1941 | none; no U names | T holds (call to runtime.trim_text) |
| truncate_text | made by legalize.zt:198 and bytes.zt:128 ([text, limit]); cg:7682-7683 -> run.truncate(text, limit) run:1721 | wcg:1767-1768 | none; no U names | T holds (call to runtime.truncate) |
| zeroed_str | cg:7609 -> `builder_code` -> `emit_str_with_room(zeroed)` rt:5225-5244: saturation as str_with_room, length n, (n + 7) >> 3 words zeroed inside a power-of-two capacity | wcg:1643-1647 -> `str_with_room(zeroed)` wrt:1180-1193: fill n bytes | none | T holds (audit row 48) |

#### Rows not `T holds`

**ascii_char: should be C (was U:R4).** Part 4 step 6 put the test in both generators: native `refuse_outside_ascii` cg:1034-1043
(`cmp_imm` 127 + `b.hi`, unsigned, so negative and huge bytes refuse with "ascii_char outside 0..127"), wasm wcg:1661-1669
(`I64_GT_U` 127, abort) before the read of the 128-entry table at wcg:2082 (table wrt:451-457). On wasm a byte outside 0..127 read
past the table into the static data after it; that is now refused. On native the template touches no memory either way (the test
keeps the §5.1 UTF-8 rule, ms:1349-1353). The test is not unconditional: `index_checks_below(fg.checks, value, 128)`
(bounds.zt:1066; cg:1035, wcg:1662) drops it when ranges plus learned facts place the byte in 0..127, which is the C definition
(a test a fact may remove); ms:1818-1819 already says stage 4's `decide_checks` must annotate that drop. User source reaches it
through `chars(s)[i]` (char_views.zt:490-493 rewrites a `char_at` on an ASCII text into `checked_byte_at` + `ascii_char`), and
std through std.native (lib/native.zt:6). Fixtures: tests/builders `ascii_char_128`, `_negative`, `_large`, `_list_*` (ms:1802-1804).

**char_at: still U (wasm only; native T).** wasm `char_at` wcg:2239-2249: when the chars list is empty (wcg:2245) it tests the index against
the text (wcg:2246) and then computes `ascii + 24 * byte` from the loaded text byte (wcg:2247) with no byte < 128 test. A text byte
128..255 gives an address up to ascii + 6,120, past the 3,072-byte table (wrt:451-457), into the static texts laid out after it
(wrt:458-462); the result is used as a Str object, so its "length" word is whatever lies there and later reads (and an rc update
on a header that does not look static) leave any object. What keeps it from happening is a pass invariant, not a test: the list is
`chars_view(text)` of the same unchanged text (char_views.zt:191, 228, 579, 588; `text_may_change_after` char_views.zt:362), and
run.chars_view returns `[]` only when `s.len() == byte_len(s)` (run:2017-2020). User source reaches it through prelude `chars` plus
an index. Native `char_at_code` cg:4369-4393 has no table: the empty-list path ORs the byte into INLINE_CHAR_TAG (cg:4380-4382), so
a non-ASCII byte makes a non-UTF-8 one-byte text but reads nothing outside the text. Part 4 step 6 did not touch this template
(ms:1788-1819 names only `ascii_char`).

**put_range: should be U.** `emit_put_range` rt:5162-5204 tests all four range values unsigned in the subtraction form (rt:5171-5186),
so no index or count reaches memory untested, but it never tests that dst may be written: no `branch_unless_writable`
(compare `emit_append_text` rt:5258, `emit_shorten` rt:5320, `emit_put_str_word` rt:5338). A static dst (header STATIC_BIT 52, an
object in the data section, e.g. a `to_bytes` of a literal, which is the same object after `erase_bytes`, bytes.zt:105) or a SHARED
dst owned by another task gets count bytes written at dst + 16 + at by `copy_bytes` (rt:5188-5195). audit row 56 records the
precondition "dst writable (heap, not shared)" and "writability not tested". It also does not clear the text-kind bits
(`forget_text_kind` rt:5216, called by the other builders), so a dst carrying TEXT_ASCII_BIT keeps it after non-ASCII bytes land;
`len` (cg:7940-7962) and `text_is_ascii` then answer for the old bytes (no memory effect traced; the slice paths that follow it use
clamped `raw_byte_slice`, closures.zt:661-668). Reach: std only, through the std.native import (lib/native.zt:111); the std callers
(lib/std/compress.zt 248-1797, lib/std/tls_cipher.zt 202-2164) pass buffers std code made, and the dst-forwarding helpers
`chacha20_xor`, `aes_ctr_xor` and `seal_into` are private (tls_cipher.zt:196, 1086, 393). Native only; wasm has no template
(wcg:2117-2123).

### Class T review, slice c-arith (arithmetic, bit, float builtins)

Repo main at 923f14ac. Paths: `cg` = compiler/codegen.zt, `wcg` =
compiler/wasm_codegen.zt, `rt` = compiler/rt.zt, `wrt` = compiler/wasm_rt.zt, `run` = lib/runtime.zt, `a64` =
compiler/arm64.zt. Lowering passes 2, 3, 5, 6, 25 always run (compiler/zontan.zt:317-327); the words pass (pass 13,
zontan.zt:266-268) runs only when optimizing, on both targets (WASM_PASS_COUNT 28, zontan.zt:1643, 1653).

Signature notes asked for. `crc32_byte` and `crc32_word` are `(Int, Int) -> Int` (lib/native.zt:105-106): register
operations only, no buffer. The two-operand `le16`..`be64` `(b: Bytes, at: Int)` ARE memory reads of `b` at `at`
(width 2, 4 or 8). The one-operand forms `(n: Int) -> Bytes` build a new text. Every read is tested on every path,
so they stay T, not C: no witness entry removes the test (§3 table, safe-ir-rules.md:120-128).

| name | native template (file:line) + tests | wasm template (file:line) + tests | operand values reaching memory untested | verdict |
|---|---|---|---|---|
| abs | Float: `fabs`, cg:7921-7922. Int: lowered before codegen (see verdict) | Float: F64_ABS, wcg:1953-1955 | none: register op | T holds (Float), cg:7921. Int arity: not in final IR, closures.zt:60, 101-107 (helper `int_abs` closures.zt:577, pass 2 zontan.zt:237) |
| add_carry | carry_code cg:8866-8893: `adds`/`adcs` 64-bit, carry-in from flags or `cmp c, 1` | carry_operation wcg:2331-2338: x+y+c | none. Pass-made only (words.zt:355-376), no range claimed (§10) | T holds, cg:8866 |
| atan2 | renamed `atan2_float` | renamed | n/a | not in final IR: closures.zt:96-98 via ir.zt:265-267 (pass 2) |
| band | `and`/`and_imm` cg:8027-8041 (immediate only when `logical_immediate` encodes it, cg:1116-1121) | I64_AND wcg:2044-2046 | none. §8.2 band row holds: real AND on both targets | T holds, cg:8034 |
| be16 | read: `abort_on_problem("bytes_int_problem")` then `runtime_into("bytes_int_at", [b, at, 2, 1])` cg:8096-8100. Test run.zt:2697-2703 (`at >= 0 && at <= n - width`); body run.zt:2705-2713 uses only `byte_at` (class C, body checked as IR). Build: `int_bytes` cg:8101-8107, run.zt:2726-2733 (`new_list(width)`, `poke` class C, `str_from_bytes`) | binary_int wcg:2188-2198: same problem test + `bytes_int_at` / `int_bytes_problem` + `int_bytes` | none. Range [0, 65535]: holds for every operand on both targets: width is the immediate 2 (cg:8097, wcg:2189), the body ORs two `byte_at` results (each [0, 255]) after `shl 8` from 0 (run.zt:2708-2709). Build: the native value test is dropped on witness ranges (`fits_int_bytes` cg:9031-9037), which changes a value only (§8.4) | T holds, cg:8096 |
| be32 | as be16, width 4 (cg:8096-8100) | as be16 (wcg:2188-2195) | none. Range [0, 2^32 - 1] holds: four `byte_at` results folded from 0 (run.zt:2705-2713) | T holds, cg:8096 |
| be64 | read: inline `word_read_code` cg:8922-8955: `orr`+sign test (cg:8929-8931), `ldr len; sub 8; cmp at; b.gt` (cg:8932-8935), `ldr` + `rev` (cg:8950-8953); width 8 > INLINE_MAX (rt:53), so an inline text goes to the abort stub (cg:8926). Build: `int_bytes` cg:8101-8107 | binary_int wcg:2188-2198 | none, no range claimed | T holds, cg:8922 |
| bnot | `eor` with -1, cg:8042-8047 | I64_XOR -1, wcg:2054-2055 | none | T holds, cg:8042 |
| bor | `orr`/`orr_imm` cg:8027-8041 | I64_OR wcg:2044-2046 | none. §8.2 bor row holds | T holds, cg:8034 |
| borrow_out | carry_code cg:8866-8893: `subs`/`sbcs` to ZR, then `cset LO` (cg:8888) | wcg:2343-2344: formula `>>u 63` | none. Range [0, 1]: native `cset` writes 0 or 1 (cg:8888); when `flag_only` (cg:1392-1410) the value is never materialized, only consumed as a carry-in. Wasm `>>u 63` (wcg:2344) gives 0 or 1 for any operands | T holds, cg:8888 |
| bxor | `eor`/`eor_imm` cg:8027-8041 | I64_XOR wcg:2044-2046 | none | T holds, cg:8034 |
| carry_out | carry_code cg:8866-8893, `cset HS` (cg:8888) | wcg:2341-2342, `>>u 63` | none. Range [0, 1] holds on both (cg:8888, wcg:2342) | T holds, cg:8888 |
| ceil | `frintp` cg:7917-7918 | F64_CEIL wcg:1953-1955 | none | T holds, cg:7917 |
| cos | renamed `cos_float` | renamed | n/a | not in final IR: closures.zt:96-98, ir.zt:265-267 |
| count_ones | `is_bit_count` cg:8087-8090, SWAR cg:8996-9012 | I64_POPCNT wcg:2060-2062 | none | T holds, cg:8087 |
| crc32_byte | arm64 `crc32b` cg:8071-8080 (a64:624-626); x86-64 `missing_kernel_abort` cg:8072-8075, 8502-8507 | `[UNREACHABLE]` trap, wcg:1808-1809 | none: no buffer operand. std.native only; the audit lists it memory-free | T holds, cg:8071 |
| crc32_word | arm64 `crc32x` cg:8071-8080 (a64:620-622); x86-64 abort as above | trap, wcg:1808-1809 | none | T holds, cg:8071 |
| exp | renamed `exp_float` | renamed | n/a | not in final IR: closures.zt:96-98, ir.zt:265-267 |
| float_bits | register copy cg:8163-8165 | I64_REINTERPRET_F64 wcg:2087-2088 | none | T holds, cg:8163 |
| float_from_bits | `task_code` branch cg:7356-7358 (reached through `is_task_builtin` cg:7382, FLOAT_FROM_BITS in task_builtins tasks.zt:60) | F64_REINTERPRET_I64 wcg:1883-1884 | none. Audit: memory-free (native-audit/runtime-1-1952.md:32) | T holds, cg:7356 |
| floor | `frintm` cg:7915-7916 | F64_FLOOR wcg:1953-1955 | none | T holds, cg:7915 |
| funnel_shr | word_code cg:8821-8834: `extr(out, a, b, amount)` with `amount = int_values[args[2]]` or 0 (cg:8824, 8827). The encoder ORs `shl(lsb, 10)` into the word unmasked (a64:1288-1290) | wcg:2361-2364: `(a << (64 - k)) \| (b >>u k)`, wasm masks shift counts | native: a constant third operand outside 0..63 is encoded into other instruction fields (see below). Wasm: none | should be U (native): the third operand must be an `OInt` in 0..63, which nothing tests; cg:8824, a64:1289 |
| is_alpha | Str: `char_class` cg:5560-5580 reads byte +16 only after `len == 1` (cg:5571-5574) or the inline length-1 tag 129 (cg:5567-5570). Int (pass-made, char_views.zt:517): `byte_class` cg:5606-5612, `classify_byte` cg:5619-5637, fused `byte_test_flags` cg:3745-3757. Arithmetic only, no table | Str: `char_class` wcg:2267-2271 (`len == 1` test, then `load8(16)`); wasm has no inline texts. Int: `classify_byte` wcg:2273-2280 | none. The row lists only `(Str) -> Bool`; the `(Int) -> Bool` arity made at char_views.zt:517 needs its own row (V1.13 completeness, not memory) | T holds, cg:5571 |
| is_digit | as is_alpha (cg:5626-5629) | as is_alpha (wcg:2277-2278) | none | T holds, cg:5571 |
| is_space | as is_alpha; Int form `cmp 32; b.hi` before the bit shift (cg:5631-5635) | wcg:2280 (`<=u 32` before the shift) | none | T holds, cg:5571 |
| le16 | read: word_read_code cg:8922-8940, test cg:8928-8935, `ldrh` [data + at] (cg:8937-8938). Inline text: stub cg:3897-3910 (tests `at >= 0`, `at <= inline_len - 2`). Build: `int_bytes` cg:8101-8107 | binary_int wcg:2188-2198 (`bytes_int_problem` + `bytes_int_at`) | none. Range [0, 65535] holds: `ldrh` zero-extends (cg:8938, base 0x78606800 = LDRH register, unscaled); stub `lsl`/`lsr` by 48 (cg:3906-3907); wasm through `bytes_int_at`, width 2 | T holds, cg:8935 |
| le32 | read: cg:8922-8948, `ldr w` (cg:8945); inline stub `lsl`/`lsr` 32 (cg:3906-3907). Build: cg:8101-8107 | binary_int wcg:2188-2198 | none. Range [0, 2^32 - 1] holds: a 32-bit load zero-extends (cg:8945); stub masks to 32 bits; wasm `bytes_int_at` width 4 | T holds, cg:8935 |
| le64 | read: cg:8922-8955 (`ldr` 64-bit cg:8950); inline text goes to the abort stub (width 8 > 7). Build: cg:8101-8107 | binary_int wcg:2188-2198 | none, no range claimed | T holds, cg:8935 |
| leading_zeros | `clz` cg:8087-8090, 8981-8982 | I64_CLZ wcg:2060-2062 | none | T holds, cg:8087 |
| log | renamed `log_float` | renamed | n/a | not in final IR: closures.zt:96-98, ir.zt:265-267 |
| max | Int/Float: `min_max` cg:8004-8005, 8727-8745 (`cmp`+`csel`; floats by total-order key). Str/Bytes lowered (see verdict) | Int/Float: `min_max` wcg:2014-2015, 2288-2299 (SELECT) | none. §8.2 min/max rows hold (true select) | T holds, cg:8727. Str: not in final IR, closures.zt:61, 101-107; Bytes after erasure through pass 6 (zontan.zt:246) |
| min | as max | as max | none | T holds, cg:8727 (Str/Bytes as max) |
| mul_high | `umulh` cg:8064-8070 | `mul_high` wcg:2348-2358 (32-bit halves) | none. Audit: no memory (native-audit/std-tls.md:39) | T holds, cg:8064 |
| next_random | `next_random_code` cg:8611-8635: no operand; `getrandom` of 8 bytes into the fixed slot system_scratch+16 (cg:8615-8623; 40-byte block rt:250, rt:1505) | wcg:1866-1871: globals only | none (no operands) | T holds, cg:8611 |
| pow | renamed `pow_float` | renamed | n/a | not in final IR: closures.zt:96-98, ir.zt:262-264 |
| range | `rt_call(rt.range)` cg:7963-7964; rt `emit_range` rt:6512-6533: count = end - start when signed GT, else 0 (rt:6517-6518); `words_to_bytes` gives 0 bytes when any of bits 44..63 is set (rt:1357-1361); a 0-byte request gets class 256, which reaches `too_large`, an abort (rt:2747, 4694-4695, 4736-4740); `mmap` failure traps (rt:2655-2663). The loop writes exactly `count` items, unsigned bound (rt:6524-6530) | `range_routine` wrt:1497-1510: same count (wrt:1504), `count_to_bytes` saturation (wrt:720-723), `alloc` aborts at class >= 126 (wrt:1621-1627), loop bounded by count (wrt:686-688) | none. Overflowing `end - start` (e.g. `range(INT_MIN, INT_MAX)`) sets bit 63, so the request saturates and aborts. A count below 2^44 gets exactly `count + 2` words. The stored length equals the items written | T holds, rt:6518 + rt:1357 |
| round | `frinta` cg:7919-7920 | `round_code` wcg:2259-2265 | none | T holds, cg:7919 |
| shl | `shift_code` cg:8894-8920: constant 0..63 as an immediate (cg:8898), otherwise `cmp n, 63; b.hi` abort (cg:8911-8912) | `shift` wcg:2376-2381: `abort_if n >u 63` | none. §8.2 shift rows hold | T holds, cg:8911 |
| shr | as shl (`asr`) | as shl (I64_SHR_S) | none | T holds, cg:8911 |
| sin | renamed `sin_float` | renamed | n/a | not in final IR: closures.zt:96-98, ir.zt:265-267 |
| sqrt | Float `fsqrt` cg:7908-7909; Float2 `fsqrt_2d` cg:7910-7914 | Float F64_SQRT wcg:1953-1955. Float2 never reaches wasm: made only by pass 28 `pair_float_operations` (zontan.zt:305), and wasm runs passes 0..27 (zontan.zt:1643, 1653) | none | T holds, cg:7908 |
| sub_borrow | carry_code cg:8866-8893 (`subs`/`sbcs`) | wcg:2339-2340 | none, no range claimed | T holds, cg:8866 |
| to_float | Int: `scvtf` cg:7903-7907. Str: renamed (see verdict) | Int: F64_CONVERT_I64_S wcg:1951-1952 | none | T holds (Int), cg:7903. Str arity: not in final IR, renamed `parse_float` ir.zt:259-261 via closures.zt:96-98 |
| to_int | Str: `runtime_into("parse_int", [s])` cg:7894-7895; run.zt:1585-1615 uses only `byte_len`/`byte_at`, body checked as IR. Float: `float_to_int` cg:8702-8718 (NaN, >= 2^63, < -2^63 abort) | Str: `call_runtime("parse_int")` wcg:1943-1944. Float: wcg:2252-2257 (same three tests) | none | T holds, cg:7894 / cg:8702 |
| trailing_zeros | cg:8087-8090, 8983-8990 | I64_CTZ wcg:2060-2062 | none | T holds, cg:8087 |
| ushr | as shl (`lsr`) | as shl (I64_SHR_U) | none | T holds, cg:8911 |
| word_add | word_code cg:8821-8834: `add_w` (cg:8831); x86-64 WordArith (x64_decode.zt:545, x64_translate.zt:1279) | word_operation wcg:2370-2373: I64_ADD then `& 0xFFFFFFFF` | none. Range [0, 2^32 - 1] holds for every operand: a W-register write zero-extends (cg:8831); wasm masks (wcg:2373) | T holds, cg:8831 |
| word_mul | `mul_w` cg:8831 | I64_MUL + mask, wcg:2370-2373 | none. Range holds (cg:8831, wcg:2373) | T holds, cg:8831 |
| word_rotr | word_code cg:8829: `ror_w(out, a, amount)`, `amount = int_values[args[2]]` or 0 (cg:8824); encoder `shl(shift, 10)` unmasked (a64:1276-1278); `builtin_immediate` passes any constant 0..63 as the immediate (cg:1133-1134) | wcg:2366-2368 + mask wcg:2373 | native: a constant third operand outside 0..31 (see below). Range [0, 2^32 - 1]: on wasm, holds for every operand (wcg:2373). On native, holds only for a constant amount in 0..31, or a non-constant one (which becomes 0) | should be U (native): third operand must be an `OInt` in 0..31; cg:8824, a64:1277 |
| word_sub | `sub_w` cg:8831 | I64_SUB + mask, wcg:2370-2373 | none. Range holds (cg:8831, wcg:2373) | T holds, cg:8831 |
| wrapping_add | `add`, or `add_imm` for a constant 0..4095, cg:8050-8055, 8064-8070 | I64_ADD wcg:2049-2051 | none. §8.2 row holds | T holds, cg:8064 |
| wrapping_mul | `mul`, or shift/add for factors 2^k and 2^k+1 <= 17 (cg:8048-8049, 1168-1190) | I64_MUL wcg:2049-2051 | none. §8.2 row holds (`a * 2^k + a` is exact under wrap) | T holds, cg:8064 |
| wrapping_sub | `sub` / `sub_imm`, cg:8050-8055, 8064-8070 | I64_SUB wcg:2049-2051 | none | T holds, cg:8064 |

#### Rows not `T holds`

##### word_rotr (should be U, native)

Operand: the third operand of `word_rotr(x, x, k)`. `word_code` takes `k` from `fg.int_values` (cg:8824). If `k` is not
a constant it becomes 0, which only gives a wrong value. If `k` is a constant, it goes unmasked into `ror_w`
(a64:1276-1278: `bor(base, shl(shift, 10))`, base 0x13800000 = 32-bit EXTR). Three cases:

- k in 32..63: `builtin_immediate` (cg:1133-1134) accepts it, and imms<5> = 1 with sf = 0 is an unallocated
  encoding: SIGILL. The [0, 2^32 - 1] range claim is then empty, but the template is not "total".
- k >= 64 or negative: the bits land in Rm (16-20), N (22) and the opcode bits (23-31). The encoder only adds bits,
  so the word becomes another instruction. Example: k = 65536 sets bit 26, and 0x13800000 | 1 << 26 has bits 31..26 =
  000101, an unconditional `B` with a garbage imm26. Control then goes to an arbitrary code offset, which can reach
  any memory effect.
- On those words, the range claim (§10, bounds.zt:733-734) that later index facts would trust has no template behind it.

No run-time test exists, and none is possible: this is an untested fact on a constant operand, the "U" kind.

Reachability: user source cannot name `word_rotr`. It is absent from the closed prelude (check.zt:944-958) and from
lib/native.zt. Only the words pass makes it, with `k = 32 - a` for `0 < a < 32` (words.zt:315-325, 329-333), so
1..31. A wrong pass is exactly what the checker would accept under class T.

##### funnel_shr (should be U, native)

Same mechanism. `extr(out, a, b, amount)` (cg:8827) with `amount = int_values[args[2]]` (cg:8824), encoded
unmasked (a64:1288-1290, base 0x93C00000 = 64-bit EXTR). Valid for 0..63. A constant >= 64 or negative spills into
Rm/N/opcode bits. Example: k = 65536 sets bit 26, giving bits 31..26 = 100101, a `BL` with a garbage offset.

Reachability: not nameable from user source (not in the prelude, check.zt:944-958). The words pass makes it only with
`0 < amount < 64` (words.zt:335-343, 507-511). No result range is claimed for this row. Wasm masks every shift
count (wcg:2361-2364), so wasm is fine.

The x86-64 path was not traced. There, `x64_decode` matches EXTR/ROR words by field mask (x64_decode.zt:534-539) and
rejects words it cannot decode (x64_decode.zt:152-175). A spilled word is therefore either refused at build time or
decoded as another form. Not checked further.

#### Remarks (no verdict change)

- `is_alpha`, `is_digit`, `is_space`: the `(Int) -> Bool` arity made by char_views.zt:517 is missing from the row's
  signature (prelude only declares `(Str) -> Bool`). It is memory-free, but V1.13 would reject it unless the row gets
  the wider signature (§10 "wider row" rule).
- Ranges in §8.2 for `band`, `bor`, `bxor`, `wrapping_add`, `wrapping_mul`, shifts, `min` and `max` were checked against
  the templates: each is the plain machine operation on both targets, so the transfer rows hold. bounds.zt:728-786
  matches §8.2.

### Class T review, slice d1: syscalls and kernels

Repo main at 923f14ac. Read-only; nothing built or run. Paths are relative
to the repo. "cg" = compiler/codegen.zt, "rt" = compiler/rt.zt, "wcg" = compiler/wasm_codegen.zt, "wrt" =
compiler/wasm_rt.zt, "BA" = tests/builders/std/builders_arguments.zt, "BK" = tests/builders/std/builders_kernels.zt.

How wasm treats the rows: wcg `builtin` dispatches only the names given in the wasm column below. Every other name falls
to the final `else` and is a build error, `Err("builtin `name` on (...)")` (wcg:2118-2122). The hash kernels are the
one exception: they compile to `unreachable`, a trap (wcg:1808-1809). No name of this slice is a web import
(wrt:179 `web_import_list` holds only `web_*`). On x86-64 the hash and GCM kernels abort at the call site with "no
<name> kernel on this target" (`missing_kernel_abort`, cg:8502, taken at cg:8517 and cg:8537). That is by design,
not a finding. hex, base64, `equal_constant_time` and `sys_getrandom` run on x86-64 through the translator.

Shared routines cited below: `path_pointer_a/b` (rt:5377: box, length >= 1, last byte 0, else -1), `span_pointer`
(rt:5394: box, count <=u len, at <=u len - count), `record_room` (rt:5413: `branch_unless_writable` rt:5206, len >=u
size, `forget_text_kind`), `span_room` (rt:5429), `room_to_fill` (rt:5357), `record_argument_in` (cg:6453: box,
len >=u size; read-only records), `sized_text_argument` (cg:6443: box, pass `byte_len`), `answer_refused` (cg:6519,
-22).

| name | native template (file:line) + tests | wasm template (file:line) + tests | operand values reaching memory untested | verdict |
|---|---|---|---|---|
| base64_decode | cg:7595 -> `crypto_kernel_code` cg:8409 (text boxed into box_b cg:8416, entry cg:8419) -> `base64_decode_entry` rt:5571 (end <=u len(text), end % 4 != 1, out writable and len >= 3*end >> 2) -> kernel rt:8459. Fixtures `kernel_text_base64_decode_{mod_one,past,negative,short}.zt` (cases BK:66-73) | no dispatch, build error wcg:2122 | none. The kernel writes at most floor(3*end/4) bytes: the 8-byte store of the word loop needs >= 16 chars left (rt:8482-8484), and a 1-char remainder is refused | now T per part 4 step 5 (rt:5571-5582) |
| base64_encode | cg:7595 -> cg:8409 (data boxed cg:8416) -> `base64_encode_entry` rt:5550 (url <=u 1, size from len(data), `appended_text` rt:5531 raises out's length before the kernel) -> kernel rt:8386, which re-reads len(data) at rt:8398. Fixtures `kernel_text_base64_{encode,url}_short.zt`, BK:203 | no dispatch, build error wcg:2122 | out and data the same object (see note 1) | still U (rt:5527 then rt:8398) |
| equal_constant_time | cg:7595 -> cg:8409: a boxed into box_a (cg:8414), b into box_b (cg:8416), no entry -> rt:8575: unequal lengths answer false before any read (rt:8585-8588), equal lengths read len bytes of each | no dispatch, build error wcg:2122 | none | now T per part 4 step 5 (rt:8585-8588; BK:280) |
| gcm_kernel_check | cg:7599 -> `gcm_kernel_code` cg:8536 (x86-64 abort cg:8537; a and b boxed through `gcm_inline_arguments` gcm_kernels.zt:143) -> `gcm_check_entry` rt:5675 (op <=u 5; key not inline, length 16 or 32; op 0: out writable >= 176/240; ops 1-4: a >= 16, ops 2-3 also b >= 16, out writable >= 16; op 5: out writable, len(a) <= len(out), len(b) <= len(out) - len(a)) -> `check_kernel` gcm_kernels.zt:688. Fixtures `kernel_gcm_check_{op,lengths_short,schedule_short}.zt` | no dispatch, build error wcg:2122 | none. The store counts of `check_key_op` (gcm_kernels.zt:731, 11 or 15 blocks) and `check_lengths` (gcm_kernels.zt:764) match the entry's sizes | now T per part 4 step 5 (rt:5675-5719) |
| gcm_kernel_open | cg:8536 (x86-64 abort; aad boxed) -> `gcm_entry` rt:5630, open: key 16/32 not inline, nonce not inline and >= 12, src not inline, src_at <=u len(src), 16 <= rest, len <=u rest - 16; dst writable, dst_at <=u len(dst), len <=u rest -> `aead_kernel` gcm_kernels.zt:323. Fixtures `kernel_gcm_open_{src_inline,src_short,dst_short}.zt`, `kernel_gcm_{src_at_negative,len_negative,nonce_short,key_*}.zt`, BK:254 | no dispatch, build error wcg:2122 | none. The kernel reads 12 nonce bytes (gcm_kernels.zt:415-416), aad by its own length word, the tag at src + src_at + len (gcm_kernels.zt:337) | now T per part 4 step 5 (rt:5630-5649) |
| gcm_kernel_seal | same; seal: aad and src boxed (gcm_kernels.zt:145-146), src_at/len inside src, dst_at <=u len(dst), len + 16 inside the rest of dst, dst writable. Fixtures `kernel_gcm_seal_{src_short,dst_short,dst_static}.zt`, `kernel_gcm_dst_at_{after,huge}.zt`, BK:254 | no dispatch, build error wcg:2122 | none. The tag is written at dst + dst_at + len (gcm_kernels.zt:337, 668) | now T per part 4 step 5 (rt:5630-5649) |
| hex_decode | cg:7595 -> cg:8409 (text boxed) -> `hex_decode_entry` rt:5543 (len(text) even, out writable >= len/2) -> rt:8297 | no dispatch, build error wcg:2122 | none. The pair loop reads 2 bytes per step (rt:8355-8366) and the length is even. Out and text the same object is in place (writes trail reads) | now T per part 4 step 5 (rt:5543-5548; fixtures `kernel_text_hex_decode_{odd,short}.zt`) |
| hex_encode | cg:7595 -> cg:8409 (data boxed) -> `hex_encode_entry` rt:5537 (size 2*len(data), `appended_text` raises out's length at rt:5527) -> kernel rt:8199, which re-reads len(data) at rt:8210. Fixtures `kernel_text_hex_encode_{short,static,inline}.zt`, BK:190 | no dispatch, build error wcg:2122 | out and data the same object (see note 1) | still U (rt:5527 then rt:8210) |
| md5_blocks | cg:7597 -> `hash_kernel_code` cg:8516 (x86-64 abort cg:8517; data boxed cg:8524; state size 16 in x14, shift 6 in x15) -> `hash_blocks_entry` rt:5584 (out writable >= S, state heap >= S rt:5600; count >= 1 signed; at <=u len(data); count <=u (len - at) >> shift) -> hash_kernels.zt:27 | `unreachable` wcg:1808-1809 | none. The body reads S bytes of state and writes S bytes of out (hash_kernels.zt:178, 219); the do-while loop (hash_kernels.zt:162-165) gets count >= 1 | now T per part 4 step 5 (rt:5584-5598; fixtures `kernel_hash_*.zt`, BK:245) |
| md5_final | cg:8516 -> `hash_final_entry` rt:5600 -> `final_entry` hash_kernels.zt:51: whole blocks from len(data) >> shift, skipped when 0 (`cbz` hash_kernels.zt:76), tail < block copied into a 2-block stack buffer | `unreachable` wcg:1808 | none. `total` is only stored as the bit length | now T per part 4 step 5 (rt:5600-5603) |
| sha1_blocks | as md5_blocks, S = 20 (cg:8512) | `unreachable` wcg:1808 | none (hash_kernels.zt:235-262: 16 + 4 bytes) | now T per part 4 step 5 (rt:5584) |
| sha1_final | as md5_final | `unreachable` wcg:1808 | none | now T per part 4 step 5 (rt:5600) |
| sha256_blocks | as md5_blocks, S = 32 | `unreachable` wcg:1808 | none | now T per part 4 step 5 (rt:5584) |
| sha256_final | as md5_final | `unreachable` wcg:1808 | none | now T per part 4 step 5 (rt:5600) |
| sha512_blocks | as md5_blocks, S = 64, shift 7 (cg:8527) | `unreachable` wcg:1808 | none (fixture `kernel_hash_sha512_shift.zt`) | now T per part 4 step 5 (rt:5584) |
| sha512_final | as md5_final, 128-byte block (hash_kernels.zt:52) | `unreachable` wcg:1808 | none | now T per part 4 step 5 (rt:5600) |
| sys_access | cg:7733 -> `fs_syscall_code` cg:7014 -> `path_syscall_code` cg:6739: `path_argument` x0, refusal -22. BA:134, BA:140 | wcg:1843-1844: `text_span` (data + 16, length word) to the host `env.access`, which runs the native primitive | none | T holds (cg:6741; part 4 step 2) |
| sys_close | cg:7872 -> `close_fd` cg:1838: threads `close_owned` (compiler/threads.zt:173; fd sign and < 65,536 tested by `branch_unless_owned_range` threads.zt:105 before the 8-byte table index), else a plain `close` | wcg:1928-1929 host `close` | none (an fd is a number to the kernel) | T holds (threads.zt:105-109) |
| sys_fchmod | cg:7812-7816, two numbers to `fchmod` | wcg:1887-1888 | none | T holds (cg:7812) |
| sys_fchmodat | cg:7735 -> `beneath_syscall_code` cg:6839: `path_argument` x1 (cg:6856); mode and flags are numbers | no dispatch, build error wcg:2122 | none | T holds (cg:6856; BA:134) |
| sys_fcntl | cg:7826 -> cg:7374 -> `task_syscall_code` cg:7042 -> `fcntl_command_test` cg:6509: F_SETFD..F_SETFL (2..4) or dup-above (1030 / 67), else -22. macOS goes through `_fcntl` with the value on the stack (rt:948-950) | no dispatch, build error wcg:2122 | none: all four commands take a number (part 4 step 3) | T holds (cg:6509-6517; BA:385) |
| sys_fcntl_path | cg:7743 -> `seatbelt_code` cg:6971: Linux -38 (cg:6972-6976); macOS `written_record_argument` 1,024 bytes (cg:6981, `record_room`), `F_GETPATH` | no dispatch, build error wcg:2122 | none | now T per part 4 step 4 (cg:6981; BA:474) |
| sys_file_lock | cg:7799 -> `file_offset_intrinsic_code` cg:5948 -> `file_lock_code` cg:6015: kind <=u 2, offset >= 0, length >= 0, `struct flock` in its own 32-byte stack frame | no dispatch, build error wcg:2122 | none | T holds (cg:6016-6019) |
| sys_fstat | cg:7799 -> cg:5948 -> `descriptor_stat_code` cg:6044: `branch_unless_buffer_holds` (cg:5843: not inline, len >= 256), then statx / `_fstat` writes into the buffer | no dispatch, build error wcg:2122 | a static or foreign-shared buffer of >= 256 bytes; the text kind is not cleared (see note 2) | should be U (cg:5843-5848, cg:6045-6046) |
| sys_fsync | cg:5948 -> `full_sync_code` cg:5998 (macOS `F_FULLFSYNC` with value 0, then fsync) | no dispatch, build error wcg:2122 | none | T holds (cg:5998) |
| sys_ftruncate | cg:5948: size >= 0 (cg:5958) | no dispatch, build error wcg:2122 | none | T holds (cg:5958) |
| sys_futimens | cg:7737 -> `link_syscall_code` cg:6779: `record_argument` 32 bytes (cg:6795), read only | no dispatch, build error wcg:2122 | none | T holds (cg:6795; part 4 step 3; BA:290) |
| sys_getdents | cg:7733 -> cg:7014 -> `getdents_code` cg:6724: `room_to_fill` (writable, room = capacity, kind cleared); macOS nbytes = room - 8 with basep in the last 8 bytes (cg:6728-6731); `filled_length` cg:6642 sets the length to the result | wcg:1849-1850 -> `fill_dents` wrt:1242 (writable, capacity to the host) | none | T holds (cg:6726; builders_syscalls.zt:76) |
| sys_getrandom | cg:7603 -> `getrandom_code` cg:8386: count <=u 256, then `span_room` (writable, count <=u len, at <=u len - count, kind cleared), -22 on refusal | no dispatch, build error wcg:2122 | none | now T per part 4 step 5 (cg:8391-8394; BK:265, BK:299) |
| sys_landlock_abi | cg:7741 -> `kernel_layer_code` cg:6948 (macOS -38), numbers only (cg:6916-6919) | no dispatch, build error wcg:2122 | none | T holds (cg:6916) |
| sys_landlock_add_rule | cg:6948 -> `landlock_rule_argument` cg:6933: kind in {1, 2} (cg:6934-6936), attr boxed, len >= 12 (path) or 16 (port) | no dispatch, build error wcg:2122 | none | T holds (cg:6933-6946; part 4 step 3; BA:313) |
| sys_landlock_create_ruleset | cg:6948: `sized_text_argument` (cg:6921): size = `byte_len` of the boxed attr | no dispatch, build error wcg:2122 | none | T holds (cg:6443-6447; part 4 step 3) |
| sys_landlock_restrict_self | cg:6948: fd plus flags 0 (cg:6926-6927) | no dispatch, build error wcg:2122 | none | T holds (cg:6926) |
| sys_lseek | cg:7639-7644, three numbers | wcg:1930-1931 constant `NO_SEEK` | none | T holds (cg:7639) |
| sys_mkdir | cg:6739 `path_argument` x0 | wcg:1843-1844 host `env.mkdir` | none | T holds (cg:6741; BA:134) |
| sys_mkdirat | cg:6839 `path_argument` x1 | no dispatch, build error wcg:2122 | none | T holds (cg:6856; BA:134) |
| sys_open | cg:7858 -> `open_path` rt:7764: inline boxed, length >=u 4,096 gives -EINVAL before the copy into `path_buf`, NUL written by the routine (rt:7771-7779) | wcg:1919-1921 host `env.open` (native `open_path`) | none | T holds (rt:7772-7774; part 4 step 1; BA:190) |
| sys_openat | cg:6839 `path_argument` x1, refusal before `fd_enter` (cg:6858-6860); macOS variadic mode on the stack (rt:952-954) | no dispatch, build error wcg:2122 | none | T holds (cg:6856; BA:134) |
| sys_openat2 | cg:7739 -> `openat2_code` cg:6995: macOS -38; `record_argument` 24 bytes (cg:7002), size 24 passed, `second_path_argument` x1 | no dispatch, build error wcg:2122 | none | T holds (cg:7002-7004; BA:146, BA:301) |
| sys_prctl | cg:6948 -> `kernel_layer_arguments` cg:6909: option == 38 only, args 2-4 zero | no dispatch, build error wcg:2122 | none | T holds (cg:6911-6912; BA:394) |
| sys_pread_more | cg:7609 -> `builder_code` cg:940 -> `read_more` rt:5721 (positioned): count >= 0, offset >= 0, writable, reads min(count, capacity - len) at data + len, kind cleared | no dispatch, build error wcg:2122 | none | T holds (rt:5742-5753; builders_syscalls.zt:62) |
| sys_pwrite | cg:5948 -> `positioned_write_code` cg:5980: box, at, count, offset >= 0, count <= len, at <= len - count | no dispatch, build error wcg:2122 | none | T holds (cg:5981-5990) |
| sys_read_more | cg:7609 -> cg:940 -> rt:5721 (not positioned) | wcg:1617 builder -> `read_more` wrt:1228 (count >= 0, writable, room) | none | T holds (rt:5742-5753; builders.zt:222, 231, 249) |
| sys_read_more_bytes | renamed to `sys_read_more` by `byte_buffer_twin` cg:7501-7503 at cg:4282 | renamed at wcg:1731-1733 (wcg:1096) | as sys_read_more | T holds (cg:7502) |
| sys_readlinkat | cg:6839: `room_to_fill` x2 (cg:6847), `path_argument` x1, `filled_length` (cg:6870-6871) | no dispatch, build error wcg:2122 | none | T holds (cg:6847; builders_syscalls.zt:76; BA:134) |
| sys_renameat | cg:6839: `second_path_argument` x3 (cg:6849), `path_argument` x1 | no dispatch, build error wcg:2122 | none | T holds (cg:6849, 6857; BA:134, BA:172) |
| sys_rmdir | cg:6739 `path_argument` x0, AT_REMOVEDIR | wcg:1847-1848 host `env.rmdir` | none | T holds (cg:6741; BA:134) |
| sys_sandbox_init | cg:6971: Linux -38; macOS error slot through `written_record_argument` 8 (cg:6981), profile through `second_path_argument` (cg:6987) | no dispatch, build error wcg:2122 | none | T holds (cg:6981, 6987; BA:159, BA:486) |
| sys_seccomp_filter | cg:6948 -> `seccomp_filter_arguments` cg:6894: len % 8 == 0, len / 8 < 65,536 (cg:6896-6901), `sock_fprog` on the stack, popped at cg:6961 | no dispatch, build error wcg:2122 | none | T holds (cg:6896-6901; part 4 step 3; BA:327) |
| sys_stat_at | cg:6839 -> `stat_at_arguments` cg:6829: `written_record_argument` 256 (statx 256 B, macOS stat 144 B), `second_path_argument` x1 (cg:6854) | wcg:1845-1846 constant -38 | none | now T per part 4 steps 2 and 4 (cg:6830, cg:6854; BA:465) |
| sys_symlinkat | cg:6779: `second_path_argument` x2, `path_argument` x0 (cg:6785-6786) | no dispatch, build error wcg:2122 | none | T holds (cg:6785-6786; BA:134, BA:172) |
| sys_terminal | cg:7797 -> `terminal_intrinsic_code` cg:5822 -> `sys_terminal_code` cg:5850: request <=u 2, `branch_unless_buffer_holds` 80 or 8 bytes (cg:5854-5859), then ioctl get / set / window | no dispatch, build error wcg:2122 | a static or foreign-shared buffer; the text kind is not cleared (see note 2) | should be U (cg:5843-5848, cg:5859) |
| sys_unlink | cg:6739 `path_argument` x0 | wcg:1847-1848 host `env.unlink` | none | T holds (cg:6741; BA:134) |
| sys_unlinkat | cg:6839 `path_argument` x1 | no dispatch, build error wcg:2122 | none | T holds (cg:6856; BA:134) |
| sys_utimensat | cg:6839: `record_argument_in` 32 bytes into box_b (cg:6851), `path_argument` x1 | no dispatch, build error wcg:2122 | none | T holds (cg:6851; BA:290) |
| sys_write | cg:7860-7871: `span_argument` (cg:6473 -> `span_pointer` rt:5394), -22 before the call | wcg:1922-1927: count <=u len and at <=u len - count, else -22 without the host call | none | now T per part 4 step 3 (rt:5398-5403, wcg:1924; BA:260, builders.zt:475) |

#### Notes on rows that are not T

##### 1. `hex_encode`, `base64_encode`: out and data the same object (still U)

The appending entry raises the length of `out` before the kernel runs: `appended_room` stores old length + size at
rt:5527, with size computed from `len(data)` at rt:5538-5539 (hex) or rt:5556-5568 (base64). The kernel then loads the
length of `data` again: `ldr end, [src, 8]` at rt:8210 (hex) and rt:8398 (base64), and writes 2 bytes (hex) or 4/3
bytes (base64) per byte read, starting at the old end of `out`. When `out` and `data` are one object of length L, the
entry tests capacity >= 3L (hex), then the kernel reads 3L bytes and writes 6L bytes from offset L. That reaches 7L,
while capacity may be as small as 3L, so it writes up to 4L bytes past the block on the heap. Base64 behaves the same
way, with L + 4*ceil(L/3) read. The case is possible in final IR: `erase_bytes` turns `to_bytes(x)` into an alias of
`x` (compiler/bytes.zt:104), so `hex_encode(out, to_bytes(out))` passes one value twice. V1.13 only types the
operands, and safe-ir-rules has no rule that operands are distinct (no "alias" rule in docs/notes/safe-ir-rules.md).
No fixture tries an alias (BK:47-75). User source cannot reach it: the names are std.native only, and every std
caller passes a fresh `str_with_room` as `out` (lib/std/crypto.zt:43-44, 63-65, 73-75; lib/std/tls_x25519.zt:124-125;
lib/std/tls_cipher.zt:1364-1365). Inlining moves those bodies into user functions but keeps the fresh `out`. The
offset kernels in this slice (hex_decode, base64_decode, hash, gcm seal/open/check) change no length word before the
kernel reads, so an alias there only gives wrong bytes inside the objects.

##### 2. `sys_fstat`, `sys_terminal`: no writable test (should be U)

Both write a whole record into `buffer` (statx 256 B or macOS stat; termios up to 72 B or winsize 8 B). They test it
only with `branch_unless_buffer_holds` (cg:5843-5848): the INLINE bit and the length word. They do not test
STATIC_BIT or the SHARED owner, as `branch_unless_writable` (rt:5206) does, and they do not clear the text kind, as
`record_room` (rt:5413) does. Static texts are interned objects in the data image (`str_const` cg:1630, `static_str`
rt:639), mapped read-write (compiler/elf.zt:112 PF_R + PF_W; compiler/macho.zt:270-277 PROT_READ_WRITE). So a
literal of >= 256 bytes (fstat), or >= 80 / 8 bytes (terminal get / window), passes the test, and the kernel rewrites
that literal for every use of it. A SHARED text owned by another task is written without the owner test. In both
cases the ASCII or WIDE kind bit stays set over binary bytes. The writes stay inside the object's length; what they
break is the static and shared rule, plus §5.1's text kind. Part 4's plan listed both as "dropped as total already",
yet its group C notes name this exact form as missing the writable test (docs/notes/memory-safety.md, group C,
"`branch_unless_buffer_holds` ..., tests heap and size but not writable"), and open point 2 (approved) asks for the
writable test on every primitive that writes a whole buffer per call. The native-audit rows say "on the heap", which
the code does not test (docs/notes/native-audit.md:68, :74). User source cannot reach either: the names are
std.native only, and the runtime callers pass `zeroed_str` of the right size (lib/runtime.zt:10235, 10241, 10296,
10761, 10800).

#### Checked and not findings

- Aliasing in the offset kernels (out == state or out == data for hash, src == dst for GCM, out == text for the
  decoders): every read and write stays inside the objects; only the result can be wrong.
- The fd table: `note_fd` and `close_owned` index `owned_fds` (65,536 words of 8 bytes, rt:118-119, rt:1519) only after
  `branch_unless_owned_range` (threads.zt:105-109).
- Variadic libc calls on macOS (`_openat` mode, `_fcntl` value) put the third or fourth argument on the stack
  (rt:948-954).
- Shims save x1-x17 around libc calls (rt:766-771), so the fsync fallback keeps the fd it saved in x9 (cg:6003-6011).

Not done: I did not re-audit the GCM batch arithmetic or the inner hash rounds against the entry sizes beyond the
pointer setup and the loop bounds cited. I did not look at the gcm `_append` forms (outside this slice); they share
the raise-before-kernel shape of note 1 (rt:5531, gcm_append_entry).

### Class T review, slice d2-native-misc

Tree: main at 923f14ac. Read only; nothing built, run or probed. Paths below
are relative to that tree. "cg" = compiler/codegen.zt, "wcg" = compiler/wasm_codegen.zt, "rt" = compiler/rt.zt.

| name | native template (file:line) + tests | wasm template (file:line) + tests | operand values reaching memory untested | verdict |
|---|---|---|---|---|
| archive_dir | not a template of its own. `fs_env_routine` (compiler/ir.zt:211-213, 246-253) renames it to `runtime_into(.., "archive_dir_result", vals(args))` at cg:7731-7732. Under a policy, `runtime_routine_label` swaps in `checked_archive_dir` (cg:3245-3247, 3391-3398; ir.zt:231-232). Operand order matches lib/runtime.zt:9261 and 9283. | wcg:1841-1842 `call_runtime(fs_env_routine(name), args)` (no policy swap) | none in the template. The body uses `status_at` (lib/runtime.zt:9177), which calls `sys_stat_at` (U:R2, lib/runtime.zt:7780) | T holds: call to runtime.archive_dir_result, body checked as IR (cg:7731-7732; memory-safety.md:1300-1302 "Zontan functions behind the name") |
| archive_file | as archive_dir: cg:7731-7732, then `archive_file_result` / `checked_archive_file` (lib/runtime.zt:9269, 9291). Same order | wcg:1841-1842 | none. Body: `sys_stat_at` through `kind_at`/`status_at` (lib/runtime.zt:9177, 7780) | T holds: call to runtime.archive_file_result (cg:7731-7732) |
| archive_file_done | cg:7731-7732, then `archive_file_done_result` (lib/runtime.zt:9019-9024). No policy wrapper. Same order | wcg:1841-1842. The body's `sys_futimens` has no wasm template, so a wasm build that reaches it stops at wcg:2117-2121 (build error, not memory) | none. Body uses no U builtin | T holds: call to runtime.archive_file_done_result (cg:7731-7732) |
| archive_link | cg:7731-7732, then `archive_link_result` / `checked_archive_link` (lib/runtime.zt:9265, 9287). Same order | wcg:1841-1842 | none. Body: `sys_stat_at` through `cleared_for_entry`, `kind_at` (lib/runtime.zt:9181, 9177) | T holds: call to runtime.archive_link_result (cg:7731-7732) |
| archive_open | cg:7731-7732, then `archive_open_result` / `checked_archive_open` (lib/runtime.zt:8974, 8986) | wcg:1841-1842 (`sys_openat` in the body has no wasm template: build error at wcg:2117-2121) | none. Body uses no U builtin | T holds: call to runtime.archive_open_result (cg:7731-7732) |
| archive_read | cg:7731-7732, then `archive_read_result(fd, at, count) -> Result[Str, Str]` (lib/runtime.zt:8995-9013). Bytes erasure gives the declared `Result[Bytes, Str]` | wcg:1841-1842 | none. Body uses `str_with_room` (T), `sys_read_more` (T), `sys_lseek` (T) | T holds: call to runtime.archive_read_result (cg:7731-7732) |
| archive_root | cg:7731-7732, then `archive_root_result` / `checked_archive_root` (lib/runtime.zt:9041, 9046) | wcg:1841-1842 | none. Body uses no U builtin | T holds: call to runtime.archive_root_result (cg:7731-7732) |
| archive_same_file | cg:7731-7732, then `archive_same_file_result` (lib/runtime.zt:9026-9034) | wcg:1841-1842 | none. Body: `status_at` (lib/runtime.zt:9030-9031), which calls `sys_stat_at` (U:R2) | T holds: call to runtime.archive_same_file_result (cg:7731-7732) |
| archive_write | cg:7731-7732, then `archive_write_result(fd, data: Str)` (lib/runtime.zt:9015-9017) | wcg:1841-1842 | none. Body: `write_fully` (lib/runtime.zt:3184-3195), which calls `sys_write` (U:R2, lib/runtime.zt:3188) | T holds: call to runtime.archive_write_result (cg:7731-7732) |
| arg_count | cg:7850-7855: loads argc through `argv_base` (rt:1520; set at rt:8665-8675), result argc - 1 | wcg:1908-1909: host import `arg_count` (compiler/wasm_rt.zt:35); host lib/wasm_host.zt:121-123, web lib/web_host.js:305 | none (no operand) | T holds (cg:7850-7855) |
| arg_text | cg:7856-7857 calls `rt.arg_text` (rt:7721-7760). The slot i + 1 is compared unsigned with argc (rt:7733-7735). Below argc it reads argv[i + 1] (rt:7736-7737). Otherwise it walks envp, and the NULL test comes before the counter test (rt:7743-7745), so the walk never passes envp's NULL. Tests: tests/builders/std/builders_arguments.zt:198-210 (-1, argc, past the environment, 10^6, -2, MAX_INT, MIN_INT) and 213-217; mutant `arg_text_signed` in tools/mutants/memsafe_step1.jsonl:19 | wcg:1910-1918: `ARG_LEN(i)`, alloc of len + 16, `ARG_COPY(i, obj + 16)`. The host (lib/wasm_host.zt:125-132) uses native `arg_text` and `wasm_put`, which is span-tested since step 1. web_host.js:306-307 answers 0 and copies nothing | none left. The read stays inside the kernel's argv/NULL/envp/NULL vector for every i | now T per part 4 step 1 (rt:7733-7745; tests/builders/std/builders_arguments.zt:198-210; native-audit.md:85; memory-safety.md:1589-1592) |
| crypto_kernels | cg:7601-7602, then `kernel_bits_code` (cg:8562-8608). x86-64 answers 0, macOS a constant. Linux walks argc, argv, envp up to its NULL, then auxv pairs up to AT_NULL (cg:8582-8600) and caches the result in `system_scratch` | wcg:1806-1807 constant 0 | none (no operand) | T holds (cg:8562-8608) |
| disown_fd | cg:7635-7636, then `disown_fd_code` (cg:7428-7438): a negative fd (`tbnz` 63) and fd >=u 65,536 skip the store. Otherwise it stores 0 at `owned_fds + 8 * fd`, inside the table of `OWNED_FD_LIMIT * OWNED_FD_BYTES` (rt:118-119, 1519) | none: `net_builtins` (wcg:1726-1727) answers Err("std.net") at wcg:1881-1882 (build error) | none | T holds (cg:7430-7435) |
| gcm_kernel_open_append | `is_gcm_kernel` (compiler/gcm_kernels.zt:127-137) goes to `gcm_kernel_code` (cg:7599-7600, 8536-8560). x86-64: `missing_kernel_abort` (cg:8537-8539, 8502-8506). The aad is boxed when inline (gcm_kernels.zt:143-152). The entry is `gcm_open_append_entry` (cg:8380-8384, 8403-8407; rt:5491-5492), that is `gcm_append_entry` (rt:5651-5670): key on the heap with length 16 or 32 (rt:5605-5614); nonce on the heap with length >= 12; src on the heap; `span_with_tag` (rt:5616-5628, unsigned, so a negative at or len is refused); dst writable (rt:5206-5214) with `len <=u capacity - length` (`appended_room`, rt:5519-5529). The entry sets x7 to the old length and raises the length word before the kernel runs. Added by part 4 step 5. Tests: tests/builders/std/builders_kernels.zt:143-148 (no room, inline src, short src), 222-243, 306; expected stderr tests/builders/expected/kernel_gcm_open_append_*.stderr; tools/mutants/memsafe_step5.jsonl | not in final IR: compiler/zontan.zt:1654-1655 refuses any `is_gcm_kernel` name before wasm generation | none | now T per part 4 step 5 (rt:5651-5670; docs/notes/native-audit/std-tls-crypto.md:49) |
| gcm_kernel_seal_append | as open_append. Entry `gcm_seal_append_entry` (rt:5651-5670 with seal): size = len + 16 against the room. aad and src are boxed when inline (gcm_kernels.zt:145-146). len is already bounded by src's length (rt:5664), so `len + 16` cannot wrap. Tests: tests/builders/std/builders_kernels.zt:137-142 (no room, static dst `READ_ONLY_TEXT`, len -1), 222-243; tests/builders/expected/kernel_gcm_seal_append_*.stderr | not in final IR: compiler/zontan.zt:1654-1655 | none | now T per part 4 step 5 (rt:5664-5667; std-tls-crypto.md:48) |
| key_wait | cg:7797-7798, then `terminal_intrinsic_code` (cg:5822-5840): -ENOSYS when the program has no terminal function (cg:5828-5829, `asm.terminal` cg:1527). Otherwise `rt.key_wait` (compiler/terminal.zt:211-333): millis < 0 means a NULL timeout (terminal.zt:195-209). It touches only its own 96-byte frame (pollfd, timespec, mask, kevents at fixed offsets) | none in wcg. It is reached only through the roots of `read_key`/`read_key_within` (compiler/zontan.zt:401-403), which wasm refuses at compiler/zontan.zt:1678-1679 | none: millis only becomes a timespec value | T holds (terminal.zt:195-209, 225-333; native-audit.md:70) |
| own_fd | cg:7631-7634, then `rt.note_fd` (compiler/threads.zt:112-123): 0 <= fd < 65,536 (threads.zt:106-110, `branch_unless_owned_range`) before the `owned_fds[fd]` store. The routine exists only in thread builds (cg:704-705); elsewhere the label is unbound and the build stops (compiler/arm64.zt:324-328), not memory | none: Err("std.net") at wcg:1881-1882 | none | T holds (threads.zt:106-120) |
| slot_full | cg:7725-7726, then `slot_code` (cg:3343-3352): one load from a fixed context word (per task, cg:3321-3324) or bss word (process-wide, cg:3325-3333). `slot_named` (cg:3293-3319) stops the build unless the name is a text constant naming an entry of compiler/slots.zt:12-28 | wcg:1748-1749, then `slot_code` (wcg:1691-1697) with a data word (wcg:1597-1607) | none: the name is a build-time constant | T holds (cg:3293-3352) |
| slot_get | cg:3353-3361: an Int slot is a plain load. Any other slot: an empty slot aborts ("slot `name` is empty", cg:3357-3358), then `inc_rc`. The type of the result is compared with the entry (compiler/slots.zt:94-105, `type_fits` 72-78) and with every other use in the binary (cg:3309-3315). Group A of stage 3 part 1 (memory-safety.md:280-295) | wcg:1698-1709: same tests (empty abort wcg:1702-1703) | none for operand values. Note 1 below: type identity is by shown name | T holds (cg:3309-3315, 3353-3361) |
| slot_put | cg:3367-3387: an Int slot overwrites. Any other slot: a full slot aborts ("is full", cg:3375-3378). A process-wide value is shared first (cg:3379-3381). Then `inc_rc` and the store into the fixed word | wcg:1710-1715 (full abort, `inc_rc`, store) | none. Note 1 | T holds (cg:3367-3387) |
| slot_take | cg:3362-3366: an empty slot aborts, then the word is cleared and its count moves to the result. `slot_take` of an Int or process-wide slot stops the build (compiler/slots.zt:100-102) | wcg:1700-1709 | none. Note 1 | T holds (cg:3362-3366; slots.zt:100-102) |
| stdin_chunks | cg:7542-7543, then `stdin_stream_code` (cg:6402-6416): writes only the task's own context record (`stdin_stream`, `stdin_state`, header STATIC_RC). The buffer comes from `stdin_buffer_code` (cg:6386-6400), a BUFFER_SIZE `zeroed_str` made once per task | none in wcg. compiler/zontan.zt:1650-1651 refuses `read_chunks_input`. Direct std use (lib/std/web.zt:1455) sits in the branch that lowering removes for hosted pages (compiler/lower.zt:1640) | none (no operand) | T holds (cg:6402-6416; docs/notes/native-audit/runtime-1953-3943.md:148-149) |
| stdin_lines | same template (cg:7542-7543, 6402-6416) | none in wcg. compiler/zontan.zt:1657-1658 refuses `read_lines_input`; otherwise as stdin_chunks | none | T holds (cg:6402-6416) |
| swap_item | cg:8185-8186, then `swap_item_code` (cg:8274-8290): inline items and Float are a build error (cg:8275-8277). `bounds_check` (cg:5172-5180) is unconditional, not fact-removable (unlike `poke`'s `checked_index`, cg:5151-5158), and refuses i <0 or >= length unsigned. Then a load and a store at `xs + 16 + 8i` (cg:8286-8287) | wcg:2106-2116: inline items are a build error; `bounds` (wcg:1384-1387) unconditional; load and store | a static `xs` (header STATIC_BIT) of length >= 1: nothing tests writability before the store at cg:8287 / wcg:2116. Native source of such a list: `task_slots()` (cg:7367-7373), a STATIC header laid over the task table `rt.tasks` | should be U (cg:8278-8287: bounds only, no `branch_unless_writable` (rt:5206-5214) as the writing kernels have; finding F5 of safe-ir-rules.md:940-941 confirmed by reading) |
| terminal_hold | cg:5835-5836, then `rt.terminal_hold` (terminal.zt:134-187); -ENOSYS without a terminal function (cg:5828-5829). The signal value reaches only `sigaction` and a shift `1 << (signo mod 64)` (terminal.zt:98-101) ORed into the fixed bss words `signal_claimed`/`signal_installed`. Those words exist whenever the routine does (rt:1539-1540; `asm.signals` includes `asm.terminal`, cg:1528). Kernel writes go into its own 64-byte frame (terminal.zt:103-126) | none in wcg; roots refused at compiler/zontan.zt:1678-1679 | none reaching memory. An invalid signo leaves frame word 0 stale (read at terminal.zt:153): a wrong answer, inside its own frame | T holds (terminal.zt:134-187; native-audit.md:70) |
| terminal_keep | cg:5830-5831, then `terminal_keep_code` (cg:5875-5898): inline is refused, then length >= 80 (cg:5843-5847, the length word at +8, which holds no flag bits: those are in the header, rt:35-39), else -EINVAL. Copies 80 bytes into `terminal_saved` (rt:1541) once (armed word) | none in wcg; reached through `raw_mode_result` (compiler/zontan.zt:400), refused for wasm at compiler/zontan.zt:1678-1679 | none | T holds (cg:5878-5884; native-audit.md:69; probe docs/notes/native-audit/probes/terminal_bounds.sh:39-43) |
| terminal_restore | cg:5832-5834, then `rt.terminal_restore` (terminal.zt:60-81): an `ioctl` set from the fixed bss copy when armed | none in wcg (as terminal_keep) | none (no operand) | T holds (terminal.zt:60-81) |
| test_manifest | cg:7840-7843: address of a static text made by `test_manifest_text` (compiler/ir.zt:194-196) | wcg:1894-1895: `str_const` of the same text | none (no operand; the result is static, and writers test STATIC_BIT, rt:5210) | T holds (cg:7840-7843) |

#### Rows that are not `T holds` / `not in final IR`

**swap_item: should be U.** Operand: `xs` a static list of length >= 1. `bounds_check` (cg:5172-5180) passes, because
it reads the length from the header and a static list has one (`task_slots` writes length `TASK_SLOT_WORDS` at
cg:7371-7372). Then `str_idx(11, 9, 10)` (cg:8287) writes item i of `xs`. On native that is a word of the task table
`rt.tasks`, a runtime table: its count and record pairs, which `fd_borrowed` (compiler/threads.zt:143-165) and the
task routines walk. So a pointer or count of the task table is replaced by any Int. Wasm (wcg:2106-2116) has no
writability test either. There `task_slots` has no template (it falls to wcg:2117-2121), and a non-escaping constant
list is the only other static list (compiler/ir.zt:454-479 drops a constant list from the static set as soon as it is
an operand of any op but `OIndex`, `len`, `ODup` or `ODrop`), so no static non-empty list was found that can reach
it there. Who can reach it: std only, through `import std.native` (§13 import rule). Today's callers pass lists from
`slot_take`/`slot_get` or a fresh `[]` + push: lib/std/tls.zt:45, 53, 61 and lib/runtime.zt:6640, 6653, 6666, 9930.
The only reader of `task_slots` is lib/runtime.zt:5836, a read. Not probed, per the brief. The index part is total:
the test is unconditional, so no fact removes it, which is why this is U (one untested fact: writability) rather than
C.

#### Notes (rows kept `T holds`)

1. slot_*: the type test compares shown names. `show` prints an ADT by its bare name (compiler/types.zt:546-547).
   ADT names are the bare identifier (compiler/declare.zt:114-116), and duplicates are refused only within one module
   (compiler/declare.zt:65). So two different ADTs of one name pass `type_fits` (compiler/slots.zt:72-78) and the
   per-binary test (cg:3309-3315). Today no slot is used at two such types: `desktop_session` holds std.desktop_session's
   `Session` and `tls_sessions` std.tls_client's. The one slot with user type arguments, `web_page` (`Hosted[_, _]`,
   lib/std/web.zt:1533-1539), is put once and taken only by closures made in the same `start_hosted[S, M]` instance
   (lib/std/web.zt:1541-1584). A second put aborts "is full" (cg:3375-3378). No hole was found, but the build-time type
   identity is a name, not a type.
2. Inherited per-task slots (`tls_roots_state`, `tls_roots_store`) are copied word for word on spawn
   (compiler/threads.zt:470-476). The Str store is shared and counted for the child by `share_kept_store` /
   `keep_store_for_child` (compiler/threads.zt:512-533, 641, 674), as memory-safety.md:272-278 records.
3. archive_*: memory-safety.md:1300-1302 dropped them from part 4 as "Zontan functions behind the name". The rows do
   reach both generators as `OBuiltin` (cg:7731, wcg:1841), as calls into lib/runtime.zt. The U builtins those bodies
   use are named per row above (`sys_write`, `sys_stat_at`, both U:R2 in the table, made checked by part 4 steps 3
   and 4 per native-audit.md:251-254).

### Class T review, slice e: std io, fs, env, time, rand (70 rows)

Repo main at 923f14ac. Read-only; nothing built or run.

Short names used for paths: cg = compiler/codegen.zt, wcg = compiler/wasm_codegen.zt, wrt = compiler/wasm_rt.zt,
rtz = compiler/rt.zt, run = lib/runtime.zt, zt = compiler/zontan.zt, low = compiler/lower.zt, ir = compiler/ir.zt,
body = compiler/body.zt, host = lib/wasm_host.zt.

Facts shared by many rows:

- **R (runtime call).** `runtime_into` (cg:3400) and `call_runtime` (cg:3239, wcg:800) pass the operands in order to a
  lib/runtime.zt function whose parameter list I checked against the declaration (Bytes is erased to Str). Per §2
  (P2, P4) that body is checked as IR. With a run policy, native user code calls `checked_<fn>` instead
  (cg:3245 `runtime_routine_label`, cg:3392, ir:218-244). Its parameter lists are the same (run:8627-9384,
  10688, 10750). Wasm never uses the policy form (zt:1681 `runtime_for(program, false, false, false)`). The class U
  builtins those bodies reach are listed per row. I found them with a call-closure scan of run, not by an audit.
- **O (opaque operand).** `File`, `Lines` and `Chunks` cannot be built outside internal code (body:1625,
  program.zt:120-122), and their fields cannot be read or assigned (body:1825-1831). Every one comes from the runtime:
  `stream_opened` uses `new_list(STREAM_STATE_WORDS = 5)` (run:2540, run:44), and `create_file_result` and
  `open_file_result` make the File. Stdin uses the 5-word context state (rtz:1501).
- **W (never reaches wasm).** `wasm_binary` refuses these names before code generation: zt:1650 (Chunks), zt:1657
  (streams, zt:1592), zt:1660 (`open`, `sync_dir`, `file_size`, `file_sync`, `file_*` offsets; zt:1604), zt:1663
  (`create`, `file_write`, `file_write_bytes`, `file_close`, `append_file`; zt:1608), zt:1666 (stat/lstat/rename),
  zt:1669 (set_mode/set_modified/symlink/read_link), zt:1678 (terminal). Net names are refused at wcg:1881
  (`net_builtins` wcg:1720-1728). Any other name without a template falls to the `Err` at wcg:2122.
- **Renames.** low:1328-1342 `builtin_version`. With no operands, `read_lines`, `read_all` and `read_chunks` become
  `*_input`. With a File first operand, the names in `file_function_names` (low:1340) become `file_*`. With a Child
  first operand, `write` becomes `child_write`. `close` and `set_timeout` on a UdpSocket get the `udp_` prefix.
  `read_bytes` and `write_bytes` on any other ADT (Conn) get the `net_` prefix. A Str first operand keeps the name.
- Wasm has no inline strings (docs/notes/native-audit.md:19). On native, Str/Bytes operands that may be inline are
  boxed by `box_inline` (rtz:1112-1124) into the per-context `box_a` before their length and data are read.

| name | native template (file:line) + tests | wasm template (file:line) + tests | operand values reaching memory untested | verdict |
|---|---|---|---|---|
| append_file | cg:7721 `file_runtime` (cg:5720) -> run:3229 `append_file_result(path, text)` (R). U reached: sys_write (U:R2, write_fully), sys_stat_at (U:R2, status_at) | none: W zt:1663 | none | T holds (cg:7721) |
| args | cg:7713 -> run:2191 `args_list()` (R). U: arg_text (U:R3) | wcg:1832 -> same run:2191. U: arg_text (U:R3, wasm template wcg:1909-1918) | none in this row (arg_text is its own R3 row) | T holds (cg:7713, wcg:1832) |
| close | File form becomes `file_close` and UdpSocket form becomes `udp_close` (low:1332, 1335). The Conn form keeps the name: cg:7828-7833 `net_runtime` (cg:5733) -> run:4729 `close_connection(conn)`, result ZR. U: sys_setsockopt (U:R2, set_option) | none: wcg:1881 Err("std.net") | none | T holds (cg:7828) |
| create | cg:7721 (cg:5719) -> run:3240 `create_file_result(path)` (R). U: sys_stat_at | none: W zt:1663 | none | T holds (cg:7721) |
| eprint | cg:7698-7701 -> rtz:7617-7630 `eprint`: flush, then `write_str` (rtz:7465-7471: box_inline, length from [s+8], data at s+16) and the `write` loop (rtz:7425) | wcg:1813-1818: RFlush, then RWriteStr (wrt:1793-1797) passes s+16 and [s+8] to host write | none: reads only the Str's own length and bytes | T holds (rtz:7617) |
| exists | `-`: fs_env_routine (ir:207 -> `path_exists`). cg:7731 -> run:2835 (R). U: sys_stat_at | wcg:1841 -> run:2835. U: sys_stat_at; ascii_char (U:R4, c_path run:2830) | none | T holds (cg:7731, wcg:1841) |
| exit | cg:7702-7712: `cmp x0, 255; b.hi` goes to the exit_code_error stub (negative codes are unsigned-high, so they abort too). A test build takes the exit_in_test stub; otherwise `bl rt.exit` (rtz:7695) | wcg:1819-1831: abort_if code >u 255 (wcg:27), then host EXIT | none: the test is unconditional | T holds (cg:7704) |
| file_close | made by low:1332. cg:7721 (cg:5720) -> run:3365 `file_close_result(file)` (R, O). U: sys_write | none: W zt:1663 | none | T holds (cg:7721) |
| file_read_at | made by low:1332. cg:7723 -> cg:5909-5913: abort_on_problem `read_at_problem(offset, count)` (run:10818 aborts on offset < 0 or count < 0), then run:10823 `file_read_at_result(file, offset, count)` (R, O). The body caps `wanted` at count and at size - offset (run:10807), fills `str_with_room(wanted)` through sys_pread_more. U: sys_write (flushed_first run:10777) | none: W zt:1660 | none in the template; negative offset/count abort first | T holds (cg:5910) |
| file_size | low:1332. cg:7721 (cg:5721) -> run:10862 (R, O). U: sys_write | none: W zt:1660 | none | T holds (cg:7721) |
| file_sync | low:1332. cg:7721 (cg:5721) -> run:10880 (R, O). U: sys_write | none: W zt:1660 | none | T holds (cg:7721) |
| file_truncate | low:1332. cg:5919-5923: `truncate_problem(size)` (run:10871), then run:10875 (R, O). sys_ftruncate also refuses negatives (cg:5957-5958) | none: W zt:1660 | none | T holds (cg:5920) |
| file_try_lock | low:1332 (both arities). cg:5925-5933: the 3-operand form runs `lock_problem(kind, offset, length)` (run:10892); the 1-operand form passes ArgImm 0, 0. Then run:10898 `file_lock_result(file, kind, offset, length)` (R, O). U: sys_write | none: W zt:1660 | none | T holds (cg:5929) |
| file_try_lock_shared | same as file_try_lock with SHARED_LOCK_KIND (cg:5925-5933 -> run:10898) | none: W zt:1660 | none | T holds (cg:5929) |
| file_unlock | cg:5925-5931 -> run:10910 `file_unlock_result(file, offset, length)` (R, O) | none: W zt:1660 | none | T holds (cg:5931) |
| file_write | low:1332. cg:7721 (cg:5719) -> run:3293 `file_write_result(file, text)` (R, O). U: sys_write | none: W zt:1663 | none | T holds (cg:7721) |
| file_write_at | low:1332. cg:5914-5918: `write_at_problem(offset)` (run:10844), then run:10848 `file_write_at_result(file, offset, data)` (R, O). sys_pwrite tests negative values and the span (cg:5980-5990) | none: W zt:1660 | none | T holds (cg:5915) |
| file_write_bytes | low:1332. cg:7721 (cg:5719) -> run:3293 `file_write_result(file, text: Str)`; Bytes erased to Str (R, O) | none: W zt:1663 | none | T holds (cg:7721) |
| getenv | `-`: ir:214 -> `getenv_result`. cg:7731 -> run:3154 (R); policy form checked_getenv run:9384. U: arg_text (U:R3) | wcg:1841 -> run:3154. U: arg_text (U:R3) | none | T holds (cg:7731, wcg:1841) |
| is_dir | `-`: ir:207 -> run:2839 `path_is_dir`. cg:7731 (R). U: sys_stat_at | wcg:1841. U: sys_stat_at, ascii_char (U:R4) | none | T holds (cg:7731) |
| list_dir | `-`: ir:207 -> run:3141 `list_dir_result`. cg:7731 (R). U: sys_stat_at | wcg:1841. U: sys_stat_at, ascii_char (U:R4); getdents through wcg:1849 RFillDents (row sys_getdents) | none | T holds (cg:7731) |
| lstat | `-`: ir:209 -> run:2922. cg:7731 (R). U: sys_stat_at (info_at) | none: W zt:1666 | none | T holds (cg:7731) |
| make_dir | `-`: ir:208 -> run:3098. cg:7731 (R). U: sys_stat_at | wcg:1841. U: sys_stat_at, ascii_char (U:R4) | none | T holds (cg:7731) |
| monotonic_nanos | cg:7763 -> cg:8362-8372 `clock_code`: clock_gettime writes 16 bytes into system_scratch+0 (cg:91) of a 40-byte block (rtz:250, rtz:1505). No operands | wcg:1862: host CLOCK, i64 result | none | T holds (cg:8364) |
| next_chunk | made by low:1957/1930 for `for c in chunks`. cg:7546-7548 -> run:2641 `stream_next_chunk(s)` (R). Then abort_on_failed_stream (cg:8656-8662) loads the state list (field 0) and reads word 3 (cg:49) without a length test. O guarantees 5 words (run:2540, run:2557, run:8660, rtz:1501) | none: W zt:1650 | none: word 3 < 5 holds for every Chunks the frontend lets exist (body:1625, 1825) | T holds (cg:8660; length by construction, O) |
| next_line | made by low:1954/1930. cg:7577-7579 -> run:2602 `stream_next_line(s)` (R), then the same inline word-3 read (cg:8660) | none: W zt:1657 | none (as next_chunk) | T holds (cg:8660; O) |
| now_nanos | cg:7761 -> cg:8362 clock_code(CLOCK_REALTIME) | wcg:1860 host CLOCK | none | T holds (cg:8364) |
| open | cg:7721 (cg:5720) -> run:10667 `open_file_result(path)` (R); policy form run:10688. U: sys_stat_at | none: W zt:1660 | none | T holds (cg:7721) |
| print | cg:7520-7523 -> rtz:7602-7615: box_inline, length [s+8], data s+16, then `out` (rtz:7473-7516: copies into out_buf only when it fits after a flush, otherwise writes directly) and a 1-byte newline | wcg:1745-1747 -> wrt:1538-1544 -> `out` wrt:1525-1536 (memory_copy into OUT_BUF only when OUT_LEN + len <= BUFFER; len >= BUFFER goes straight to host write) | none | T holds (rtz:7606) |
| print_bytes | cg:7549-7555 inline: box_inline, x1 = [d+8], x0 = d+16, `bl rt.out` | wcg:1810-1812: ROut(d+16, [d+8]) | none | T holds (cg:7551) |
| random_float | cg:7809-7811 -> run:3681 `random_float_value()` (R), float result | wcg:1877 -> run:3681 | none | T holds (cg:7810) |
| random_int | cg:7777-7779: `random_int_problem(low, high)` (run:3657), then run:3664 (R) | wcg:1874-1876: same pair | none | T holds (cg:7778) |
| raw_mode | cg:7786 -> run:10226 `raw_mode_result(on)` (R). The sys_terminal and terminal_keep templates test the buffer size (cg:5843-5890) | none: W zt:1678 | none | T holds (cg:7786) |
| read_all | the () form becomes `read_all_input` (low:1330). The Conn form keeps the name: cg:7828 `net_runtime` (cg:5734) -> run:4678 `net_read_all_result(conn)` (R) | none: wcg:1881 | none | T holds (cg:7828) |
| read_all_input | made by low:1330. cg:7575-7576 -> run:2812 `read_all_input()` (R) | none: W zt:1657 | none | T holds (cg:7576) |
| read_at | always renamed: its only declaration takes File first (lib/std/fs.zt:38), so low:1332 + low:1341 turn it into `file_read_at` | none | n/a | not in final IR (low:1332) |
| read_bytes | the Str form keeps the name (low:1331); the Conn form becomes `net_read_bytes` (low:1336). `-`: ir:207 -> run:2498 `read_bytes_result(path) -> Result[Str]` (Bytes erased). cg:7731 (R); policy form run:8637. U: sys_stat_at | wcg:1841 -> run:2498. U: sys_stat_at, ascii_char (U:R4) | none | T holds (cg:7731) |
| read_chunks | the () form becomes `read_chunks_input` (low:1330). Path form: cg:7544 -> run:2557 `read_chunks_file(path)` (R). U: sys_stat_at | none: W zt:1650 | none | T holds (cg:7545) |
| read_chunks_input | made by low:1330. cg:7542 -> cg:6402-6417 `stdin_stream_code`: writes header + 3 fields into the 32-byte stdin_stream block and header + length 5 into the 16+8*5-byte stdin_state block (rtz:1500-1502). The buffer is made once by `zeroed_str(BUFFER_SIZE)` (cg:6386-6400). No operands | none: W zt:1650 | none | T holds (cg:6404) |
| read_executable | `-`: ir:207 -> run:2502. cg:7731 (R). U: sys_stat_at | wcg:1841. U: sys_stat_at, ascii_char (U:R4) | none | T holds (cg:7731) |
| read_file | cg:7715 -> run:2486 `read_file_result(path)` (R). U: sys_stat_at | wcg:1834 -> run:2486. U: sys_stat_at, ascii_char (U:R4) | none | T holds (cg:7715, wcg:1834) |
| read_key | cg:7788-7790: `bl rt.flush`, then run:10309 `read_key_value()`. The result is a run `KeyRead` (run:10188-10210), which has the variants of io `Key` (lib/std/io.zt:11-33) in the same order with the same payloads; `Unknown(Str)` stands for `Unknown(Bytes)` (erased) | none: W zt:1678 | none (the layout pun matches today; no test keeps KeyRead in step with Key) | T holds (cg:7789) |
| read_key_within | cg:7791-7794: `read_key_within_problem(millis)` (run:10305), flush, run:10316 -> Option[KeyRead] (same pun) | none: W zt:1678 | none | T holds (cg:7792) |
| read_line | cg:7538 -> run:2808 `read_input_line()` (R) | wcg:1754-1756 -> wrt:1546-1584: host READ(IN_BUF, BUFFER) at wrt:1565. Its count becomes IN_END (wrt:1566) without a test against BUFFER; it relies on the host returning <= cap, which the engine host does (host:104-111, `sys_read_more(0, buffer, cap)`) | none from operands (there are none); host count trusted | T holds (wrt:1565; host:105) |
| read_lines | the () form becomes `read_lines_input` (low:1330). Path form: cg:7540 -> run:2552 `read_lines_file(path)` (R). U: sys_stat_at | none: W zt:1657 | none | T holds (cg:7541) |
| read_lines_input | made by low:1330. cg:7542 -> cg:6402-6417 (as read_chunks_input) | none: W zt:1657 | none | T holds (cg:6404) |
| read_link | `-`: ir:210 -> run:3038. cg:7731 (R). U: sys_stat_at | none: W zt:1669 | none | T holds (cg:7731) |
| remove_dir | `-`: ir:208 -> run:2867. cg:7731 (R). U: none on native | wcg:1841. U: ascii_char (U:R4) | none | T holds (cg:7731) |
| remove_file | `-`: ir:208 -> run:2856. cg:7731 (R). U: sys_stat_at | wcg:1841. U: sys_stat_at, ascii_char (U:R4) | none | T holds (cg:7731) |
| rename | `-`: ir:209 -> run:2946 `rename_result(from, to)`. cg:7731 (R); policy form run:9372. U: sys_stat_at | none: W zt:1666 | none | T holds (cg:7731) |
| seed_random | cg:7770-7776: stores the operand at system_scratch+16 and 1 at +24 (cg:92-93; 40-byte block, rtz:250) | wcg:1872-1873: globals RANDOM_STATE and RANDOM_SEEDED | none | T holds (cg:7772) |
| set_mode | `-`: ir:210 -> run:2973 `set_mode_result(path, mode)`. cg:7731 (R) | none: W zt:1669 | none | T holds (cg:7731) |
| set_modified | `-`: ir:210 -> run:2997 `set_modified_result(path, nanos)`. cg:7731 (R) | none: W zt:1669 | none | T holds (cg:7731) |
| size | always renamed to `file_size` (lib/std/fs.zt:40 is its only declaration; low:1332, low:1341) | none | n/a | not in final IR (low:1332) |
| sleep_millis | cg:7765-7767 -> run:6418 `sleep_for_millis(millis)`, which returns at once for millis <= 0 (R). U: sys_poll (U:R2) | wcg:1864: host SLEEP(i64) -> host:330-332 -> native sleep_millis | none | T holds (cg:7766) |
| stat | `-`: ir:209 -> run:2918. cg:7731 (R). U: sys_stat_at (info_at) | none: W zt:1666 | none | T holds (cg:7731) |
| symlink | `-`: ir:210 -> run:3009 `symlink_result(target, path)`. cg:7731 (R) | none: W zt:1669 | none | T holds (cg:7731) |
| sync | always renamed to `file_sync` (lib/std/fs.zt:42; low:1332, low:1341) | none | n/a | not in final IR (low:1332) |
| sync_dir | cg:7721 (cg:5720) -> run:10739 (R); policy form run:10750. U: sys_stat_at | none: W zt:1660 | none | T holds (cg:7721) |
| target | cg:7750-7753: `str_const(target)` + adr_data (a static Str). No operands | wcg:1858-1859: str_const(WASM_TARGET) | none | T holds (cg:7751) |
| terminal_size | cg:7795-7796 -> run:10294 -> Option[TerminalSizeRead] (run:10212-10215: columns, rows), standing for io `TerminalSize` (lib/std/io.zt:35-38, same fields in the same order) | none: W zt:1678 | none (same pun note as read_key) | T holds (cg:7796) |
| truncate | always renamed to `file_truncate` (lib/std/fs.zt:41; low:1332, low:1341) | none | n/a | not in final IR (low:1332) |
| try_lock | always renamed to `file_try_lock`, both arities (lib/std/fs.zt:44-45; low:1332) | none | n/a | not in final IR (low:1332) |
| try_lock_shared | always renamed to `file_try_lock_shared` (lib/std/fs.zt:46-47; low:1332) | none | n/a | not in final IR (low:1332) |
| unlock | always renamed to `file_unlock` (lib/std/fs.zt:48-49; low:1332) | none | n/a | not in final IR (low:1332) |
| write | the File form becomes `file_write` (low:1332) and the Child form becomes `child_write` (low:1334). The Conn form keeps the name: cg:7828 (cg:5735) -> run:4699 `net_write_result(conn, text)` (R). U: sys_send (U:R2, conn_send) | none: wcg:1881 | none | T holds (cg:7828) |
| write_at | always renamed to `file_write_at` (lib/std/fs.zt:39; low:1332) | none | n/a | not in final IR (low:1332) |
| write_bytes | the Str-path form keeps the name; the File form becomes `file_write_bytes` (low:1332) and the Conn form `net_write_bytes` (low:1336). Native: cg:7719-7720 -> run:3211 `write_bytes_result(path, data: Str)` (R). U: sys_write, sys_stat_at | wcg:1838-1840: `abort_on_problem("byte_range_problem", [args[1]])` passes `data: Bytes` to run:2219 `byte_range_problem(bytes: List[Int])` before calling run:3211 | wasm: any Bytes of length n >= 1. The runtime reads n 8-byte words at d+16+8i from an object that holds n bytes | T holds after fix-wasm-write-bytes e2441619 (wasm branch calls write_bytes_result directly, fixture tests/native/bytes_write_round on the engine); native T holds (cg:7720) |
| write_executable | cg:7729-7730 -> cg:8664-8667: `byte_range_problem(bytes)` on a List[Int] (right type), then run:3215 `write_executable_result(path, bytes)` (R; `str_from_bytes(bytes, 0, bytes.len())` run:3226). U: sys_write, sys_stat_at | wcg:1838-1840: same pair; the operand is the List[Int], so the type is right | none | T holds (cg:8665, wcg:1839) |
| write_file | cg:7717-7718 -> run:3206 `write_file_result(path, text)` (R). U: sys_write, sys_stat_at | wcg:1836-1837 -> run:3206. U: sys_write, sys_stat_at, ascii_char (U:R4) | none | T holds (cg:7718, wcg:1836) |

#### Rows not `T holds` / `not in final IR`

##### write_bytes (wasm): a Bytes operand is read as List[Int] (was U; fixed by fix-wasm-write-bytes e2441619)

Fixed on branch fix-wasm-write-bytes, commit e2441619 (2026-12-13, verified Ubuntu .140; not merged): T holds after it.

On wasm, `write_bytes(path: Str, data: Bytes)` keeps its name (low:1331) and reaches wcg:1838-1840. That template
still runs `abort_on_problem(mut fg, "byte_range_problem", [args[1]], site)` (wcg:1839), which passes the Bytes
operand to run:2219 `byte_range_problem(bytes: List[Int])`. The wasm call (wcg:710-721, wcg:804-818) does not convert
the value. A Bytes value has the byte layout: length at +8, bytes from +16. wcg:1810-1811 and wcg:1788-1790 read it
that way. Inside `byte_range_problem`:

- `bytes.len()` loads the byte count at +8 (wcg:1963).
- `bytes[i]` is an OIndex on a list of one-word items, tested only against that count (wcg:1047-1057, `checked_index` wcg:1370;
  load at `item_address` = list + 8*i, plus 16; wrt:670-671).

So for i in [0, n) it reads words at d+16 .. d+16+8n, from an object that holds n bytes (plus capacity padding). That
is up to 7n bytes outside the object. It is a read only, inside linear memory, and it traps only past the end of
memory. The loop stops at the first word outside 0..255 (run:2223-2224) and aborts with
`"to_bytes: item i is <word>, outside the byte range"`. That message carries bytes from outside the object, including
heap memory that may be stale, to stderr. Any 2+ non-zero bytes give a spurious abort; all-zero data reads the full 8n
bytes.

The native side dropped this test when Bytes stage 2 changed the signature from List[Int] to Bytes (43ed304e:
`write_bytes_code` became `runtime_into(write_bytes_result)`, cg:7719-7720). The wasm branch kept it (52b39f7d,
`git blame` wcg:1839). No test catches it: golden skips every program that names `Bytes` or `b"` on wasm
(tests/golden.sh:317-318 `native_only`), and the engine skips bytes_files (tests/golden.sh:703).

User source reaches it: `import std.fs (write_bytes)` plus `write_bytes("f", data)` under `zontan build --target wasm`.
`wasm_binary` does not refuse the name (zt:1645-1680), and the policy wrappers are native-only. The `write_executable`
half of the same branch is correct: its operand is the List[Int] (lib/std/fs.zt:29).

##### Notes on rows marked T that rest on an invariant rather than a test

- **next_line, next_chunk (cg:8656-8662).** The inline status read `state[3]` has no length test. It holds because
  Lines and Chunks are opaque (body:1625, body:1825-1828) and every constructor uses 5 words (run:2540, rtz:1501).
  A future constructor with a shorter state list, or opening the fields (private-fields stage P1), would break it
  silently.
- **read_key, read_key_within, terminal_size.** The runtime result types `KeyRead` and `TerminalSizeRead`
  (run:10188-10215) stand for io `Key` and `TerminalSize` by matching layout. No check ties them together:
  `KeyRead` appears only in run and compiler/stdlib.zt.
- **read_line (wasm, wrt:1565-1566).** The guest trusts the host's READ count to be at most BUFFER. The engine host
  keeps to that (host:104-111). The Node web host was not read: web builds refuse stdin reads (compiler/web_gate.zt:120).

### Class T review, slice f1-net (std.net, net syscalls, TLS hooks, serve helpers)

Repo main at 923f14ac. Read-only, nothing built or run.

Abbreviations: CG = compiler/codegen.zt, WG = compiler/wasm_codegen.zt, TH = compiler/threads.zt, RTZ = compiler/rt.zt,
RT = lib/runtime.zt, BA = tests/builders/std/builders_arguments.zt, NA = docs/notes/native-audit.md,
MS = docs/notes/memory-safety.md.

Shared facts:

- **NR (native net runtime row).** `builtin_code` CG:7828-7834: `net_runtime(name)` (CG:5731-5751) gives a lib/runtime.zt
  function; `call_runtime` (CG:3239-3243) passes the operands in order through `load_owned_args` (CG:3249-3274) and
  `bl` to that function, or to its `checked_*` wrapper in a user program built with a policy (`runtime_routine_label`
  CG:3245-3247, `checked_routine` CG:3392-3399, `policy_wrappers` compiler/ir.zt:218-243; the wrappers have the same
  signatures, RT:9475-9546, RT:9905). I compared every pair's parameter order and types with the declaration in
  lib/std/net.zt:69-106. They all match once `Bytes` is erased to `Str` (safe-ir-rules.md:287). Four result types
  differ by name only: `HttpResponseBytes`/`HttpResponse`, `HttpRequestBytes`/`HttpRequest` (lib/std/net.zt:39-68)
  and `Datagram`/`ReceivedDatagram` (lib/std/net.zt:20-24, RT:4743-4747). They have the same fields in the same order,
  so the same layout after erasure. The template does nothing else, so the verdict is "T holds: call to runtime.<fn>,
  body checked as IR".
- **U used (the "U:" in each row).** These are the class U names that the runtime body reaches, by name, through
  lib/runtime.zt. I built the call graph by name with a script, so the lists are approximate. Pass-made names
  (`reserve`, `push_fields`, `unfilled_list`, `push_at`, `byte_data`) are not counted. "+tls" means the body also
  reaches std.tls through the `tls_*_hook` builtins, and std.tls uses the R2 kernels.
- **W-net (wasm).** Every name of this slice except `sys_poll` is in `net_builtins` (WG:1720-1729; the hook names are
  added at WG:1728 via `tls_hooks()`). `builtin` returns `Err("std.net")` (WG:1881-1882), and the build fails with
  "wasm backend does not support std.net yet" (compiler/zontan.zt:1682). No wasm code is emitted. The UDP and unix
  names are refused even earlier, by `datagram_unix_builtins` (compiler/zontan.zt:1647-1649, 1693-1695).

| name | native template (file:line) + tests | wasm template (file:line) + tests | operand values reaching memory untested | verdict |
|---|---|---|---|---|
| accept | NR: `accept_result(listener)` RT:4612. U: sys_accept, sys_getsockname, sys_setsockopt | W-net | none | T holds (CG:5733, RT:4612) |
| close_listener | NR: `close_listener_socket(listener)` RT:4733; result stored as ZR CG:7830-7831. U: sys_getsockname, ascii_char | W-net | none | T holds (CG:5735) |
| connect | NR: `connect_result(host, port)` RT:4538 / `checked_connect` RT:9475. U: sys_connect, sys_poll, sys_send, sys_setsockopt, sys_stat_at, ascii_char | W-net | none | T holds (CG:5733) |
| connect_tls | NR: `connect_tls_result` RT:9869 / `checked_connect_tls` RT:9905. U: as connect + arg_text, +tls | W-net | none | T holds (CG:5733) |
| connect_unix | NR: `connect_unix_result(path)` RT:4904 / `checked_connect_unix` RT:9510. U: sys_connect, sys_poll, sys_setsockopt, ascii_char | W-net + zontan.zt:1647 | none | T holds (CG:5744) |
| connection_task | CG:7617-7624: x0 = closure, x1 = HIDDEN_SPAWN_SITE (-1, TH:73), x2 = notify + 1, x3 = 0, `bl task_spawn` (TH:592-700). The table bound is tested (TH:617-619, TASK_LIMIT). The closure is called with no arguments (TH:690-695). `notify` is only stored (TH:646) and used as fd + 1 by `notify_end` (TH:306-315: write(2) of the 4-byte TID from the task record; 0 means none) | W-net | none: notify only picks an fd, no memory | T holds (TH:306-315) |
| http_get | NR: `http_get_result(url)` RT:5760 / `checked_http_get` RT:9530. U: sys_connect, sys_poll, sys_send, sys_setsockopt, sys_stat_at, arg_text, ascii_char, +tls | W-net | none | T holds (CG:5735) |
| http_get_bytes | NR: `http_get_bytes_result` RT:5772 / checked RT:9542 (result `HttpResponse` = `HttpResponseBytes` layout). U: as http_get | W-net | none | T holds (CG:5739) |
| http_post | NR: `http_post_result(url, content_type, body)` RT:5764 / checked RT:9534. U: as http_get | W-net | none | T holds (CG:5736) |
| http_post_bytes | NR: `http_post_bytes_result` RT:5776 / checked RT:9546. U: as http_get | W-net | none | T holds (CG:5739) |
| http_request | NR: `http_request_result(method, url, headers, body)` RT:5756 / checked RT:9526. U: as http_get | W-net | none | T holds (CG:5736) |
| http_request_bytes | NR: `http_request_bytes_result` RT:5768 / checked RT:9538. U: as http_get | W-net | none | T holds (CG:5739) |
| listen | NR: `listen_result(host, port)` RT:4572 / `checked_listen` RT:9480. U: sys_bind, sys_connect, sys_getsockname, sys_send, sys_setsockopt, sys_stat_at, ascii_char | W-net | none | T holds (CG:5733) |
| listen_unix | NR: `listen_unix_result(path)` RT:4923 / checked RT:9515. U: sys_bind (direct), ascii_char | W-net + zontan.zt:1647 | none | T holds (CG:5744) |
| net_read_bytes | renamed from `read_bytes` with a non-File ADT first operand, compiler/lower.zt:1336. NR: `net_read_bytes_result(conn)` RT:4669. U: none | W-net | none | T holds (CG:5738) |
| net_write_bytes | renamed from `write_bytes`, compiler/lower.zt:1336. NR: `net_write_result(conn, text)` RT:4699. U: sys_send | W-net | none | T holds (CG:5738) |
| read | NR: `net_read_result(conn)` RT:4643. No earlier branch of `builtin_code` takes "read" (CG:7511-7828). U: none | W-net | none | T holds (CG:5733) |
| read_request | NR: `read_request_result(conn)` RT:5650. U: sys_send | W-net | none | T holds (CG:5737) |
| read_request_bytes | NR: `read_request_bytes_result(conn)` RT:5655 (result `HttpRequest` = `HttpRequestBytes` layout). U: sys_send | W-net | none | T holds (CG:5741) |
| read_response | NR: `read_response_result(conn, method)` RT:5561. U: none | W-net | none | T holds (CG:5737) |
| read_response_bytes | NR: `read_response_bytes_result(conn, method)` RT:5551. U: none | W-net | none | T holds (CG:5740) |
| receive_from | NR: `receive_from_result(socket)` RT:4856 (`ReceivedDatagram` = `Datagram` layout). U: none by table class; it calls `sys_recvfrom` (RT:4859), see that row | W-net + zontan.zt:1647 | none at this row (the one call passes a fresh `zeroed_str(36)`, RT:4858) | T holds (CG:5743) |
| send | NR: `udp_send_result(socket, data)` RT:4828. U: none | W-net + zontan.zt:1647 | none | T holds (CG:5742) |
| send_to | NR: `udp_send_to_result(socket, host, port, data)` RT:4840 / `checked_send_to` RT:9495. U: sys_connect, sys_send, sys_setsockopt, sys_stat_at, ascii_char | W-net + zontan.zt:1647 | none | T holds (CG:5742) |
| serve | `task_builtin_code` CG:7359-7366 (dispatched by `is_task_builtin` CG:7381-7383): `abort_on_problem("serve_problem", workers)` (CG:8645-8654; RT:5868-5873 aborts unless 1 <= workers <= 1024), then `serve_threads(listener, workers, handle)` RT:5899. U: sys_poll (direct), sys_accept, sys_pipe, sys_setsockopt, sys_write; also connection_task and serve_reap (T) | W-net | none | T holds (CG:7360) |
| serve_reap | CG:7625-7630: `bl task_join` then `bl task_report` on the operand. Both start with `task_record` (TH:1063-1080), which looks the handle up in the calling task's table and runs `brk` when it is missing (TH:1078-1079), before any record access. task_report removes the entry (`forget_record` TH:1082-1095), so a second reap also traps | W-net | none: an unknown handle traps (a `brk`, not an abort with a message) | T holds (TH:1069-1079) |
| set_ca_certs | NR: `set_ca_certs_result(pem)` RT:9749. U: none in RT, +tls | W-net | none | T holds (CG:5733) |
| set_timeout | NR: `set_timeout_result(conn: Conn, millis)` RT:4712, which reads `conn.peer` (field 1) RT:4713. The UdpSocket overload never reaches final IR under this name: it is renamed `udp_set_timeout`, compiler/lower.zt:1335 | W-net | (Conn, Int): none. The row's second signature (UdpSocket, Int) would let a UdpSocket reach `set_timeout_result`, where field 1 is `port: Int` read as a Str | T holds for (Conn, Int); the (UdpSocket, Int) form is renamed `udp_set_timeout` (lower.zt:1335) and is not this row (checked by hand) |
| start_tls | NR: `start_tls_result(conn, host)` RT:9890. U: arg_text, ascii_char, sys_stat_at, +tls | W-net | none | T holds (CG:5733) |
| sys_accept | `net_syscall_code` CG:6552-6599: flags moved to x3 (CG:6566), then `address_slot` (CG:6527-6534): `written_record_argument(x2, 8)`, then `record_room` (RTZ:5413-5427: not inline, not static, not shared unless own, length >=u 8); length word = length - 8 at data + 0, address at data + 8; refusal -22 (`answer_refused` CG:6519-6525, CG:6594-6596) before `idle_fd` and the syscall. Tests BA:504-517. Audit NA:76 | W-net | none: the kernel writes at most the low 32 bits of (length - 8), which is <= length - 8, at data + 8 | now T per part 4 step 4 (CG:6527-6534; BA:504-510) |
| sys_bind | CG:6563-6564: `sized_text_argument(1, 2)` (CG:6443-6447: inline boxed into box_a, length from the text's own length word, data + 16); the kernel only reads. Tests BA:352-358. Audit NA:83 | W-net | none | now T per part 4 step 3 (CG:6564; BA:357-358) |
| sys_connect | same template as sys_bind, CG:6563-6564 | W-net | none | now T per part 4 step 3 (CG:6564; BA:352-358 exercises the shared template through bind) |
| sys_getsockname | CG:6568-6569: `address_slot` as in sys_accept. Tests BA:504-517 | W-net | none | now T per part 4 step 4 (CG:6527-6534; BA:507, 510, 515-516) |
| sys_listen | CG:6557-6559 loads (fd, backlog) and does the syscall: integers only. Audit NA:90 | W-net | none | T holds (CG:6369-6370) |
| sys_poll | `task_syscall` CG:7026-7039, `task_syscall_code` CG:7042-7062, `poll_code` CG:7078-7089, `poll_entries_argument` CG:7091-7103: count 0 passes a null pointer; `count >>u 60 != 0` is refused; otherwise `record_room` on 8 * count bytes (writable, length >=u). This runs before `idle_poll` (RTZ:4095-4135), which reads the same entries. `ppoll_code` CG:7152-7172 builds the timespec in its own 16 stack bytes. Tests BA:520-545. Audit NA:77, MS:1691-1700 | not dispatched: absent from `net_builtins` and every other branch, falls to `Err("builtin ...")` WG:2117-2122, then compiler/zontan.zt:1682 | none | now T per part 4 step 4 (CG:7091-7103; BA:526-533) |
| sys_recvfrom | `datagram_syscall_code` CG:6604-6632. Buffer: `room_to_fill` (CG:6634-6640, RTZ:5357-5367: writable, capacity) and `filled_length` (CG:6642-6651). Address: `recvfrom_address` CG:6667-6683 tests only "not inline" (6670) and "length >= 8" (6671-6673), then stores the length word at data + 0 itself (6681), and the kernel writes the sockaddr at data + 8 | W-net | `address`: a static (STATIC_BIT) or shared text of >= 8 bytes is written with no writability test | should be U (CG:6667-6683) |
| sys_send | CG:6573-6578: `span_argument` (CG:6473-6476, `span_pointer` RTZ:5394-5411: inline boxed; count <=u length, at <=u length - count; refusal -22). The kernel reads count bytes at data + at. Flags are passed through and only steer the kernel's read (MSG_ZEROCOPY needs SO_ZEROCOPY, which `socket_option_test` refuses, CG:6487-6510). Tests BA:275-288. Audit NA:65 | W-net | none | now T per part 4 step 3 (CG:6574; BA:281, 284) |
| sys_send_bytes | `byte_buffer_twin` CG:7501-7509 (applied at CG:4282) turns it into `sys_send`, the same template. Tests BA:362-375 | W-net (twin WG:1731-1739 at WG:1096, then `sys_send` is in `net_builtins`) | none | now T per part 4 step 3 (CG:7504-7505; BA:368, 371) |
| sys_sendto | `datagram_syscall_code` CG:6604-6632: `sendto_address` CG:6653-6665 (empty address: null pointer, length 0; otherwise boxed into box_b, its own length), data boxed into box_a with its own length (CG:6612-6615), flags 0. The kernel only reads. Audit NA:66 | W-net | none | T holds (CG:6611-6616) |
| sys_setsockopt | CG:6570-6572: `socket_option_test` (CG:6491-6510): (level, name) must be one of SOL_SOCKET with [20, 21, 2] on Linux or [4102, 4101, 4, 4130, 4097] on macOS, or (6, 1); 64-bit compares, otherwise -22. Then `sized_text_argument(3, 4)`; the value is read only, never through a pointer. Tests BA:352-356, BA:420-437. Audit NA:83-84 | W-net | none | now T per part 4 step 3 (CG:6491-6510, CG:6571-6572; BA:420-437) |
| sys_socket | CG:6561-6562: protocol 0, integers only; `fd_enter` and `fd_owned` (RTZ:7794-7810); `note_fd` bounds the fd (`branch_unless_owned_range` TH:115) | W-net | none | T holds (CG:6561-6562) |
| tls_close_hook | Dispatched by the predicate `is_tls_hook` (CG:7637, compiler/ir.zt:178-180), not by name; template `tls_hook_code` CG:3276-3286. The builtin is called from the runtime program; the entry is std.tls `hook_close`, found by name (compiler/lower.zt:189-200, `module_instance` 295-304, pairs compiler/ir.zt:152-158). With no entry the template aborts with "TLS is not linked" (CG:3278-3282); otherwise it passes the operands in order and `bl`s the user-program function (CG:3283-3285). Signature lib/std/tls.zt:109 matches lib/native.zt:170 | W-net (WG:1728) | none; the hook body is std.tls IR, checked as IR. Nothing tests the name-to-signature tie today: it is V1.16 `hooks[k]` (safe-ir-rules.md:258-259) | T holds (CG:3276-3286) |
| tls_embedded_roots_hook | as tls_close_hook; `hook_embedded_roots() -> Bytes` lib/std/tls.zt:125 = lib/native.zt:172 after erasure | W-net | none | T holds (CG:3276-3286) |
| tls_failure_hook | as tls_close_hook; lib/std/tls.zt:82 = lib/native.zt:168 | W-net | none | T holds (CG:3276-3286) |
| tls_handshake_hook | as tls_close_hook; `hook_handshake(fd, host, store: Bytes, state)` lib/std/tls.zt:26 = lib/native.zt:166 after erasure | W-net | none | T holds (CG:3276-3286) |
| tls_parse_roots_hook | as tls_close_hook; lib/std/tls.zt:118 = lib/native.zt:171 after erasure | W-net | none | T holds (CG:3276-3286) |
| tls_read_hook | as tls_close_hook; lib/std/tls.zt:72 = lib/native.zt:167 after erasure | W-net | none | T holds (CG:3276-3286) |
| tls_write_hook | as tls_close_hook; lib/std/tls.zt:96 = lib/native.zt:169 after erasure | W-net | none | T holds (CG:3276-3286) |
| udp_bind | NR: `udp_bind_result(host, port)` RT:4784 / `checked_udp_bind` RT:9485. U: sys_bind, sys_connect, sys_getsockname, sys_send, sys_setsockopt, sys_stat_at, ascii_char | W-net + zontan.zt:1647 | none | T holds (CG:5742) |
| udp_close | renamed from `close(UdpSocket)`, compiler/lower.zt:1335. NR: `udp_close_socket(socket)` RT:4870; the Unit result is not `close`/`close_listener`, so x0 is stored (CG:5743, CG:7830-7833; a Unit store only) | W-net + zontan.zt:1647 | none | T holds (CG:5743) |
| udp_connect | NR: `udp_connect_result(host, port)` RT:4805 / checked RT:9490. U: sys_connect, sys_getsockname, sys_send, sys_setsockopt, sys_stat_at, ascii_char | W-net + zontan.zt:1647 | none | T holds (CG:5742) |
| udp_set_timeout | renamed from `set_timeout(UdpSocket, Int)`, compiler/lower.zt:1335. NR: `udp_set_timeout_result(socket, millis)` RT:4866. U: sys_setsockopt | W-net + zontan.zt:1647 | none | T holds (CG:5743) |
| write_request | NR: `write_request_result(conn, method, url, headers, body)` RT:5736. U: sys_send | W-net | none | T holds (CG:5736) |
| write_request_bytes | NR: the same `write_request_result` RT:5736 (body Bytes = Str). U: sys_send | W-net | none | T holds (CG:5740) |
| write_response | NR: `write_response_result(conn, status, headers, body)` RT:5732. U: sys_send | W-net | none | T holds (CG:5738) |
| write_response_bytes | NR: the same `write_response_result` RT:5732. U: sys_send | W-net | none | T holds (CG:5741) |

#### Rows not `T holds` / `now T`

**sys_recvfrom: should be U.** This is `address`, the third operand. `recvfrom_address` (CG:6667-6683) refuses an
inline text (CG:6670) and a length below 8 (CG:6671-6673), and nothing else. Then it writes the 8-byte length word
itself (`str x9, [x5]`, CG:6681, at address + 16). The kernel then writes up to (length - 8) bytes of sockaddr at
address + 24 and updates the socklen word. Nothing tests the STATIC_BIT or SHARED_BIT that
`branch_unless_writable` tests for the buffer (RTZ:5206-5214, through `room_to_fill` CG:6636).

So a static text of 8 bytes or more (a string literal) gets written. Literals live in the PF_R+PF_W data segment
(compiler/elf.zt:112), so the write silently changes the literal for every later use of it. A process-wide shared
text gets written from one task with no ownership test.

The contract text agrees with the code and does not claim writability: NA:67 says "`address` on the heap and at
least 8 bytes long". MS:1300 lists `sys_recvfrom` as "dropped as total already", which holds for the buffer only.
compiler/char_views.zt:245 also lists position 1 (the buffer) as the only written text of `sys_recvfrom`.

Who can reach it: std only, through `import std.native`. The one call site (RT:4858-4859) passes a fresh
`zeroed_str(SOCKADDR_SLOT + SOCKADDR_SPACE)`, so nothing is broken today. User source can reach it only once a std
body that passes another text is inlined. The tests cover only a refused buffer and the inline or short address
(tests/builders/std/builders_syscalls.zt:40-53). No test passes a static address.

**set_timeout: T holds for (Conn, Int); should be U for (UdpSocket, Int).** The slice row carries both declared
signatures (lib/std/net.zt:80 and :88). The native template is the same for any operand: `set_timeout_result(conn:
Conn, millis)`, CG:5734. Its body reads `conn.peer` (field 1, RT:4713) and uses it as a Str label (RT:4718, 4723).
For a UdpSocket {fd, port: Int, peer} (lib/std/net.zt:14-18), field 1 is `port`. A port number would be loaded as a
Str pointer or inline word and read when the error text is built.

Final IR never holds that form: `builtin_version` renames the UdpSocket call to `udp_set_timeout` (compiler/lower.zt:1335),
so no user source reaches it today. But with class T, V1.13 typing is the whole rule. A row that admits (UdpSocket,
Int) under the name `set_timeout` would accept an IR the template misreads. `close` (not in this slice) has the same
shape (lib/std/net.zt:81 and :89, renamed `udp_close` at compiler/lower.zt:1335, template `close_connection(conn:
Conn)` RT:4729).

#### Notes (no verdict change)

- `tls_*_hook`: the `-`/`-` in the slice comes from dispatch by predicate: `is_tls_hook` CG:7637, and on wasm the
  `tls_hooks()` map in WG:1728. They are not function pointers: `program.hooks` holds function indexes of std.tls
  (compiler/lower.zt:189-200, :170, :223), and the native template calls `func_labels[USER][entry]` directly. Today
  nothing checks that a hook function's signature matches the builtin's row; `module_instance` matches by name only
  (compiler/lower.zt:295-304). That check is V1.16 `hooks[k]`, not the row class.
- `serve_reap` on an unknown or already reaped handle stops the process with `brk` (TH:1079). That is a trap before
  any memory access, with no message.
- Both `connection_task` and `serve_reap` need the thread routines. In a program without `serve` or spawn,
  `asm.crossing` is false (compiler/tasks.zt:73-76, :91-100) and `task_spawn` is never emitted (TH:77-79). The build
  then fails at compiler/arm64.zt:326-327 ("every used label is bound"). That is a build error, not code that runs.

### Class T review, slice f2: process and task

Repo main at 923f14ac (read only; nothing built or run). Paths are
relative to it. "rt" = compiler/rt.zt, "thr" = compiler/threads.zt, "cg" = compiler/codegen.zt, "wcg" =
compiler/wasm_codegen.zt, "tk" = compiler/tasks.zt, "runtime" = lib/runtime.zt.

Where the wasm target stands for this slice:
- `run`, `run_command`, `start`, `start_with_input` are refused before code generation (compiler/zontan.zt:1672-1673),
  `wait_signal`, `wait_signal_within` too (zontan.zt:1675-1676).
- Every `task_*` and `shared_*` name is in `task_builtins()` (tk:59-65), and wasm refuses them with
  `Err("std.task")` (wcg:1885-1886), which becomes "wasm backend does not support std.task yet" (zontan.zt:1682).
  `float_from_bits` is caught earlier (wcg:1883). Pass 3 runs `expand_tasks` on every target (zontan.zt:239-241).
- `task_identity` is in `net_builtins()` (wcg:1726) and is refused with `Err("std.net")` (wcg:1881-1882).
- Any other name of this slice that has no wasm branch falls to the default refusal `builtin ... on (...)` (wcg:2122).

| name | native template (file:line) + tests | wasm template (file:line) + tests | operand values reaching memory untested | verdict |
|---|---|---|---|---|
| box_holds | cg:7727 into `box_code` cg:2105-2165: loads the code word at box+8 and compares it with the box stub code for T (cg:2152-2156). `boxable` refuses Float (cg:2097-2103) | wcg:1750 into `box_code` wcg:422-426: load(8), compare with the slot of `KeyBox{p, ty}` | none: every `fn() -> Unit` value is a closure object with a code word at +8 | T holds, cg:2152 |
| change | lowered by `rewrite_shared` tk:232-235 into `step_code` tk:336-361 | same pass | n/a | not in final IR, tk:232 |
| child_enter | cg:7824 into `process_syscall_code` cg:6064-6079, `bl rt.child_enter` (cg:6072-6073); routine compiler/children.zt:24-55: slot search bounded by `CHILD_LIMIT` (children.zt:39-40), stores context base OR pid | no branch; default refusal wcg:2122 | none for memory (pid bits above `CONTEXT_SPAN` spoil the owner bits, children.zt:35, 96-98: wrong child killed or kept, no memory) | T holds, children.zt:39 |
| child_leave | cg:6074-6075, routine children.zt:61-71: `slot <u CHILD_LIMIT` then one store of zero into the table | no branch; wcg:2122 | none: the index is tested unsigned (children.zt:64-65) | T holds, children.zt:64 |
| child_stop | renamed from `stop(Child)` lower.zt:1334; cg:7819-7823: `abort_on_problem("child_task_problem")` then `runtime_into("child_stop_now")` (cg:5775); runtime:6988 `(child: Child)` matches | refused with std.process (no Child without `start`, zontan.zt:1672); no branch, wcg:2122 | none: call to runtime.child_stop_now, body checked as IR (uses U:R2 `sys_wait4`) | T holds, cg:7823 |
| child_wait | lower.zt:1334; cg:7819-7823, `child_wait_output` (cg:5774), runtime:6963 `(child: Child)` | as child_stop | none: runtime.child_wait_output checked as IR (U:R2 `sys_wait4`, `sys_poll`) | T holds, cg:7823 |
| child_write | lower.zt:1334; cg:7819-7823, `child_write_result` (cg:5772), runtime:6910 `(child: Child, text: Str)` | as child_stop | none: runtime.child_write_result checked as IR (U:R2 `sys_write`, `sys_poll`) | T holds, cg:7823 |
| clear_dit | cg:8083-8087: `msr DIT` (cg:8966-8976), skipped on x86-64; no operand | no branch; wcg:2122 | none: no operand, no memory | T holds, cg:8083 |
| close_input | cg:7819-7823, `close_child_input` (cg:5773), runtime:6948 `(child: Child)` | as child_stop | none: runtime body checked as IR | T holds, cg:7823 |
| closure_code | cg:2106-2111: `ldr x9, [f, 8]` | wcg:387-390: `vaddr + load(8)` | none: reads the code word of the closure it was given | T holds, cg:2108 |
| command | cg:7819-7823 via `process_runtime` cg:5759-5760 to `command_value`, runtime:6022 `(program: Str, args: List[Str])` | wcg:1879-1880 `call_runtime("command_value", args)` | none: runtime body checked as IR | T holds, cg:5760 |
| exec | cg:7745-7749: `call_runtime("exec_problem", [image, args])` then abort with its text; under a policy `checked_exec` (cg:3245-3247, ir.zt:233), runtime:9550, same signature; exec_problem runtime:3446-3460 | wcg:1851-1856: flush, `exec_problem`, abort, `unreachable` | none: runtime.exec_problem checked as IR; uses `sys_exec` (U:R2, now T, row below) | T holds, cg:7746 |
| inspect | tk:232-235 into `step_code` tk:336 | same pass | n/a | not in final IR, tk:232 |
| keep_boxed | cg:2126-2148: rc+1, `alloc_fixed(first + 8)`, stub code/drop/share words, `store_from(held, 0, first)`; Float refused cg:2097-2103 | wcg:402-419: `alloc_fixed(32)`, code, drop, value at 24; Float refused wcg:403-405 | none for one-word T (see note 1 on `Float2`) | T holds, cg:2137 |
| made_here | tk:244-247 into `OField` + `shared_made_here` | same pass | n/a | not in final IR, tk:244 |
| next_event | cg:7819-7823, `next_child_event` (cg:5770), runtime:6686 `(child: Child)` | as child_stop | none: runtime body checked as IR (C `poke`, U:R2 `sys_poll`, `sys_wait4`) | T holds, cg:7823 |
| next_event_within | cg:7819-7823, `next_child_event_within` (cg:5771), runtime:6690 `(child: Child, millis: Int)` | as child_stop | none: runtime body checked as IR | T holds, cg:7823 |
| owned_here | cg:7615-7616 into `owned_here_code` cg:7402-7412: header word, then the owner from the header or the static address mask (cg:7414-7426) | wcg:1900-1901: constant 1 | none: reads the header of the list it was given | T holds, cg:7409 |
| policy_text | cg:7754-7756: `adr_data` of the manifest, a static text | no branch; wcg:2122 | none: no operand | T holds, cg:7755 |
| run | cg:7819-7823, `run_program_result` (cg:5755-5756), runtime:6026; under a policy `checked_run_program` runtime:9700; both `(Str, List[Str])` | refused, zontan.zt:1672-1673 | none: runtime body checked as IR (U:R2 `sys_spawn`, `sys_pipe` via `pipe_ends` runtime:5807, `sys_wait4`, `sys_poll`, `sys_write`; U:R3 `arg_text` runtime:6065) | T holds, cg:7823 |
| run_command | renamed `run(Command)` lower.zt:1333; cg:5757-5758 `run_command_result` runtime:6442, `checked_run_command` runtime:9654, `(cmd: Command)` | refused, zontan.zt:1672-1673 | none: as `run` | T holds, cg:7823 |
| running_task | cg:7613-7614 into `running_task_code` cg:7390-7400: own context's `TASK_CLOSURE` word | wcg:1906-1907: constant 0 | none: no operand | T holds, cg:7396 |
| same_object | cg:2117-2124: compare two words; Float refused by `boxable` | wcg:395-400: `i64.eq`; Float refused | none: no memory access | T holds, cg:2121 |
| send_signal | cg:7819-7823, `child_send_signal` (cg:5776), runtime:7001 `(child: Child, signal: Signal)` | as child_stop | none: runtime body checked as IR | T holds, cg:7823 |
| session_exit | cg:7702-7711, shared with `exit`: `code >u 255` aborts (`exit_code_error`), else `bl rt.exit` | no branch for `session_exit` (only `exit`, wcg:1819); wcg:2122 | none: the code is tested unsigned before use | T holds, cg:7705 |
| set_dit | cg:8083-8087 (as clear_dit) | no branch; wcg:2122 | none | T holds, cg:8083 |
| share | tk:228-230 into `share_code` tk:279-287 | same pass | n/a | not in final IR, tk:228 |
| share_object | cg:7757-7758 into `share_object_code` cg:7440-7450: WALK_SHARE walk by the operand's type, only in a crossing build; `gen_share_body` cg:2370-2387 skips inline values and headers that already have `SHARED_BIT` | no branch; wcg:2122 | none: static objects carry `SHARED_BIT` in `STATIC_RC` (rt:35-37, bits 51-53), so the walk never writes a static header | T holds, cg:2373 |
| shared_copy | cg:7238-7239 fallthrough into `shared_copy_code` cg:7276-7281: deep copy walk by type (`gen_copy_body` cg:2311-2333; skips inline and static) | Err("std.task") wcg:1886 | none: typed operand, ordinary clone | T holds, cg:7277 |
| shared_deliver | cg:7226-7228, `shared_deliver_code` cg:7290-7295, `emit_shared_deliver` thr:1541-1573: loads the waiter's saved SP, moves SP 64 KiB below it, runs the copy there, stores the reply at waiter + `WAITER_REPLY` | Err("std.task") wcg:1886 | any Int `waiter`: SP is moved to `[waiter + WAITER_SP] - 65,536` and words are stored there (thr:1543-1550, 1566); also a real waiter that is not parked | should be U, thr:1543 |
| shared_discard | same template as shared_enter (cg:7192-7193) | Err("std.task") wcg:1886 | as shared_enter | should be U, thr:1520 |
| shared_enter | cg:7192-7193, `shared_enter_code` cg:7297-7317, `emit_shared_enter` thr:1520-1539: SP := record + `CONTEXT_SPAN` - 32, saves the old SP and x28 there, calls `f` | Err("std.task") wcg:1886 | any Int `record` (SP and two stores at an address computed from it, thr:1522-1526); a real record without the lock held by this thread (two threads on one stack) | should be U, thr:1522 |
| shared_lock | cg:7184-7187, `emit_shared_lock`/`take_lock` thr:1457-1489: exclusive load/store on record + task + `TASK_STATE`, futex or semaphore on it | Err("std.task") wcg:1886 | any Int `record`: atomic write at record + offset (thr:1471-1476) | should be U, thr:1471 |
| shared_made_here | cg:7198-7204: `ldr [record + task + SHARED_OWNER]`, compare with own context | Err("std.task") wcg:1886 | any Int `record`: a read at record + offset (cg:7200) | should be U, cg:7200 |
| shared_make | cg:7177-7183, `emit_shared_make` thr:1394-1425: takes a cached record or maps a new one, links it in `owned_states`; negative result aborts (cg:7180-7182) | Err("std.task") wcg:1886 | none: no operand | T holds, cg:7182 |
| shared_pass | cg:7229-7236, `bl rt.shared_pass`, `emit_shared_pass` thr:1632-1671: walks the waiter list of the record and calls each `WAITER_TRY` (thr:1652-1656) | Err("std.task") wcg:1886 | any Int `record`: list walk and an indirect call through words read from it (thr:1648-1654) | should be U, thr:1654 |
| shared_root | cg:7194-7197: `ldr [record + task + TASK_RESULT]`, result typed as the row's T | Err("std.task") wcg:1886 | any Int `record` (read); and the word read is given any result type with no test that it was stored at that type (tk:381, 557) | should be U, cg:7196 |
| shared_set_root | cg:7205-7209: `str value, [record + task + TASK_RESULT]` | Err("std.task") wcg:1886 | any Int `record`: a store at record + offset | should be U, cg:7208 |
| shared_sleep | cg:7237-7238, `shared_sleep_code` cg:7251-7274, `emit_shared_sleep` thr:1808-1904: stores `f` at waiter + `WAITER_TRY` (thr:1831), links the waiter into the record, releases and retakes the lock | Err("std.task") wcg:1886 | any Int `record` or `waiter`: stores into both (thr:1831-1834, 1851-1855); lock not held | should be U, thr:1831 |
| shared_unlock | cg:7188-7191, `emit_shared_unlock` thr:1491-1500 (`release_lock` thr:1502-1518 or routine thr:1581-1617 that wakes the woken list) | Err("std.task") wcg:1886 | any Int `record`: atomic store at record + offset, and waiter words read from the record are written (thr:1606-1608) | should be U, thr:1508 |
| shared_wait_keep | cg:7210-7214: `str value, [waiter + WAITER_STEP]` | Err("std.task") wcg:1886 | any Int `waiter`: a store at waiter + 16 | should be U, cg:7213 |
| shared_wait_reply | cg:7210-7214: `str value, [waiter + WAITER_REPLY]` | Err("std.task") wcg:1886 | any Int `waiter`: a store at waiter + 24 | should be U, cg:7213 |
| shared_wait_step | cg:7215-7218: `ldr [waiter + WAITER_STEP]`, result typed as T | Err("std.task") wcg:1886 | any Int `waiter` (read); result type untested against what `shared_wait_keep` stored (tk:552, 588) | should be U, cg:7217 |
| shared_wait_take | cg:7215-7218: `ldr [waiter + WAITER_REPLY]`, result typed as T | Err("std.task") wcg:1886 | as shared_wait_step (tk:516) | should be U, cg:7217 |
| shared_waiter | cg:7219-7225: own context's waiter record; stores SP and x28 into it | Err("std.task") wcg:1886 | none: no operand | T holds, cg:7221 |
| signal_sleep | cg:7803-7808, `rt.signal_sleep` compiler/signals.zt:126-153: futex wait (or `__ulock_wait`) on the runtime's pending word with a timespec on its own stack | no branch; wcg:2122 (wait_signal refused, zontan.zt:1675) | none: `seen` and `millis` are values, not addresses | T holds, signals.zt:139 |
| signal_take | cg:7803-7808, signals.zt:112-124: atomic and-not on the pending bss word | no branch; wcg:2122 | none | T holds, signals.zt:116 |
| spawn | tk:149-155 into `task_spawn` + `OMake` | same pass | n/a | not in final IR, tk:149 |
| spawn_test | cg:7844-7849: test build only (Err otherwise, cg:7847); `rt_emit_spawn_test` rt:9223-9281: index compared with each test number | wcg:1896-1897: host import `spawn_test` (lib/wasm_host.zt:255-256) | none: an index outside the tests runs no test | T holds, rt:9268 |
| start | cg:7819-7823, `start_child_result` (cg:5768), runtime:6568; policy `checked_start_child` runtime:9683; `(cmd: Command)` | refused, zontan.zt:1672-1673 | none: runtime body checked as IR (U:R2 `sys_spawn`, `sys_pipe`; C `poke`) | T holds, cg:7823 |
| start_with_input | as start, `start_child_input_result` runtime:6572, `checked_start_child_input` runtime:9687 | refused, zontan.zt:1672-1673 | none | T holds, cg:7823 |
| stop | Task: tk:166-168 into `task_stop_thread`; Child: renamed `child_stop` lower.zt:1334 | same | n/a | not in final IR, tk:166 |
| sys_close_range | cg:7759-7760, `close_range_code` cg:6684-6694: `close_range(first, ~0, CLOEXEC)`; ENOSYS on macOS | no branch; wcg:2122 | none: no memory | T holds, cg:6690 |
| sys_exec | cg:7837-7839 `rt_call(exec_routine)`, `rt_emit_exec` rt:8840-: `count_blob_nuls` (rt:8811-8831: last byte must be NUL, NULs counted inside the length) then `count >u nuls` refused (rt:8861-8863); the pointer block is heap (rt:8906-8909). Tests tests/builders/std/builders_arguments.zt:219-225, 227-231; memory-safety.md:1584-1600 | wcg:1889-1893: `text_span` of both texts and count to host import `exec`; host `env_exec` lib/wasm_host.zt:159-165 reads through `wasm_text` (R3, host span tests of step 1) and calls native `sys_exec` | none left: negative and oversized counts and a blob not ending in NUL are refused before the walk | now T per part 4 step 1, rt:8863 (test builders_arguments.zt:219) |
| sys_exit_descriptor | cg:6070-6071, `exit_descriptor_code` cg:6082-6091: `pidfd_open(pid, 0)` or `_kqueue_for_child_exit`; `fd_owned` notes the fd through `note_fd` (thr:112-124, bounded by `branch_unless_owned_range` thr:106-110) | no branch; wcg:2122 | none | T holds, thr:114 |
| sys_kill | cg:7374-7375 `task_syscall_code` cg:7042-7064: `kill(pid, signal)`, no refusal path | no branch; wcg:2122 | none: no memory | T holds, cg:7058 |
| sys_pipe | `task_syscall_code` cg:7046-7047, `pipe_code` cg:7066-7076: `written_record_argument(0, PIPE_RECORD_BYTES)` (writable, length >= 8) before `fd_enter` | no branch; wcg:2122 | none left | now T per part 4 step 4, cg:7067 (test builders_arguments.zt:448) |
| sys_signal_claim | cg:7803-7808, signals.zt:59-82: own handler installed with `rt_sigaction`/`sigaction` from a stack record; the claim bit in bss | no branch; wcg:2122 | none for memory (note 3: a claim can replace a runtime-owned handler) | T holds, signals.zt:71-75 |
| sys_sigpipe | cg:6064-6079 into `sigpipe_code` cg:6295-6313: the Bool word is the handler (`SIG_DFL` 0, `SIG_IGN` 1) of a stack sigaction, or `_signal(SIGPIPE, word)` on macOS (rt:740) | no branch; wcg:2122 | none if Bool words are 0 or 1 (note 2) | T holds, cg:6303 |
| sys_spawn | cg:7824-7825 into `spawn_code` cg:6111-6139: `spawn_blob_test` cg:6141-6158 (envc >= -1, argc <=u nuls, kept envc <=u nuls - 1, two leading strings); heap pointer block `spawn_pointer_block` cg:6160-6174. Tests builders_arguments.zt:233-244, 246-250; memory-safety.md:1584-1600 | no branch; wcg:2122 | none left | now T per part 4 step 1, cg:6148 (test builders_arguments.zt:233) |
| sys_wait4 | `task_syscall_code` cg:7053-7055: `written_record_argument(1, WAIT_STATUS_BYTES)` | no branch; wcg:2122 | none left | now T per part 4 step 4, cg:7053 (test builders_arguments.zt:458) |
| task_failure_text | not caught by `task_builtin_code`, falls to `runtime_into(name)` cg:7377; runtime:5856 `(status: Int, report: Str) -> Str`, the order tk:210 emits | Err("std.task") wcg:1886 | none: runtime body checked as IR (T `raw_byte_slice`) | T holds, cg:7377 |
| task_identity | cg:7611-7612, `task_identity_code` cg:7385-7388: the context base | Err("std.net") wcg:1726, 1882 | none: no operand | T holds, cg:7386 |
| task_join | cg:7334-7344: `abort_on_problem("task_wait_problem", pid)` (runtime:5847 into `finished_problem` 5835: aborts unless the pid is in the table), then `rt.task_join` thr:1097-1119: `task_record` (thr:1063-1080, `brk` if absent), `join_record` (idempotent: macOS clears `TASK_THREAD` before `pthread_join`, thr:1012-1014) | Err("std.task") wcg:1886 | none: a pid outside the table aborts before any record is used | T holds, cg:7335 |
| task_report | cg:7347-7350, `rt.task_report` thr:1173-1210: `task_record`, `forget_record`, reads the report if `STATE_ABORTED`, then `discard_record` (thr:1212-1251: unmaps the record's regions and large blocks, gives its stacks back) | Err("std.task") wcg:1886 | the pid of a task that is in the table but has not ended: its record and stacks are freed while its thread runs (thr:1184-1206) | should be U, thr:1206 |
| task_slots | cg:7367-7373: writes `STATIC_RC` and 8,194 into the 16-byte header the context reserves before the task table (rt:1517) and returns that address as `List[Int]` | no branch; wcg:2122 | no operand; the result is a list over the live task table (count, own-fd word, pid/record pairs, thr:57-60) that the static mark does not protect from in-place writers | should be U, cg:7368 |
| task_spawn | cg:7322-7333: closure in x0, site, result type code (`load_result_type` cg:7460-7462) into `rt.task_spawn` (thr:592); negative result aborts | Err("std.task") wcg:1886 | none: typed closure operand; the result type is taken from it (cg:7327) | T holds, cg:7333 |
| task_stop_thread | cg:7351-7355: `abort_on_problem("task_stop_problem", pid)` (runtime:5851), then `rt.task_stop` thr:1354-1370 | Err("std.task") wcg:1886 | none: the pid is tested before the record is used | T holds, cg:7352 |
| task_take | cg:7345-7346 into `take_task_result` cg:7477-7499: `check_result_type` (cg:7464-7475: record's `TASK_RESULT_TYPE` against the box stub of the result type) then `task_take_scalar` thr:1372-1392 or the take walk cg:2518-2535 that moves `TASK_RESULT` and discards the record | Err("std.task") wcg:1886 | the pid of a task that has not ended (record discarded under a running thread, as task_report); of a task that aborted (`TASK_RESULT` holds its report text, moved as the result type; the type test compares only the declared type) | should be U, cg:7479 |
| unboxed | cg:2150-2170: if the code word equals the stub code of T, load the first capture slot, else `otherwise`; rc+1 on heap T | wcg:427-433 (same, load(24)) | none: the stub label is unique per `(program, type_key)` (cg:2058-2068), and only `keep_boxed` of T stores it | T holds, cg:2159 |
| wait | Task: tk:158-165 into `task_join` + wait helper; Child: renamed `child_wait` lower.zt:1334 | same | n/a | not in final IR, tk:158 |
| wait_signal | cg:7780-7782: `abort_on_problem("wait_signal_problem")` then `wait_signal_result` runtime:10097 `(signals: List[Signal])` | refused, zontan.zt:1675-1676 | none: runtime body checked as IR (no class U builtin: `sys_signal_claim`, `signal_take`, `signal_sleep` are T) | T holds, cg:7782 |
| wait_signal_within | cg:7783-7785, runtime:10104 `(signals: List[Signal], millis: Int)` | refused, zontan.zt:1675-1676 | none | T holds, cg:7785 |
| wait_test | cg:7844-7849 (test build only), `rt_emit_wait_test` rt:9283-9297: `wait4(-1, sp, 0, 0)` into its own stack slot | wcg:1898-1899: host import `wait_test` | none: no operand | T holds, rt:9288 |
| wait_until | tk:236-239 into `wait_code` tk:443-474 | same pass | n/a | not in final IR, tk:236 |
| wait_within | tk:240-243 into `wait_code` | same pass | n/a | not in final IR, tk:240 |

#### Rows that are not T

**The `shared_*` protocol builtins** (`shared_deliver`, `shared_discard`, `shared_enter`, `shared_lock`,
`shared_made_here`, `shared_pass`, `shared_root`, `shared_set_root`, `shared_sleep`, `shared_unlock`,
`shared_wait_keep`, `shared_wait_reply`, `shared_wait_step`, `shared_wait_take`: should be U). Their first operand is
an `Int` that the templates use as the address of a shared record or a waiter record, with no test. `shared_make`
(thr:1394-1425) and `shared_waiter` (cg:7219-7225) are the only producers, and tk:282, 483 thread the value through
`OField` of `Shared` (tk:246, 347, 465) and helper parameters typed `Int` (tk:479-482, 528-530, 549-551). Any `Int`
reaches: a store at `record + task + TASK_RESULT` (cg:7208), an atomic write at `record + task + TASK_STATE`
(thr:1471-1476, 1508-1511), a read (cg:7196, 7200), a stack switch to `record + CONTEXT_SPAN - 32` with two stores
there (thr:1522-1526), stores into the waiter at +8/+16/+24 (thr:1831, cg:7213), a stack switch to the waiter's saved
SP minus 64 KiB (thr:1543-1550), and an indirect call through a word read from the record's waiter list (thr:1654).
Beyond the address, three facts are untested: the lock is held by this thread (`shared_enter`, `shared_root`,
`shared_set_root`, `shared_pass` run on the record's own stack, thr:1522-1526); the waiter is parked
(`shared_deliver` writes below its saved SP); and the result type of `shared_root`, `shared_wait_step`,
`shared_wait_take` is the type that `shared_set_root`, `shared_wait_keep`, `shared_wait_reply` stored (V1.13 types
the result from the row alone, so `shared_set_root(r, 5)` then `shared_root(r): List[Str]` checks). User source
cannot reach any of these with a forged value: the names are made by tk only, `Shared` and `Task` cannot be built
(E0247, compiler/body.zt:1625-1626 with `is_handle_adt` compiler/program.zt:116-117) or changed (body.zt:782), and a
step cannot capture or return a `Shared` (E0224, docs/concurrency.md:105-107, 114). The hole is at the IR level only:
a pass bug or a hand-made IR passes V1.13.

V1.15 check (asked for this slice): the template matches the note. `shared_enter_code` (cg:7297-7317) passes
`[record] + args.drop(2)` in argument registers by type and index, refuses more than 8 at compile time (cg:7303-7305,
`REGISTER_ARGS` 8 at cg:43), and moves one result from `passing_register(ty(result), 0)` (cg:7313-7316). Every site of
tk agrees: seed `(Int, S) -> Unit` (tk:302-313, called tk:285), step `(Int, captures...) -> R` (tk:369-397, tk:351-358),
discard `(Int, R) -> Unit` (tk:399-404, tk:356), begin `(Int, Int, pack?) -> Int` (tk:526-546, tk:486), give-up
`(Int, Int) -> Unit` (tk:586-593, tk:504). `shared_sleep` stores `f` at `WAITER_TRY` (thr:1831) and `shared_pass`
calls it as `f(record, waiter)` and tests x0 against zero (thr:1652-1657); `attempt_func` is `(Int, Int) -> Int`
(tk:549-550). A non-constant function operand or `timed` stops the compiler (`unreachable`, cg:7244-7249, 7299-7302);
a `timed` constant other than 1 is taken as untimed (cg:7253), with no memory effect.

**`task_report`, `task_take`** (should be U). Both find the record by pid (`task_record` thr:1063-1080, `brk` if the
pid is absent), remove it (`forget_record`) and `discard_record` it (thr:1212-1251: munmap of its regions and large
blocks, stacks back to the cache). Neither tests `TASK_STATE`. Operand value: the pid of a task in the table that has
not ended: the thread keeps running on stacks and regions that were just freed (thr:1184-1206, thr:1380-1388).
`task_take` also trusts `TASK_RESULT` to hold a value of the result type: after an abort it holds the report text
(read as text by thr:1192-1197), and `check_result_type` (cg:7464-7475) compares only the type recorded at spawn, so
the text is moved and returned as T (cg:2524-2528). tk emits them only in the wait helper, after `task_join` and the
`status == 0` branch (tk:196-213); but that helper is an ordinary function `(pid: Int, status: Int)`, so V1.13 also
accepts a call with any status. Not reachable from user source with a forged pid (`Task` cannot be built; `wait` is
the only route, tk:158-165).

**`task_slots`** (should be U; finding F5). The template (cg:7367-7373) writes `STATIC_RC` and 8,194 into the 16 bytes
the context reserves in front of the task table (rt:1517: `8 * TASK_SLOT_WORDS + 16`) and returns that address as a
`List[Int]`. Item 0 is the task count (`TABLE_COUNT` thr:57), item 1 the own-fd word (thr:59), items 2.. the 4,096
(pid, record address) pairs (thr:58-60); the length covers the reservation exactly, so bounded reads stay inside it.
What can write it: native `poke` (cg:8195-8207: `checked_index`, then the store) and `swap_item` (cg:8274-8290:
`bounds_check`, then load and store) test the index only; neither tests `STATIC_BIT` or writability, and this static
list lies in writable memory. `poke(task_slots(), 0, n)` sets the count; `swap_item(task_slots(), 3, x)` replaces a
record address that `task_record` then hands to `task_join`, `task_stop`, `task_take` and `discard_record`. Copy-on-
write forms are not affected (`STATIC_RC` is never unique). The only caller reads it (runtime:5824-5833 `task_index`,
from runtime:5836). Reachable only through `std.native` (std bodies and the runtime). Not probed, as asked.

#### Notes on rows kept T

1. `keep_boxed`: `boxable` refuses `Float` only (cg:2097-2103). A `Float2` operand would take `str_q` in `store_from`
   (cg:2828-2831), 16 bytes into a one-word slot of an object sized `first + 8` (cg:2133). Whether a row's type
   variable may bind `Float2` is up to V1.8/§4.2 (safe-ir-rules.md:206-207 does not name builtin operands); no
   emitter of such an IR was found.
2. `sys_sigpipe`: the Bool word itself becomes the signal handler (cg:6303, rt:740 `_signal`). Memory safety holds
   only while Bool words are 0 or 1, which safe-ir-rules §13 item 9 leaves to golden and the fuzzer. Callers pass
   constants (runtime:6500, 6510, 6888, 6890; lib/std/tls_client.zt:2102). Since 055b8fe9 the Linux code branches on
   the word (any non-zero blocks SIGPIPE in the thread, zero drains and unblocks it) and holds for every word; macOS
   still passes it to `_signal`, and `std.process` no longer calls it there.
3. `sys_signal_claim`: any signal number, including the runtime's stop signal, gets the plain pending-bit handler
   (signals.zt:85-110). That breaks `stop` (liveness), not memory. The runtime passes `signal_number(signal)` of the
   `Signal` enum (runtime:10111).
4. The process runtime rows (`run`, `start`, `next_event`, `child_*`, ...) are calls whose operand order and types
   match the runtime declarations, the `checked_*` policy versions included (runtime:9654-9700). Their bodies use
   U:R2 `sys_spawn`, `sys_pipe`, `sys_wait4`, `sys_poll`, `sys_write`, U:R3 `arg_text` and C `poke` (runtime:5990-7330,
   5807); all but `sys_poll`, `sys_write` and `arg_text` are in this slice.

### Class T review, slice g: wasm engine host, web imports, desktop

Tree: main at 923f14ac (branch memsafe-s5-prep). Read only, nothing built
or run. Paths are relative to the repo. "cg" = compiler/codegen.zt, "wn" = compiler/wasm_native.zt, "dk" =
compiler/desktop.zt, "wc" = compiler/wasm_codegen.zt, "wh" = lib/wasm_host.zt, "web" = lib/std/web.zt.

Shared facts used by many rows:

- desktop_* reach final IR only on macos-arm64 without `--session`: zontan.zt:1429 picks `lower_desktop_program`
  (lower.zt:151-155); `desktop_allowed` refuses std.desktop on wasm/web and on Linux without the session
  (zontan.zt:1511-1529). Native dispatch cg:7801-7802 -> `desktop_intrinsic_code` cg:5786-5795 (operands into x0..)
  -> `emit_desktop_intrinsic` dk:2602-2650. No wasm dispatch: a desktop name in wasm would fail the build at the
  generic error wc:2122.
- wasm_* reach final IR only in the engine host program: `engine_image` checks wh with `[native_std()]`
  (zontan.zt:1737) and builds it for native targets only (`engine_problem` refuses wasm family, zontan.zt:1727-1729).
  Native dispatch cg:7817 -> `wasm_engine_code` cg:8440-8484; routines are bound only by `translate_module`
  (wn:1704-1722, labels cg:413-424). In any other build the label stays unbound and the build aborts
  (`label_address`, arm64.zt:324-328). No wasm dispatch (wc:2122).
- web_* (but `web_print`) are wasm-only: `web_import_at` dispatch wc:1752-1753 when `web_imports != NO_WEB` (a
  `--target web` build, wasm_rt.zt:489) -> `web_import_call` wc:2137-2144 (flush, each operand `I32_WRAP_I64`, the
  import, answer `I64_EXTEND_I32_S` or 0); import types all i32 (wasm_rt.zt:179-195, 410). On native they are not in
  final IR: every call sits under `if web_hosted()` or in functions reached only from `start_hosted` (web:338-402,
  636-641, 1445, 1522-1702), and `lower_program` folds `web_hosted()` to false (lower.zt:1637-1650); a stray one
  would fail at cg:8190. Under the wasm engine the same imports bind to `env_web_*` of wh (zontan.zt:1740-1755).
- Engine span test (part 4 step 1, d096102d): `emit_span_test` wn:2143-2150: size = bss word +8 << 16
  (`load_memory_size` wn:2137-2141), refuse unless count <=u size and at <=u size - count; unsigned compares also
  refuse negatives. `emit_words_test` wn:2152-2160 for trace. Refusals trap with exit 134 through `emit_refusal`
  wn:2162-2168. Both are sound only while size <= the 8 GiB reservation (see N1).

| name | native template (file:line) + tests | wasm template (file:line) + tests | operand values reaching memory untested | verdict |
|---|---|---|---|---|
| desktop_close | dk:2638-2640 (window build: `CLOSE_REQUEST` through `desktop.request`, synchronous, dk:893-936) or dk:2645-2646 (x0 = 0); no operands | none (shared facts) | none: no operand | T holds, dk:2638-2646 |
| desktop_front | dk:2622-2623 -> `emit_front` dk:1564-1580 (request, moves the request text into the held slot); no operands | none | none | T holds, dk:1564-1580 |
| desktop_native | not dispatched by either generator | none | - | not in final IR: folded at lowering, lower.zt:1641 (`hosted_branch`, true only under `lower_desktop_program` lower.zt:151-155); every use is an `if` condition (std/desktop.zt:121, 131, 143, 290); a use elsewhere fails the build (cg:8190, wc:2122) |
| desktop_next | dk:2611-2612 -> `emit_next` dk:1356-1452: `branch_unless_writable` dk:1374 (rt.zt:5206-5214: inline, static, other task's shared refused -> NOTHING_YET), length >= 128 dk:1375-1377, then 16 words at record+16 dk:1428-1431; millis any Int (negative waits forever dk:1412) | none | none | now T, dk:1374-1377. Not by a part 4 step: the test came with aad20407 (desktop stage 3 step 2), and the part 4 plan dropped desktop_next as total already (docs/notes/memory-safety.md:1301). F3's desktop_next half (safe-ir-rules.md:938) was written on b29f75ed, which does not contain aad20407 |
| desktop_open | dk:2603-2604 -> `open_shell_once` dk:2662-2668 (atomic swap of one bss word); no operands | none | none | T holds, dk:2662-2668 |
| desktop_page | window build dk:2641-2644: `hand_text_to_request` dk:2652-2660 (`box_inline`, data, length) -> `emit_send_page` dk:2205-2250 reads [data, data + length) only (dk:2218-2223, `utf8_string_into` dk:1794-1810); other builds dk:2645-2646 | none | none | T holds, dk:2218-2223 |
| desktop_press | dk:2616-2617 -> `emit_press` dk:2430-2474: queued path tests end <= `press_room_end()` (dk:2452-2454) before its 3 stores; direct path hands code/flags to CGEvent calls (`post_key` dk:2555-2565) | none | none | T holds, dk:2452-2454 |
| desktop_replace | dk:2613-2615 (`box_inline` x1) -> `emit_replace` dk:2367-2422: pending != 0 dk:2380-2382, length <=u 8192 - end dk:2385-2389, align(24 + length) <=u room dk:2390-2392, then copies `length` bytes dk:2403-2410. Invariant end <= 8192 kept by press dk:2452-2454, replace dk:2392, reset dk:1449-1450, pending cleared by `emit_answer` dk:2343-2345. No fixture or mutant pins the room test (tools/mutants/memsafe_step1.jsonl has no desktop entry; dk:2706-2709 asserts the press arithmetic only) | none | none for memory. `erase` is stored as given (dk:2397) and drives the delete-key loop dk:2509, 2519-2525: a negative value posts about 2^64 keys (hang, not memory); std passes `max(erase, 0)` (std/desktop.zt:434) | now T per part 4 step 1 (d096102d), dk:2385-2392 |
| desktop_status | dk:2626-2629 (`hand_text_to_request`, `STATUS_REQUEST`) -> `emit_status` dk:1636-1779: limit = data + length dk:1658-1662; every byte read is below limit (`text_end_into` dk:1781-1792, entry loop dk:1714-1718) | none | none | T holds, dk:1658-1662 |
| desktop_text | dk:2624-2625 -> `emit_text` dk:1595-1634: `branch_unless_writable` dk:1607, count = min(held length, text length) unsigned dk:1612-1616, copies count bytes into the text | none | none | T holds, dk:1607-1616 |
| desktop_watch | dk:2605-2610 (QoS call, `WATCH_REQUEST`); no operands | none | none | T holds, dk:2605-2610 |
| desktop_who | dk:2618-2621 (`getppid` == launchd, `cset`); no operands | none | none | T holds, dk:2618-2621 |
| desktop_window | dk:2630-2637: width/height into two bss words, text handed over -> `emit_open_window` dk:1955-2096 reads [start, limit) only (dk:2006-2009, start clamped to limit dk:2066-2068); width/height go to AppKit as doubles (dk:1871-1880) | none | none (a negative or huge size is AppKit's input; the template reads no memory with it) | T holds, dk:2006-2009 |
| env_web_focus | an ordinary function of the host program with an empty `{}` Unit body (wh:512), not a builtin: wh is checked as a module (zontan.zt:1737), and body-less builtins are declared only with `module_index == None` (check.zt:186-190, declare.zt:326, 376). Lowered as a root (zontan.zt:1746) and bound to the guest's `web_focus` import | - | none: no body | not in final IR (no `OBuiltin`), wh:512 |
| wasm_call | cg:8479-8483 (x0 export, x1 list) -> `emit_call` wn:1982-2025: traps unless the list has >= 7 items (wn:1990-1992, message wn:2020-2024), loads items 0-6 into x0-x6 and d0-d6 (wn:1998-2000), unknown export -> `brk` (wn:2002-2008). No fixture for the length test (memory-safety.md:1602) | none | every item value: each goes raw into an i32 parameter register, and the guest builds addresses from it with a 64-bit add (wn:902); also the export's arity, see N2 | should be U, wn:1998-2000 with wn:902 |
| wasm_entropy | cg:8468-8478: `getrandom(sp, 8, 0)` into a 16-byte stack slot | none | none | T holds, cg:8468-8478 |
| wasm_instantiate | cg:8479-8483 -> `emit_instantiate` wn:1912-1955 (map 8 GiB + 64 KiB `PROT_NONE`, `mprotect` the globals page and the initial pages, copy data segments, store globals); no operands | none | none from operands; the module's initial page count is not capped, see N1 | T holds (no operand), wn:1912-1955; N1 below |
| wasm_invoke | cg:8479-8483 -> `emit_invoke` wn:1957-1979: export 0 calls `start` (type checked: no parameters, wn:1636-1638), any other value calls `run_test` with x0 = argument (wn:1967-1970), or `brk` when the module has none | none | `argument` when export != 0: passed raw into `run_test`'s parameter, whose type is never checked (wn:1625) | should be U, wn:1967-1970 |
| wasm_put | cg:8456-8467 (`box_inline`, data in x1, x0 at, x2 count) -> `copy_in` wn:2109-2117: span test wn:2111, count <=u text length wn:2112-2114, then `move_bytes`. Fixture `host_put_far` (compiler/wasm_engine_cases.zt:528-529, tests/wasm_engine/expected/host_put_far.stderr); the length test is an expected survivor `copy_in_length_dropped` (memory-safety.md:1600) | none | none while N1 holds | now T per part 4 step 1, wn:2111-2114 |
| wasm_put_byte | cg:8479-8483 (x0 at, x1 byte) -> wn:2118-2123: span of 1, then `strb` at base + at | none | none while N1 holds | now T per part 4 step 1, wn:2120. Not pinned by a fixture: expected survivor `put_byte_span_dropped` (memory-safety.md:1600-1602) |
| wasm_spawn_test | cg:8479-8483 -> `emit_spawn_test` wn:2036-2091: `pipe2` into a 16-byte slot, clone with `SIGCHLD` only, child unmaps the reservation, re-instantiates and runs `invoke(1, index)` (wn:2085-2088) | none | `index`: same path as wasm_invoke's argument | should be U, wn:2085-2088 with wn:1967-1970 |
| wasm_text | cg:8441-8454: `text_span` (wn:2097-2100) before `alloc(count + 16)`, length word set, `copy_out` wn:2101-2108. Fixtures `host_span_past`, `host_span_edge`, `host_module_str`, `host_module_str_wrap` (wasm_engine_cases.zt:524-527, 542-545; expected *.stderr "wasm_text reaches outside the guest memory") | none | none while N1 holds. The bytes are not UTF-8 validated: §5.1's UTF-8 rule, not memory (decoders clamp, memory-safety.md:1919-1920) | now T per part 4 step 1, cg:8444 + wn:2099 |
| wasm_trace | cg:8479-8483 -> `emit_trace` wn:2198-2249: `emit_words_test` wn:2201 (at <=u size, depth <=u (size - at) >> 3), writes min(frames, depth) words at base + at (wn:2219-2240). Fixtures `host_trace_past`, `host_trace_far` (wasm_engine_cases.zt:530-533) | none | none while N1 holds | now T per part 4 step 1, wn:2201 + wn:2152-2160 |
| wasm_wait_test | rt.zt:9283-9298 (`wait4(-1, sp, 0, 0)` into a 16-byte slot), named wn:1721-1722 | none | none (reaping any child is a pid matter, not memory) | T holds, rt.zt:9283-9298 |
| web_apply | not in final IR (shared facts; calls web:638, 1547) | wc:1752-1753 -> wc:2137-2144. JS `applyPatches` lib/web_host.js:199-216 reads count and items inside the list, then `readStr` (web_host.js:49-65) at whatever address a text-slot item holds. Engine: `env_web_apply` wh:469-489 -> `module_str` wh:417-420 at any guest address (span-tested) | text-slot items (`text_slots` wh:442-453): any Int is read as the address of a live text. Reads only, kept inside the wasm memory (typed arrays; engine span test) | should be U, web_host.js:208-215 / wh:478-480 |
| web_event | - | not an `OBuiltin`: an export name (ir.zt:148-150) made by `web_exports` wc:468-490 around `web_event_entry` (web:1764-1770); host text addresses are looked up among texts the module made, else `unreachable` (`inbound_text` web:1752-1762) | - | not in final IR, wc:468-490 |
| web_fetch | not in final IR (call web:1688) | wc:1752-1753 -> wc:2137-2144; host only reads the four texts (web_host.js:315; wh:497-503) | none | T holds, wc:2137-2144 |
| web_focus | not in final IR (call web:1699) | wc:2137-2144; JS `nodes[node]?.focus()` (web_host.js:317); engine no-op wh:512 | none | T holds, wc:2137-2144 |
| web_frame | - | export name with no parameters (wc:461-462), not an `OBuiltin` | - | not in final IR, wc:468-490 |
| web_go | not in final IR (call web:391) | wc:2137-2144; host reads the text (web_host.js:342-350; wh:567-572) | none | T holds, wc:2137-2144 |
| web_hosted | not dispatched by either generator | none | - | not in final IR: folded at lower.zt:1640 (true only under `lower_web_program`, lower.zt:157-161); all uses are `if` conditions (web:338, 350, 366, 380, 391, 402, 636, 647, 651, 1445) |
| web_item_get | not in final IR (call web:1529) | wc:2137-2144, answer sign-extended (wc:2143); host reads the key (web_host.js:326-331; wh:523-532) | none: the answer is a length the guest only passes to `zeroed_str` (web:1528-1531, negative -> None) | T holds, wc:2137-2144 |
| web_item_remove | not in final IR (call web:366) | wc:2137-2144; reads the key (web_host.js:337; wh:550-558) | none | T holds, wc:2137-2144 |
| web_item_set | not in final IR (call web:350) | wc:2137-2144; reads both texts (web_host.js:332-336; wh:546-548) | none | T holds, wc:2137-2144 |
| web_listen | not in final IR (call web:1550) | wc:2137-2144; reads the event text (web_host.js:318-325; wh:491-495) | none | T holds, wc:2137-2144 |
| web_park | not in final IR (call web:1582) | wc:2137-2144; JS throws to park (web_host.js:312-314); engine plays the script (wh:592 on, ordinary checked code); no operands | none | T holds, wc:2137-2144 |
| web_path | not in final IR (call web:380) | wc:2137-2144, answer sign-extended; no operands | none: the answer only reaches `zeroed_str` through `answer_text` (web:1522-1526), whose own row decides a negative length | T holds, wc:2137-2144 |
| web_print | cg:7520-7523, same template as `print` (`rt.print` rt.zt:7602-7614: `box_inline`, length, `out`) | wc:1745-1747, same as `print` (RPrint) | none | T holds, cg:7520 / wc:1745 |
| web_read | not in final IR (call web:1524) | wc:2137-2144. JS writes `answer.length` bytes at text + 16 after testing only the length word (web_host.js:354-358, part 4 step 1); engine `env_web_read` wh:582-589 tests length <= the length word, then `wasm_put` | the text's writability: a static text (data segment, writable linear memory) or a shared one long enough is overwritten | should be U, web_host.js:356-357 / wh:586-587 |
| web_response | - | export name (wc:459-460), not an `OBuiltin`; its entry resolves texts via `inbound_text` (web:1782-1787) | - | not in final IR, wc:468-490 |
| web_send | not in final IR (call web:1702) | wc:2137-2144 (`WEB_SEND` wasm_rt.zt:171, 192; imported only when used, zontan.zt:2598-2602); host reads both texts (web_host.js:359-365; wh:578-580) | none | T holds, wc:2137-2144 |
| web_timer | not in final IR (call web:1694) | wc:2137-2144; two ints (web_host.js:316; wh:505-510) | none | T holds, wc:2137-2144 |
| web_title | not in final IR (call web:402) | wc:2137-2144; reads the text (web_host.js:351-353; wh:574-576) | none | T holds, wc:2137-2144 |

#### Rows that are not T

**wasm_call (should be U).** Operand: any item of `args` outside [0, 2^32), for an export whose parameter at that
position is i32. `emit_call` loads the words raw (wn:1998-2000) and calls the export. The translator keeps i32 values
zero-extended in registers and relies on it: import results are re-zero-extended after the call (wn:802-804), a
function takes its parameters with a plain 64-bit `mov` or `ldr` (`take_params` wn:1576-1600), and `address`
forms base + value with a 64-bit `add` unless the value came from a wrap (wn:902). An item with high bits set, used
by the export as an address (`local.get; i32.load`), reads or writes base + that value, outside the 8 GiB
reservation (RESERVATION wn:123): any mapping of the host. Reach: std-only through std.native, and only the engine
host names it; its one caller `call_export` masks each item with `low_32` and pads to 7 (wh:431-436), so no
current call passes such a value. The export's arity is a second untested fact (N2).

**wasm_invoke (should be U).** Operand: `argument` outside [0, 2^32) with export != 0. `emit_invoke` moves it into
x0 and calls `run_test` (wn:1967-1970); `run_test` is found by name only (wn:1625, no type check, unlike `start`
at wn:1636-1638); the rest is as for wasm_call (wn:902). Reach: std-only; callers pass (START, 0) (wh:39) and the
spawn child's index (wn:2085-2088).

**wasm_spawn_test (should be U).** Operand: `index` outside [0, 2^32). It reaches `invoke(1, index)` in the child
(wn:2085-2088), then the path above. Reach: std-only; its caller `env_spawn_test` (wh:255-257) forwards the guest's
own i32, which the import type check keeps 32-bit (`checked_import_types` zontan.zt:1709-1718).

**web_apply (should be U).** Operand: a text-slot item that is not the address of a live text. JS `readStr` reads
the length word at item + 8 and that many bytes at item + 16 (web_host.js:49-65, called web_host.js:208-215); the
engine route reads the same through `module_str` (wh:417-420, 478-480). What it reaches: other objects' bytes or
freed memory, read as text into the DOM; reads only, bounded to the wasm memory by the typed arrays and by the
engine's span test (no write, no escape from the sandbox). Reach: std-only; std builds the ops from
`text_address` of texts held in `differ.held` or in the tree (web:645-652).

**web_read (should be U).** Operand: a text that is static or shared, with a length word >= the pending answer.
The host writes `answer.length` bytes at text + 16 after a length test only (web_host.js:356-357; engine
wh:586-587 then `wasm_put`, whose span test keeps the write inside guest memory). On wasm a static text lives in the
module's writable data, so the write changes a literal for every later use, and JS's cache of static texts
(web_host.js:54-57, 63) keeps serving the old value; a shared heap text changes under its other holders (value
semantics, not memory). Reach: std-only; the one caller passes a fresh `zeroed_str(length)` (web:1522-1526).

#### Findings outside the operand rule (by reading, not probed)

**N1. The module's initial page count is not capped.** `memory_section` reads the minimum as a LEB128 of up to 35
bits with no bound (compiler/wasm_load.zt:401-405, 130-144). `emit_instantiate` stores it as the page word and
`mprotect`s `GLOBALS_PAGE + pages * 65536` bytes (wn:1926-1931), whereas `emit_grow` caps growth at `MAX_PAGES` =
65,536 (wn:120, 1775-1777). With more than 131,072 pages (8 GiB / 64 KiB) the `mprotect` range runs past the
reservation (wn:1916-1918). Where the next mapping is not adjacent it fails and the engine exits (wn:1947-1955). If
it succeeds, every span test (wn:2143-2150, 2152-2160) accepts spans up to pages << 16, beyond the reservation. A
guest can then reach past it with a 64-bit length word from its memory: `module_str` (wh:419) reads, and
`env_web_read` (wh:586-587) writes host-chosen bytes through `wasm_put`. The wasm_text, wasm_put, wasm_put_byte and
wasm_trace verdicts above hold only while pages <= 131,072. The "page count is current" check of step 0
(memory-safety.md:1526-1528) covers who writes the word, not its bound.

**N2. The arity of `run_test` and of the web exports is not checked.** `translate_module` finds them by name
(wn:1625, 1710-1716) and checks only `start`'s type (wn:1636-1638). `emit_call` always passes 7 registers
(wn:1998-2000) and `emit_invoke` 1 (wn:1967-1970). An export declared with more parameters takes the rest from
leftover registers x7 (and x1-x7 for `run_test`) or from the host's stack above the caller's frame
(`param_offset` = FP + 16 + 8i, wn:289-291, used at wn:1584 and 1597). Those are host words (addresses, among others),
not zero-extended i32 values, so the address path of wn:902 escapes as in the wasm_call paragraph. A hostile
module given to `zontan build x.wasm` (zontan.zt:1732-1761) controls its export types. Zontan-built modules use
the arities of `web_export_params` (wc:456-466).

#### Not checked

- JS behaviour beyond the lines cited (web_host.js is outside the checker); `zeroed_str`, `text_address` and `print`
  templates (other slices); AppKit/CoreGraphics behaviour on odd sizes or key codes; the x86-64 form of the engine
  (`write_x64_executable`, cg:432).
- Nothing was run: N1 and N2 are by reading, with no probe or fixture.

## 6. Second read of the sample

### Class T spot-check, 50 sample rows (independent read, main 923f14ac)

Paths: compiler/ unless shown. cg = codegen.zt, wc = wasm_codegen.zt, rt = lib/runtime.zt, zt = zontan.zt.
"runtime.X" = call to a runtime function whose body is checked as IR (§2 P2/P4); U builtins named when the body uses one directly.
"no wasm form" = name has no branch in wasm `builtin`, falls to the Err at wc:2120-2124 (build error, no code).

| name | native template (file:line) + tests | wasm template (file:line) + tests | operand values reaching memory untested | verdict |
|---|---|---|---|---|
| abs | Float: cg:7921 fabs (register); Int form lowered to helper closures.zt:577 (int_abs, aborts at MIN) via closures.zt:61 | Float: wc:1953 F64_ABS | none | T holds (cg:7921, wc:1953) |
| accept | net_runtime cg:5733 -> runtime.accept_result(listener) rt:4612 (cg:7826); body uses sys_accept | net_builtins wc:1722 -> Err "std.net" wc:1881 | none | T holds (cg:7826, rt:4612) |
| add_carry | carry_code cg:8866 (flags + adcs, register only) | carry_operation wc:2331 (i64 add) | none | T holds (cg:8866, wc:2331) |
| all | lowered: closures.zt:100 is_list_helper -> any_all helper closures.zt:177 | same pass | - | not in final IR (closures.zt:100) |
| append_file | file_runtime cg:5720 -> runtime.append_file_result(path,text) rt:3229 (cg:7722); policy checked_append_file rt:8739 | refused zt:1664 (file_builtins) | none | T holds (cg:7722, rt:3229) |
| append_text | builder_code cg:946: inline fast path tests dst heap+plain (cg:974-977), room (cg:979-981); kernel rt.zt:5246 branch_unless_writable rt.zt:5258 (inline/static/shared), capacity rt.zt:5264,5276; abort on refusal cg:957 | builder_code wc:1638: wasm_rt.zt:1195 writable + capacity, abort wc:1656-1658 | none (memory-safety.md:358) | T holds (rt.zt:5258, wasm_rt.zt:1200) |
| archive_dir | fs_env_routine ir.zt:211 -> runtime.archive_dir_result(root,dir,name,mode) rt:9261 (cg:7731); policy checked_archive_dir rt:9283 | wc:1841 call_runtime same | none (memory-safety.md:1302 "archive_*") | T holds (cg:7731, wc:1841) |
| atan2_float | runtime_routines ir.zt:201 -> cg:7885 call_runtime, stf; runtime.atan2_float(Float,Float) rt:1294 | wc:1939 call_runtime | none | T holds (cg:7885, rt:1294) |
| box_holds | box_code cg:2152: ldr closure+8 (code word every closure has), cmp | box_code wc:423: load(8) cmp | none | T holds (cg:2148-2155, wc:423) |
| bytes_text | made legalize.zt:256; cg:7885 -> runtime.bytes_text(Str) rt:2777 | wc:1939 | none | T holds (cg:7885, rt:2777) |
| ceil | cg:7917 frintp (register) | wc:1953 F64_CEIL | none | T holds (cg:7917, wc:1954) |
| change | lowered: tasks.zt:232 step_code (first operand is Shared by declaration) | same pass | - | not in final IR (tasks.zt:232) |
| crypto_kernels | kernel_bits_code cg:7601: x86 0, macOS const, Linux walks argv/envp/auxv to AT_HWCAP, caches | wc:1806 i64 0 | no operands | T holds (cg:7601) |
| desktop_close | desktop_intrinsic_code cg:5786 -> desktop.zt:2638 (no operand; constant request) / 2645 (0) | no wasm form | no operands | T holds (desktop.zt:2638) |
| desktop_native | folded in `if` conditions lower.zt:1641 (all std uses are `if desktop_native()`); no template either side | none | - | not in final IR (lower.zt:1641) |
| exec | cg:7745 runtime.exec_problem(image,args) rt:3446 then abort; policy checked_exec rt:9550; body uses sys_exec | wc:1851 exec_problem then RAbort | none | T holds (cg:7747, wc:1855) |
| file_sync | renamed lower.zt:1332; file_runtime cg:5721 -> runtime.file_sync_result(File) rt:10880 | refused zt:1660 (file_offset_names) | none | T holds (cg:7722, rt:10880) |
| fold | lowered: closures.zt:100 -> fold_helper closures.zt:175 (also pipelines.zt:215) | same pass | - | not in final IR (closures.zt:100) |
| http_request | net_runtime cg:5736 -> runtime.http_request_result(method,url,headers,body) rt:5756; policy checked_http_request rt:9526 | Err "std.net" wc:1881 | none | T holds (cg:7826, rt:5756) |
| is_none | cg:7674 ldr tag at obj+8; every variant value is an object (heap cg:4201 or static words [rc,tag] cg:4197) | wc:1762 load(8) | none | T holds (cg:7676, wc:1764) |
| le16 | (b,at): word_read_code cg:8922: inline/negative -> stub cg:3897 (register shift), heap at <= len-2 cg:8931-8934, ldrh unscaled; (n): cg:8101 int_bytes_problem unless fits, runtime.int_bytes rt:2726 | wc:2188 abort_on_problem bytes_int_problem / int_bytes_problem, then runtime bytes_int_at rt:2705 / int_bytes | none | T holds (cg:8931-8934, wc:2193) |
| len | List: cg:7927 ldr +8; Str: cg:7940 inline/ascii/str_chars; Map -> len(keys) maps.zt:343; Bytes -> byte_len bytes.zt:52 | List wc:1963 load(8); Str wc:1965 RStrChars | none | T holds (cg:7927/7940, wc:1963/1965) |
| list_dir | fs_env_routine ir.zt:207 -> runtime.list_dir_result rt:3141; policy checked_list_dir rt:8670 | wc:1841 call_runtime | none | T holds (cg:7731, wc:1841) |
| pad_left | lowered: closures.zt:61,208 -> pad_problem + pad_left_text (guarded_routine closures.zt:616) | same pass | - | not in final IR (closures.zt:208) |
| pow_float | runtime_routine ir.zt:263 -> cg:7885 runtime.pow_float rt:948 | wc:1939 | none | T holds (cg:7885, rt:948) |
| random_float | cg:7809 runtime.random_float_value rt:3681, stf | wc:1877 same | no operands | T holds (cg:7809, wc:1877) |
| read_at | renamed to file_read_at lower.zt:1332 (file_function_names lower.zt:1341) | refused zt:1660 | - | not in final IR (lower.zt:1332) |
| read_key | cg:7788 flush + runtime.read_key_value rt:10309 (KeyRead same variants as std.io Key after Bytes erasure, io.zt:11 / rt:10188) | refused zt:1678 | no operands | T holds (cg:7790) |
| read_response_bytes | net_runtime cg:5740 -> runtime.read_response_bytes_result(conn,method) rt:5551 (HttpResponse = HttpResponseBytes after erasure, net.zt:39/54) | Err "std.net" wc:1881 | none | T holds (cg:7826, rt:5551) |
| send_signal | child_runtime cg:5776: child_task_problem abort cg:7821, runtime.child_send_signal(child,signal) rt:7001 | no wasm form (start refused zt:1672) | none | T holds (cg:7821-7823) |
| set_mode | fs_env_routine ir.zt:210 -> runtime.set_mode_result rt:2973; policy checked_set_mode rt:8839 | refused zt:1670 | none | T holds (cg:7731, rt:2973) |
| shr | shift_code cg:8894: const 0..63 or cmp n,63 HI -> abort cg:8908-8911 | shift wc:2376 abort n >u 63 | none | T holds (cg:8910, wc:2379) |
| slice | lowered: List/Str closures.zt:100,61 -> bounded_slice closures.zt:633; Bytes -> bytes_slice bytes.zt:56 | same passes | - | not in final IR (closures.zt:633, bytes.zt:56) |
| split | cg:7878 empty sep -> abort cg:7880-7882, runtime.split_text/split_prefix rt:2076/2080 | wc:1936 abort sep len 0, same runtime | none | T holds (cg:7882, wc:1937) |
| start | child_runtime cg:5768 -> runtime.start_child_result(cmd) rt:6568 (cg:7823); policy checked_start_child rt:9683 | refused zt:1672 | none | T holds (cg:7823, rt:6568) |
| str_slot_order | made maps.zt:522; cg:7885 runtime.str_slot_order(List[Str]) rt:1837 | wc:1939 | none | T holds (cg:7885, rt:1837) |
| sys_access | fs_syscall_code cg:6740 -> path_argument cg:6428 -> path_pointer_a rt.zt:5377 (len 0 refused, last byte must be NUL, boxes inline) | wc:1843 text_span (ptr+16, len) wc:735; host env_access copies via wasm_text, stdlib.zt:53457 | none (part 4 step 2) | T holds (rt.zt:5383-5386, wc:1844) |
| sys_landlock_abi | kernel_layer_code cg:6916: constants (NULL, 0, VERSION); darwin ENOSYS cg:6844 | no wasm form | no memory operand | T holds (cg:6916-6919) |
| sys_prctl | kernel_layer_code cg:6910: option must equal PR_SET_NO_NEW_PRIVS else -22; args 2-4 zeroed | no wasm form | none (part 4 step 3) | T holds (cg:6911-6912) |
| sys_sendto | datagram_syscall_code cg:6611: data boxed, length from text cg:6612-6615; address boxed (box_b), length from text, empty -> NULL cg:sendto_address | Err "std.net" wc:1881 | none (memory-safety.md:1301 dropped as total) | T holds (cg:6612-6615) |
| sys_symlinkat | link_syscall_code cg:6783: second_path_argument x2 + path_argument x0, refusal -22 | no wasm form | none (part 4 step 2) | T holds (cg:6785-6786) |
| task_spawn | made tasks.zt:153; task_builtin_code cg:7322: closure + site + result type to rt.task_spawn, fork failure aborts | Err "std.task" wc:1885 | only operand is the closure | T holds (cg:7322-7333) |
| terminal_hold | terminal_intrinsic_code cg:5835 (ENOSYS unless asm.terminal cg:5828) -> terminal.zt:134: sigaction into own 64-byte frame, bit = 1 lsl (signal mod 64) into 8-byte bss words | no wasm form | none for memory (see note) | T holds (terminal.zt:146-169) |
| trim | cg:7892 runtime.trim_text rt:1646 | wc:1941 | none | T holds (cg:7893, wc:1942) |
| udp_close | renamed lower.zt:1335; net_runtime cg:5743 -> runtime.udp_close_socket rt:4870 | refused zt:1647 (datagram_unix_builtins) + wc:1881 | none | T holds (cg:7826, rt:4870) |
| upper | lowered: runtime_routine ir.zt:256 -> upper_text (closures.zt:96) | same pass | - | not in final IR (closures.zt:96) |
| wasm_entropy | wasm_engine_code cg:8468: getrandom 8 bytes into own 16-byte stack slot | no wasm form (host side) | no operands | T holds (cg:8469-8474) |
| web_park | no native form (Err cg:8190) | web_import_call wc:1752, import wasm_rt.zt:182 params 0 | no operands | T holds (wc:1752) |
| wrapping_mul | cg:8050 shift_add_multiply / cg:8064 mul (register) | wc:2049 I64_MUL | none | T holds (cg:8064, wc:2049) |
| write_executable | write_bytes_code cg:7729: byte_range_problem abort, runtime.write_executable_result(path,bytes) rt:3215; policy checked_write_executable rt:8721 | wc:1838 byte_range_problem abort + same runtime | none | T holds (cg:7729, wc:1839) |

Counts: T holds 42, not in final IR 8, should be C 0, should be U 0, unsure 0.

Runtime bodies using a class U builtin directly (bodies not audited further): accept_result (sys_accept, rt:4612),
exec_problem (sys_exec, rt:3446). No other runtime body above names a U builtin directly.

Notes (no verdict change):

- terminal_hold: `signal` is used as a shift amount mod 64 (terminal.zt:149, 163) and passed to sigaction. A signal
  >= 64 sets the wrong bit of `signal_claimed`, and on a refused sigaction the routine reads its own uninitialised
  frame word at sp+0 (terminal.zt:153). Both stay inside the routine's frame and the 8-byte bss words: wrong state, no
  memory outside an object. std-only (lib/native.zt:61), runtime callers rt:10230, 10247.
- Not in final IR rows are lowered by passes 2/6 of the user program (zt:236-249, `lowering_pass` zt:317). The runtime
  program does not run those passes (zt:555-557); lib/runtime.zt uses none of these names as calls (only Float `abs`,
  which is a template).

## 7. Second read of the 39 rows that part 4 made total

Stage 5 step 0 (2026-12-13, main a6ee11ef). One read-only agent (large tier), given the row names, the class T definition and
where the templates are, forbidden this write-up and the notes. The rows are the 38 marked "now T per part 4" in §5
plus `desktop_next`.

Result: it agrees on 38 and disagrees on 1.

- Agree (class T): the sixteen kernels, the four path and record syscalls of slice d1 (`sys_fcntl_path`,
  `sys_getrandom`, `sys_stat_at`, `sys_write`), `arg_text`, the two `gcm_kernel_*_append`, the eight net calls, the
  four process calls, `desktop_next` and the four `wasm_*` copy and trace rows.
- **Disagree: `desktop_replace` is U** (checked by hand, not probed). `emit_replace` (desktop.zt) takes any byte length
  L of `units`, stores the unit count as `L >> 1` and advances the list end by `24 + L` rounded up to 8. The reader of
  the action list computes the entry's size again from the count. For `L = 1 (mod 8)` that is 8 bytes short, so the
  next entry is read from stale bytes of the list; a text entry made of them can make
  `CGEventKeyboardSetUnicodeString` read past the list. No user source reaches it: a user file cannot import
  `std.native`, and `std.desktop`'s `units_text` passes two bytes per unit. Fix: refuse an odd length in
  `emit_replace`.

The gcm append forms, when `out` is the same object as an input (no such call exists: both std callers allocate `out`
just before): `out` = `src` is correct and safe; `out` = `aad` or `out` = `key` re-reads the length that was just
raised, so unwritten bytes of `out`'s own room go into the tag or the key schedule. The reads stay inside the object's
capacity; the rows stay T.

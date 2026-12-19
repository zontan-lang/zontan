# Handle drop: a `Conn`, `Listener`, `UdpSocket` or `Child` nobody holds gives back what it holds

Status: APPROVED by the user 2026-12-10 (the eleven items of §9, as recommended; item 4 keeps a running child's
input open). Nothing is built. Branch `rust-features` (from main
c0815ae2); the probes ran with the compiler of c0815ae2 on macOS arm64. The user approved the direction on
2026-12-10 (close-on-drop for the four handle types, as `File` already does, taken from Rust's `Drop` for its
sockets; runtime and std behaviour, no syntax, no user-written `Drop`); this note is the design. Reviewed once by a
separate agent, which re-ran the nine probes, re-counted with its own scripts and wrote sixteen probes of its own.
Its findings are worked in, the decisions that changed because of them are marked in §9, and its runs are marked
"review" where they are used. The review's first finding changes the base of the draft: the point at which a value
is dropped is not the same in the optimized and the `--no-opt` build today (§1, §2 point 2). The decisions made while
working the findings in (stage H0, E0247 for `Listener` and `UdpSocket`, the owner in the closed mark, the bars of
§10) were not reviewed again; each stage has its own review.

The question: a `File` whose last copy is gone is flushed and closed. A `Conn`, `Listener`, `UdpSocket` or `Child`
whose last copy is gone keeps its descriptors until the task ends, and no code can reach them any more. Every
function that opens one and leaves through `?` before its `close` therefore leaks it. What should happen when the
last copy goes, and what does that change for programs that compile today?

## Decisions at a glance

| Question | Decision |
|---|---|
| `Conn`, `Listener`, `UdpSocket` | When the last copy is gone the descriptor is closed |
| The point | After the last use, read from the source: the last statement that names the handle or a value that holds it, a field read included. It is the point the `--no-opt` build has today. The optimized build differs today, for `File` too (§1); stage H0 makes it the same for every value that holds a handle, before any socket is touched |
| What drop does not do | It does not speak for the program: no TLS `close_notify`, no removal of a unix socket path, no signal. Those stay with `close`, `close_listener` and `stop`. A TLS connection's session is released and its keys are zeroed |
| `Child` | Never killed by drop, and its pipes stay open while it runs. A child that has exited and has no handle is reaped and stops counting against the 1,024 limit |
| The end of a task or program | Unchanged: descriptors closed, children killed and reaped, as today |
| A closed handle | Each socket handle carries a hidden state with a closed mark and its owner, as `File` does. A second `close` does nothing; any other use in the owning task is `NetOther("<peer>: the connection is closed")`. Today it can write into another connection (§1) |
| `Listener` and `UdpSocket` as text | They lose their text form and `==` (E0247, as `Conn` and `File`): print or compare `listener.port` |
| Tasks | A borrowed handle is never closed under its borrower. The owner's close is held back as today, and today that means until the owner's next `wait` or `stop` (§1); stage H3 makes it the end of the borrowing task |
| Evolution rule | Not met: programs that compile today can print something else (§4). The note asks for the first exception the rule has had (§9 item 1) and measures the reach before anything merges |
| The sharpest case made loud | A socket handle, or a `Result` or `Option` of one, bound to a name that is never read is a compile error: it would be closed as soon as it is opened |
| User-written `Drop` | No. It would run at a point the writer does not write, with effects no `uses` list shows |
| Where the handle-holding idiom goes | A handle that must stay open has a later `close`: the `close` is its last use |
| When | Not in 0.3. After `v0.3.0`, beside the stages of the other two notes |

## 1. What has to be explained

Counts made for this note on 2026-12-10: the 561 distinct Zontan program texts of `bench/results/*.jsonl`, and the
Zontan files of the repository. Counts come from regular expressions over the text unless a line says "read"; the
probes built and ran programs (macOS arm64, optimized and `--no-opt`). Scripts and probe sources are named under
"Sources". The review re-ran p1 to p9 in both builds: every output is the one printed here, except that the port
exhaustion of p2 came at round 16,297 and 16,296 (it depends on the ports in use).

- **The natural form leaks on the error path.** A function that opens a handle, calls functions with `?` and then
  calls `close` leaves the handle open whenever a `?` returns. That is the form the reference itself teaches: the
  UDP example of `zontan doc std.net` (`set_timeout(socket, 2000)?`, `send_to(..)?`, `receive_from(socket)?`,
  `close(socket)`) and the `connect_tls` program of `zontan doc http-client` (`get_item(conn, ..)?` in a loop, then
  `close(conn)`), both read. In the repository's own code outside `tests` (267 files of `lib`, `tools` and `bench`)
  the script finds 39 `let` bindings that open a handle; 4 are not what it looks for (3 calls of a local function
  named `start` in `lib/std/flags.zt`, 1 inside the runtime). Of the 39: 13 have a `?`, `return` or `break` between
  the opening and the first `close`, 21 have no `close` in that function (9 of them hand the handle on: returned,
  stored, given to `serve` or `spawn`), and 5 close with no earlier exit. In `tests`, 89 files import one of the two
  modules and 39 have such a binding: 101 bindings, 70 with an earlier exit, 19 with no `close` there, 12 clean.
  The review's own script, which checks imports and also matches typed bindings and `let x = match ..`, counts 41
  outside tests (18, 19, 4) and 115 in tests (77, 26, 12). The correct form today is a `match` around every call
  between the opening and the `close`.
- **What the leak does to a running program.** A client that asks a silent server and leaves through `?` on the
  timeout (probe p6, descriptor limit 256, both ends in the one process, so two descriptors a round):

  ```
  round 0: Timeout
  round 126: NetOther("127.0.0.1:50707: Too many open files (os error 24)")
  ```

  From round 126 on every answer is the second error, and the first cause is gone from the output. With a limit of
  1,024 the same loop without a timeout fails at round 510; with no limit the machine ran out of local ports at
  round 16,298 (probe p2).
- **What it does to the peer.** A handler that reads a request and returns `Err` through `?` without `close` (probe
  p7): the client's `read_all` gets no end of stream. It waited for its own timeout of one second and printed
  `Timeout`; without a timeout it waits until the server's task ends.
- **A closed handle is not closed.** A `Conn` is its descriptor number and nothing remembers the `close` (probe p5):

  ```
  write after close: NetOther("127.0.0.1:63647: Bad file descriptor (os error 9)")
  first.fd 4, second.fd 4
  write through the closed handle after a new connect: Ok
  the second connection's far side reads: sent through the closed handle
  second after closing first twice: NetOther("127.0.0.1:63647: Bad file descriptor (os error 9)")
  ```

  A write through a closed handle reached another connection, and a second `close` of the first handle closed the
  second connection. A close at drop needs the mark that prevents this, so the note fixes both (§2 point 6).
  `File` has the mark: its writes after `close` are `Other("<path>: file is closed")`.
- **`Listener`.** A unix listener left without `close_listener` (probe p3): the path stays, a second
  `listen_unix(path)` is `AddressInUse`, and a `connect_unix` to it succeeds and waits for an `accept` that cannot
  come. The path also stays after the program has ended.
- **`Child`.** 1,024 children started with `start(command("true", []))`, each handle dropped at once (probe p8): the
  1,025th `start` is `Err("true: cannot start: 1024 children are already running without wait or stop")`. None is
  running; each has exited and holds its slot and its descriptors (two pipes and an exit descriptor) until the task
  ends. Under a descriptor limit of 256, macOS's default, the descriptors run out at start 82.
- **The recorded agent programs do not show the leak.** Three tasks have programs that hold a handle: 022 (60
  texts: 45 with an `accept` loop, 15 with `serve`), 029 and 030 (8 each, all `serve`). All 45 `accept` programs
  call `close` (43 once, one twice, one four times), and none has a `?` or `return` between the handler's start and
  its first `close` (by regular expression). No program calls `start`, `udp_bind`, `connect` or `listen_unix`;
  tasks 021 and 027 use `http_get` and 026 `http_request`, which hold no handle. So this note rests on the probes
  and on the repository's own code, not on agent failures. The tasks are servers whose handler has one exit; no
  task has a client that opens a connection and can fail half way.
- **The point of a drop is the last use, not the end of the block, and a writer can already trip on it.** A `File`
  is flushed and closed after its last use (`docs/bytes.md`; probe p1). A lock taken with `try_lock` therefore ends
  there too (probe p9, both builds):

  ```
  first lock taken: true
  a second File locks the same range while the first is not used again: true
  third lock (the second is still held and used below): false
  ```

  The reference says a lock ends with `close` or the end of the task or program; it does not say this.
- **The two builds do not drop at the same point** (review; probes d1 to d4 and k2, re-run for this revision). The
  `--no-opt` build inserts the drops into the function as it was written. The optimized build first infers
  borrowed parameters, takes structs and lists apart, forwards field reads and keeps fields on a drop
  (`compiler/zontan.zt`, the pass list), and only then inserts the drops. Each line reads a file back after a
  `File` was written and not closed; `[text]` means the `File` was already flushed and closed, `[]` that it was not:

  | Shape | Optimized | `--no-opt` |
  |---|---|---|
  | d1: a `File` passed to a function, read back inside it after the parameter's last use | `[]` | `[text]` |
  | d2: the same through a recursive callee | `[]` | `[text]` |
  | d2: `Holder { file, name }`, `name` read later | `[text]` | `[]` |
  | d2: `[create(path)?]`, the list's `len` read later | `[text]` | `[]` |
  | d3: a struct holding the `File`, only its label read later | `[text]` | `[]` |
  | d4: a holder returned by a function, one field read twice, the file read between | `[text]` | `[]` |

  The optimized build keeps a handle longer than its last use when it was passed to a function (the caller frees it
  after the call returns), and frees it before its holder's last use when the holder was taken apart. A field read
  is no use there: for `listener.port`, a sleep of one second, `listener.port` again, the optimized code reads the
  port once and frees the listener before the sleep (k2, read in the output of `zontan ir`). The sentence of
  `docs/bytes.md` ("a `File` is dropped after its last use") is true of the `--no-opt` build only. The repository's
  tests run in both builds against one expected output, and the fuzzer compares the two builds; neither has seen
  this, because no test observes the point and the fuzzer generates no `File`.
- **With tasks, an owner's close waits for the owner's next `wait`.** [concurrency](../concurrency.md)
  "Descriptors" says an owner's `close` is held back until every task spawned while the descriptor was open has
  ended. The close is in fact done only in the owner's next `wait` or `stop` (`rt.settle_closes` is called from
  those two; review, probes t1 to t3, re-run), and "spawned while it was open" covers a task that captured nothing:

  ```
  right after the owner's close, a task that captured nothing still runs: Timeout
  the task ended 200 ms ago, nobody waited: Timeout
  after wait: end of stream
  ```

  A server that spawns a task for each accepted connection and never waits keeps every descriptor and every peer
  waiting, with a `close` on both sides (t2: the client's `read_all` is `Timeout` in all three rounds). That is so
  today and no drop changes it. A `File` captured by a task keeps its lock the same way (t3).

## 2. The rule

```
fn ping(port: Int) -> Result[Str, NetError] uses net {
    let conn = connect("127.0.0.1", port)?
    set_timeout(conn, 5)?
    write(conn, "ping")?
    let reply = read(conn)?      // a Timeout leaves here: conn has no copy left and is closed
    close(conn)
    Ok(reply)
}
```

1. **`Conn`, `Listener`, `UdpSocket`.** When the last copy of the handle is gone, its descriptor is closed, on
   every path (`?`, `return`, `break`, the end of the function, a struct or list that held it being freed). A
   handle that was closed by hand is left alone.
2. **The point is read from the source and is the same in every build.** A handle, and any value that holds one, is
   dropped after the last statement that names it. Reading a field of it is a use. A handle passed to a function
   that its caller does not name again belongs to that function, which drops it after its own last use. This is
   what the `--no-opt` build does today. For a value whose type is or holds a handle (`File` included) the
   optimized build is made to do the same: such a parameter is never inferred borrowed, such a struct or list is
   never taken apart, a field read of it is not forwarded past its drop, and the path that frees a value while
   keeping one of its fields runs the drop action. Values that hold no handle keep every optimization: when they
   are freed cannot be observed. This is stage H0, on `File` alone, before any socket changes. If H0 misses its
   bars, the rule that can be promised instead is weaker and goes back to the user: "closed at some point after the
   last call that takes the handle; only such a call keeps it open; the point may differ between builds", and no
   test may then observe the point.
3. **Drop closes the descriptor and says nothing for the program.** A TLS connection gets no `close_notify`; a unix
   listener's path is not removed (`close_listener` removes it). No drop can fail, wait or abort. What the
   connection held inside the program is given back: a TLS connection's session and pending record are released and
   its keys zeroed, as `close` does. What the peer sees is what it sees when the program dies with the connection
   open: the stream ends. A peer cannot always tell that from a complete conversation: on plain TCP `read_all`
   returns what arrived (review, e7), and this language's own TLS `read` returns `""` for a socket closed at a
   record boundary as it does after `close_notify` ([tls](../tls.md)). A protocol that needs to know frames its
   messages. `close_notify` is left out of the drop because it is a write that can wait five seconds at a point
   the writer did not write, not because the peer could tell the difference.
4. **`Child`.** A drop never kills a child, never closes its pipes while it runs and never waits. If the child has
   already exited, the drop reaps it and frees its slot and descriptors. If it still runs, the drop marks it as
   having no handle; it stays the task's child, counts against the limit and is killed when the task ends, as
   today; once it has exited, the next `start` in that task reaps it. Consequences that are stated in the
   reference: input given with the command (`stdin`, `start_with_input`) is written only by `wait` and
   `next_event`, so a running child whose handle is gone never receives it and never sees its end; the limit of
   1,024 is the program's, while a task reaps only its own children; a reaped child's pid can be given to another
   process, so a pid kept as a number is not a handle.
5. **The end of a task or program is not a drop** and does not change: the task's descriptors are closed, its
   children killed and reaped, a `File` flushed. An abort, `exit` or `stop` discards the heap without dropping
   anything, as today.
6. **A handle knows that it is closed, and who owns it.** A `Listener` and a `UdpSocket` get a hidden state, and
   `Conn`'s hidden state grows, to hold a closed mark and the owning task, the two words `File` keeps. All copies
   of a handle are one object (a handle cannot be built or have a field assigned, E0247 and E0234), so the mark is
   shared. In the owning task: `close`, `close_listener` and the drop set the mark; a second `close` does nothing;
   `read`, `write`, `accept`, `set_timeout` and the other functions on a closed handle return
   `NetOther("<peer>: the connection is closed")` (`the listener is closed`, `the socket is closed`). In a task
   that borrowed the handle nothing changes: its `close` hides the descriptor from it and sets no mark, and it does
   not look at the mark, so an owner's close does not reach it (`tests/net/lent.zt` keeps its output).
   `start_tls(conn, host)` that succeeds marks the handle it was given as handed over: the returned `Conn` owns the
   descriptor, a `close` of the old handle does nothing and another use of it is
   `NetOther("<peer>: the connection was given to start_tls")`. After a failed `start_tls` the old handle is what
   it was, as today.
7. **`Listener` and `UdpSocket` have no text form and no `==`.** With a hidden state they follow `Conn` and `File`:
   `"${listener}"` and `listener == other` are E0247 with the text "print `listener.port`" (`compare`). Today both
   compile and print `Listener { fd: 3, port: 8080 }`. `Child` is not changed: its `state` field stays readable
   and printed, as it is today, and the "no handle" mark lives in the runtime's own cell for the child.
8. **Tasks.** A handle a running task captured is not closed under it: the owner's drop goes through the same
   held-back close as the owner's `close`. A task never drops a handle it borrowed; a handle a task opened is
   closed at the latest when the task ends. `serve` closes each connection after its handler, as today. Until
   stage H3 the held-back close happens at the owner's next `wait` or `stop` (§1), for a drop exactly as for a
   `close` today. H3 moves it to the end of the last task that could use the descriptor.
9. **A handle that must stay open has a later use.** `let listener = listen(host, port)?` followed by code that
   never names `listener` again releases the port at once. A program that holds a port, or keeps a peer waiting,
   says until when: `close_listener(listener)` at that point is the last use.
10. **No `Drop` for user types.** Only the runtime's own handles have a drop action. The action runs in functions
    whose `uses` list may not name `net` (a function that is only passed a struct holding a `Conn` closes it when
    it is the last holder); `File` is the precedent, and the action can do nothing but give a resource back.

**What the rule buys** ([direction](../direction.md) §6.4, "What a rule must buy"). It removes a rule the writer has
to know today ("close on every path, `?` included") and adds one ("a handle nobody names again is closed"). For the
runner: a long-running program's descriptor count follows the handles it still holds, not the number of errors it
has seen. For a program whose tasks borrow handles this holds only from stage H3 on.

## 3. Diagnostics

One new check, in the checker, with the next free code:

```
let listener = listen("127.0.0.1", port)?
do_work()

error[E02xx]: `listener` is never used, so the listener is closed as soon as it is opened (§9)
  call `close_listener(listener)` where it should stop listening, or write `let _ =` to close it at once
```

It fires for a name that the function never reads and whose type is `Conn`, `Listener`, `UdpSocket`, or a `Result`
or `Option` of one, bound by a `let` or by a pattern (`Ok(conn) =>`). `_` stays the way to discard. It does not
fire for a `Child` (an unused `Child` keeps running, which is a meaning), for a `File` (creating and closing a file
is a meaning), for a parameter (the caller gave it away), for a field, or for a type that holds a handle. No `fix`:
the two rewrites mean different things. Counted over what exists: 0 of the 71 `let` bindings of a handle in the 76
recorded programs (all listeners; the 45 `accept` sites are `match` arms that read their connection), and 1 in the
repository: `let waited = accept(listener)` in `tests/net/threads.zt`, a `Result[Conn, NetError]` that is never
read, which the draft's check would have missed and this one reports. A check with no hit in recorded programs has
precedent (E0251, E0252), and the evolution rule asks for the loud form where a meaning changes. The check catches
the shape where the compiler can be sure a handle was held for effect; a handle used once and then held
(`print(listener.port)`, then work) it cannot tell from ordinary code.

E0247 gains the two texts of §2 point 7. Run-time texts: the three "is closed" messages and the `start_tls` message
of §2 point 6. The text of the child limit does not change.

## 4. What changes for programs that compile today

The evolution rule ([direction](../direction.md) §6.4): a change "may make more programs compile, or turn an abort
into a result; it never changes what a program that compiles and runs today prints", and any other change turns
the old form into a compile error. The Int `sum` change that the rule names is its precedent, not an exception to
it: every program that runs today prints the same after it. No exception has been granted so far. This change
would be the first, and it has the shape of the rule's own counterexample (old code compiles with a new meaning and
no diagnostic). `std.net`, `std.process` and `std.fs` are `stable` in the README, whose text lets only `preview`
interfaces change. Every way a program that compiles today can behave differently:

| Today | After | Who notices |
|---|---|---|
| A handle left on a path stays open until the task ends | Closed after its last use | The peer: end of stream, or a reset, instead of silence (p7 prints `""` at once in place of `Timeout`) |
| A loop that leaves handles runs out of descriptors or ports | It keeps running | The program: `Too many open files` no longer comes (p6, p2) |
| A TCP `Listener` or a `UdpSocket` not used again keeps its port | The port is free | A later `listen` on it succeeds where it was `AddressInUse`; a `connect` to it is `Refused` where it waited; a client still waiting in its queue is reset (review, e8) |
| A unix `Listener` not used again accepts connections | The path stays and nothing listens | `connect_unix` is `Refused` where it waited; `listen_unix` is `AddressInUse` as before |
| A reply written, the handle left, the peer's request not fully read | The close can turn into a reset, and the peer gets `Closed` in place of the reply (review, e7: 5 bytes lost) | The peer of a handler that answers early (a 400 or 413) and returns. An explicit `close` does the same today |
| A `serve` handler's connection ends when the handler returns | It ends after the handler's last use of it | A peer that sees the end before the handler's remaining work |
| A handle bound to a name and never read holds its resource | Compile error (§3) | The writer, at `zontan check` |
| `"${listener}"`, `listener == other`, the same for a `UdpSocket` | Compile error E0247 | The writer, at `zontan check` |
| Descriptor numbers grow while handles leak | Numbers are reused | A program that prints `conn.fd` |
| A use after `close`: `Bad file descriptor`, or another connection | `NetOther(".. is closed")` | A program with that bug (p5) |
| After `start_tls`, `close` of the old handle closes the socket and `write` to it sends plain text | `close` does nothing, `write` is the hand-over error | A program that keeps using the old handle |
| The 1,025th `start` after 1,024 exited, unwaited children is `Err` | `Ok` | A program that never waits (p8) |
| An exited, unwaited child stays a zombie, its pid taken | It is reaped, the pid can be reused | A program that kept `child.pid` and signals it by number |
| A `File` in the optimized build: flushed late when passed to a function, early when its holder was taken apart (§1 table) | Flushed at the `--no-opt` point | A program that reads a file back, or takes a lock, while a `File` on it is unclosed |

Not changed: what any function returns on an open handle in its owning task, what a borrowing task sees, the end of
a task or program, a program that closes every handle it opens. The idiom that breaks without a diagnostic is "used
once, then held": a listener whose port is printed and which is then kept only to hold the port; a connection
accepted and kept only so that the peer waits. Such a program compiles and the handle closes early. The repository
has one: `hold_listener` in `tests/net/threads.zt` uses its listener once and then spins, so that the line "stop
closes the listeners of the stopped task" would go on printing `true` while testing nothing (review). The reach is
not known from text alone, so H0 and H1 each start with a scratch build that runs every test of the repository in
both builds and the 76 recorded programs of tasks 022, 029 and 030 against their hidden tests; every output or
compile result that differs goes to the user. The recorded programs all close by hand or use `serve`, so they can
show a regression and cannot show the reach.

The release that carries H0 or H1 names the change under "breaking changes" in its notes, with the table above.

## 5. What does not change

- **`File`.** Its drop, its flush and its abort on a failed flush stay. In the optimized build the point of its
  drop moves to the one `docs/bytes.md` states (§2 point 2). Its lock rule is written down (§8).
- **`close`, `close_listener`, `stop`, `wait`.** Same signatures, same effects; `close` of a TLS connection still
  sends `close_notify`.
- **Programs without the two modules.** A program that imports neither `std.net` nor `std.process` gets no new
  code: the hooks are optional runtime roots, as `file_dropped` is. A program that imports neither those nor
  `std.fs` builds to the same bytes as on main.
- **wasm and web.** They have no sockets, no processes and no `File` drop action.
- **The public fields.** `Conn { fd, peer }`, `Listener { fd, port }`, `UdpSocket { fd, port, peer }`,
  `Child { pid, state }` read as before. A `Listener` is no longer two plain words, so a `List[Listener]` holds
  references.
- **The task-child gap** (a child started in a task can outlive `main`, 11 runs of 200, open): the drop adds no
  path that kills and removes none. A child without a handle stays in the table that the end of the task walks.

## 6. Alternatives

| Alternative | Why not |
|---|---|
| Leave it: `close` on every path is the writer's job | The reference's own examples do not do it (§1), and the correct form is a `match` around every call between the opening and the `close` |
| A compile error when a handle can leave a function unclosed (a must-close type) | A rule on every function that touches a handle, with an answer needed for handles in structs, lists and captures. It asks the writer to be careful; direction §6.4 keeps such a rule only for a guarantee |
| `defer close(conn)`, or a `with` block | New syntax in a frozen grammar, and one more thing to forget |
| Close at the end of the block that bound the handle (Rust's point) | A second lifetime rule beside "after its last use", work in the reference-count pass, and it keeps values alive that in-place updates want dead. `File` would have to move with it, and a program that writes a `File` and reads the path back without `close` (p1) would read less |
| Leave the point to each build and promise only "after the last call that takes the handle" | The fallback of §2 point 2. A close is seen by a peer, so the two builds would print different things; a program that works under `--no-opt` and fails optimized is the hardest kind to debug; a later `listener.port` would not keep a listener open; and no test could pin the point |
| Make every value's drop point the same in both builds | Borrowed parameters and taking structs apart are where much of the optimized build's speed comes from, and for a value that holds no handle the point cannot be observed |
| Drop does everything `close` does (`close_notify`, the unix path) | `close_notify` is a write that can wait five seconds at a point the writer did not write, sent on what is mostly an error path. Removing a path at that point can remove a path another program has since bound |
| Drop resets the connection, so that no peer can take a cut stream for a complete one | It would throw away data the peer has not read yet, also on the path where the program was done and only left out the `close` |
| Remove a unix listener's path when the program ends | A program killed by a signal leaves it anyway, and `listen_unix` already says what to do with a stale path. Trigger: a library or task that loses rounds to it |
| Drop kills the `Child` (what `stop` does) | `start(server)?`, then talking to the server over a socket, would kill the server at once. A child is useful without its handle; a socket is not. Rust does not kill on drop either |
| Drop closes a running child's pipes | The child's next write would be `SIGPIPE`: a kill by another name |
| Drop closes the child's input (`close_input`) | The review recommends it: nobody can write to that pipe again, and a child that reads its input to the end waits until the task ends. Not taken: an end of input is a statement to the child, as `close_notify` is to a peer; programs that take the end of their input as the order to shut down (helper servers do) would be stopped by a drop; and with text still to deliver the child would see a cut input as a complete one. `close_input(child)` before the handle goes says it. Trigger: a recorded program whose child waits on an input nobody holds |
| Reap only in the sweep of the next `start`, nothing at drop | Simpler, and the drop of a just-started child finds it running anyway (review). Kept at drop as well: the table is the program's, so a task that does not call `start` again would hold the slots of its exited children against every other task |
| Nothing for `Child` | The slot and descriptors of each exited child stay until the task ends (p8); under macOS's default limit that is 82 children |
| No closed mark; close the number | An explicit `close` followed by the drop would close the number twice, and the second close can hit a connection opened in between (p5) |
| A mark without the owner | Either a borrower's `close` would close the handle for its owner, or an owner's close would end a borrower's use; `tests/net/lent.zt` expects neither |
| Keep the text form and `==` of `Listener` and `UdpSocket` over their public fields | A third kind of handle beside "no text form" (`Conn`, `File`) and "everything printed" (`Child`). The loud form is allowed by the evolution rule and names the rewrite |
| `Closed(..)` for a use after `close` | `Closed` means the peer went away, and programs retry on it. A use after `close` is the program's own mistake; `File` answers `Other` for it |
| No new diagnostic | The shape it catches changes meaning silently, which is what the evolution rule exists to prevent |
| The diagnostic for every unread binding | Rejected in direction §6.4 (`let` is how a value is discarded) |
| A user-written `Drop` | It would run after the last use, a point the writer does not write; its effects would appear in no `uses` list; an abort inside it would have no call site |
| Keep the old behaviour behind a build switch | A second semantics (direction §6.4) |

## 7. What changes where

| Place | Change |
|---|---|
| `compiler/rc.zt` (`infer_borrowed_params`), `compiler/scalarize.zt`, the read-forwarding pass, `compiler/drop_keeping.zt` | H0: a value whose type is or holds a handle is left out of each (§2 point 2) |
| `compiler/codegen.zt` `drop_keeping_code` | H0: this path frees a value without `gen_drop`. Today `Ok(conn.peer)` as the last use of a `Conn` goes through it in the optimized build (review, k1), so a hook placed only in `gen_drop` would be skipped there |
| `tools/fuzz.zt` | H0: programs with a `File` in a struct, in a list, passed to a function and captured, each read back, so that the two builds are compared on the drop point |
| `lib/std/net.zt` | A hidden `state: List[Int]` on `Listener` and `UdpSocket`; the closed mark and the owner in `Conn`'s hidden state |
| `compiler/body.zt` | The hidden-field filter is one name on one type today (`HIDDEN_CONN_FIELD` for `Conn`); it becomes a list over the three types. E0247 for the text form and `==` of `Listener` and `UdpSocket`. The check of §3 |
| `compiler/codegen.zt` `gen_drop` | Beside `close_file`: a call to an optional runtime root for the three socket types and for `Child` |
| `compiler/zontan.zt`, `lib/runtime_roots` | Four optional roots (`conn_dropped`, `listener_dropped`, `udp_dropped`, `child_dropped`), each tied to the builtins that make the handle |
| `lib/runtime.zt`, sockets | The roots; the mark set by `close_connection`, `close_listener_socket`, `udp_close_socket`; the "is closed" answer, behind the owner check, at the head of each function on a handle; the 11 places that build a `Conn`, `Listener` or `UdpSocket` (review: counted); the places that close by number and must go through the mark (`serve_one`, `connect_tls_result`, `connected`); `start_tls_result` and `connect_tls_result`, which build a second `Conn` on one descriptor and must hand it over |
| `lib/runtime.zt`, `lib/std/tls.zt`, the hook table of `compiler/ir.zt` | The five places that tell a plain connection from a TLS one by `conn.tls.len()`, which a closed word in that list would change; a second TLS hook that releases the session and the pending record and zeroes the keys without `close_notify`, for the drop |
| `lib/runtime.zt`, children | A "no handle" word in the runtime's cell for the child (`ChildIo`), not in `Child.state`, which is freed with the handle and is readable by programs; the reap at drop; the sweep in `started_child`, one `wait4` without waiting for each running child of the task that has no handle |
| `compiler/threads.zt`, `compiler/rt.zt` | H1 and H2: nothing. The roots call `sys_close`, which goes through `rt.close_owned` in a thread program; the review read that path and found no double close and no use after close. H3: where held-back closes are done (§10) |
| `tests/fs` | H0: `drop_point.zt`, the shapes of d1 to d4 with one expected output for both builds |
| `tests/net` | `dropped.zt`: the loops of p2 and p6 under a low descriptor limit, the peer of p7, p5's cases, a handle in a struct and in a list, a handle passed to a function, a captured handle dropped by its owner, a `start_tls` hand-over and a failed one, p8 past 1,024, a running child whose handle is gone. `threads.zt`: `hold_listener` gets a `close_listener` after its loop so that its line still tests the stop. `tests/errors`: the diagnostic and the two E0247 texts |
| `lib/doc/std.net.md`, `std.process.md`, `std.fs.md`, `http-client.md`, `docs/concurrency.md`, `docs/net.md`, `docs/tls.md`, `docs/bytes.md`, README, release notes | §8 |
| SPEC §3, §9 | §8 |
| Seeds | No refresh: `compiler/` opens no socket, and old seeds still compile it |

## 8. SPEC and reference text

SPEC §3, the sentence on handles, gains `UdpSocket` and `Child` in its list (they are missing today) and:

> A handle is dropped after the last statement that names it or a value that holds it, in every build.

SPEC §9, at the row of `std.net`:

> A `Conn`, `Listener` or `UdpSocket` that is no longer used is closed. To keep one open, use it later: its
> `close` is the last use.

`zontan doc std.net`, a new bullet under TCP:

> A handle whose last copy is gone (after its last use, on every path, `?` included) has its descriptor closed.
> Nothing is said to the peer: a TLS peer gets no `close_notify`, and a unix listener's path stays; `close` and
> `close_listener` do those. After `close`, a second `close` does nothing and every other function returns
> `NetOther("<peer>: the connection is closed")`. A handle that must stay open (a port held, a peer kept waiting)
> needs a later use: put its `close` where it should end. A reply written just before the handle goes can be lost
> if the peer's request was not read to its end, as with `close`.

`zontan doc std.process`, in the bullet on a child's owner:

> A `Child` whose last copy is gone is not killed and keeps its pipes while it runs; input given with the command
> that `wait` or `next_event` has not written yet is never written. Once it has exited it is reaped and no longer
> counts against the limit; its pid can then belong to another process.

`zontan doc std.fs`, the bullet on locks, which writes down what p9 shows today:

> A lock ends with `close`, with the `File`'s last copy (after the last statement that names the `File`), or with
> the task or program. To hold a lock across work, `close` the `File` after the work.

`docs/concurrency.md` "Descriptors": "closed when the task ends" becomes "closed when its last copy is gone, at the
latest when the task ends"; "held back until every task spawned while it was open has ended" gains what is true
today, "and is then done at the owner's next `wait` or `stop`", until H3 changes it. `docs/tls.md`: the hook table
gains the hook without `close_notify`, and the `close` bullet says that a dropped connection sends none.
`docs/bytes.md`: the sentence on a `File`'s drop names the rule of §2 point 2. The two reference examples of §1
stay as they are: with the drop they are correct.

## 9. For approval

1. **The first exception to the evolution rule**, for the changes of §4, in modules the README calls `stable`.
   Programs that compile today can behave differently, in the ways the table lists; two shapes become compile
   errors and one ("used once, then held") changes silently. H0 and H1 report every test and recorded program
   whose result differs before they merge, and the release notes carry the table. Changed after review: the draft
   called the Int `sum` change a precedent for an exception (it is the precedent for the rule), and its table
   lacked seven of the fourteen rows and had the unix listener wrong.
2. **`Conn`, `Listener`, `UdpSocket`: the descriptor is closed when the last copy is gone, after the last statement
   that names the handle or its holder, at the same point in both builds; `File` is moved to that point in the
   optimized build first** (§2 points 1 and 2, stage H0). Changed after review: the draft took "after its last use"
   as given; the two builds differ today. If H0 misses its bars, the weaker promise of §2 point 2 comes back to
   the user before H1 starts.
3. **Drop closes the descriptor and says nothing for the program**: no `close_notify`, no removal of a unix path;
   a TLS session is released and its keys zeroed (§2 point 3). Changed after review: the draft released nothing
   (every dropped TLS connection would have kept its session and keys), and it claimed that the peer can tell a
   drop from a `close`.
4. **`Child`: never killed, pipes kept while it runs, reaped once it has exited** (§2 point 4). This is less than
   "as `File` does" and less than `stop`; the reason is the helper server of §6. Changed after review: the mark
   lives in the runtime's cell, and the three consequences are written into the reference. Not changed against the
   review: it recommends closing the child's input at drop; §6 gives the reasons for leaving it open.
5. **The closed mark with its owner**: in the owning task a second `close` does nothing and any other use of a
   closed handle is `NetOther(".. is closed")`; a borrowing task sees no change; a `start_tls` that succeeds hands
   the descriptor over, one that fails leaves the handle (§2 point 6). **`Listener` and `UdpSocket` lose their text
   form and `==`** (§2 point 7). Changed after review: the owner, the failed `start_tls` and the text form were
   not decided in the draft.
6. **The end of a task or program stays as it is** (§2 point 5); a unix path is not removed there either.
7. **One new compile error** for a socket handle, or a `Result` or `Option` of one, bound by a `let` or a pattern
   to a name that is never read (§3). It ships in H1, with the change it guards. Changed after review: the draft
   covered only a `let` of the bare handle and came in a later stage.
8. **No user-written `Drop`** (§2 point 10).
9. **The reference says where a `File` lock ends** (§8). Changed after review: the wording follows item 2, since
   "after its last use" is true of one build only until H0.
10. **Tasks: H1 leaves the owner's held-back close where it is today, at the owner's next `wait` or `stop`, and
    the reference says so; stage H3 moves it to the end of the borrowing task** (§2 point 8). New after review. A
    server that spawns a task for each connection and never waits gains nothing from H1; it leaks today with a
    `close` on both sides. H3's design is written into [d1-threads](d1-threads.md) and reviewed before H3 starts.
11. **Stages H0 to H3 after `v0.3.0`.** Nothing in 0.3's locked list changes. Changed after review: H0 is new, the
    diagnostic moved into H1, H3 is the task stage, and the bars were rewritten.

Expensive to reverse: item 2, because programs will stop writing `close` on error paths and then depend on the
drop and on its point; item 3 in one direction (adding `close_notify` or the path removal later changes what peers
and the file system see, taking them away later breaks programs that relied on them, so the smaller action is the
one to start with); item 4 likewise (a drop that kills, or that ends the input, could not be taken back). Cheap to
change later: the texts of item 5, the diagnostic of item 7 (removing an error only makes more programs compile).

## 10. Stages

| Stage | Content | Bars | Model |
|---|---|---|---|
| H0 | The drop point of a value that holds a `File`, the same in both builds: the four optimizer exclusions and the keeping-drop path of §7, the fuzzer's `File` programs, `tests/fs/drop_point.zt`, `docs/bytes.md`, SPEC §3, the lock bullet | (0) first, a scratch build: every test of the repository in both builds; each output that differs from main is listed and decided by the user; (1) `drop_point.zt` (d1 to d4, k2 with a `File`) prints today's `--no-opt` output in both builds on the three native targets; (2) the fuzzer with its `File` programs, seeds 1 to 5 with 200 cases, finds no difference between the builds, and finds one when an exclusion is switched off by hand; (3) the compiler's self-build and every `bench/perf` program that opens a `File` take at most 1.01x the instructions of main; (4) a program that does not import `std.fs` builds to the same bytes | large high |
| H1 | The three socket handles: hidden state with mark and owner, the three roots, `gen_drop`, the hand-over in `start_tls` and `connect_tls`, the TLS hook without `close_notify`, the "is closed" answers, E0247 for the text form, the diagnostic of §3, `tests/net/dropped.zt`, the reference and SPEC text | (0) first, the scratch build of H0 bar 0 again, with the 76 recorded programs of 022, 029 and 030 against their hidden tests and `zontan check --json` over every Zontan file of the repository and every recorded program; each difference is listed and decided by the user; (1) p2's loop runs 100,000 rounds and p6's client, against a server that closes what it accepted, 2,000 rounds, under a limit of 64 descriptors; p7's client reads the end of the stream at once; three native targets, both builds; (2) `dropped.zt` prints from the peer between two statements of the dropping function and has one expected output for both builds; (3) `tests/net/lent.zt`, `lent_files.zt` and `serve.zt` keep their outputs, and `threads.zt` keeps its output with the `close_listener` added to `hold_listener`; (4) p5 prints the "is closed" text and the second connection stays whole; (5) a program that imports neither module builds to the same bytes as after H0; (6) `bench/perf/http`, `http_server`, `http_unix` and `datagrams` take at most 1.01x the instructions of H0; (7) 10,000 TLS connections opened and dropped in one task: the resident memory after the last 1,000 is at most 1.05x that after the first 1,000, and the last 1,000 handshakes take at most 1.1x the time of the first; (8) a new stress case, `serve` with 1,000 clients that each cut their connection half way: no "is closed" answer and no reply on a wrong connection | large high |
| H2 | `Child`: the "no handle" word, the reap at drop, the sweep in `start`, the reference text | p8 runs 5,000 starts under a limit of 256 descriptors; a running child whose handle is gone still runs after 1 s and is gone when the task ends; `tests/net/process*.zt` and `child_pipes.zt` keep their outputs; the loop of the task-child gap runs 1,000 times on main and on the branch on one host, and both counts are reported; the stage's reviewer reads that no path that kills was added or removed | large high |
| H3 | Held-back closes are done when the last task that could use the descriptor has ended, not at the owner's next `wait`. Design first, as a section of [d1-threads](d1-threads.md), reviewed, then the user's approval | t1 and t2: the peer reads the end of the stream within 100 ms of the borrowing task's end with no `wait` in the owner; t3: the lock is free then; `tests/net/lent*.zt` and `threads.zt` keep their outputs; the thread stress suite; further bars come with the design | large high |

Each stage is reviewed by a separate agent and verified on the three hosts. A missed bar is reported with its
cause and decided by the user. The two instruction bars (H0 bar 3, H1 bar 6) are a tolerance, not a prediction:
nothing was measured that says the cost stays under them.

## 11. Not measured

- Nothing was built. Every socket result in this note comes from a program with an explicit `close` standing in
  for the drop; the build differences come from `File` runs and from the optimized code printed by `zontan ir`.
- That the `--no-opt` point is "after the last statement that names it" in every shape. It is in the
  shapes of d1 to d4 and p1; H0 bar 2 is the general check.
- The cost of H0: how much the optimized build loses when values that hold a handle keep owned parameters and
  stay whole. Not measured; H0 bar 3. Whether the runtime's own functions are always built optimized, which
  decides the point inside them, was not checked.
- How many existing programs hold a handle for effect after its last use, or print or compare a `Listener`. Text
  cannot show either; bar 0 of H0 and H1 does.
- The cost of the hidden state: one small list for each `Listener`, `UdpSocket` and plain `Conn`. Not measured;
  H1 bar 6. The review's one figure: a connect, accept and two closes take 2.3 µs of user time on this host (e2).
  Since every copy of a handle is one object, a plain hidden word written in place would do without the list; H1
  takes it if bar 6 is missed.
- Whether writers leak handles. The recorded programs do not (§1): their tasks are servers with one exit per
  handler. The evidence is the repository's own code and the reference's examples. No eval task has a client that
  can fail between `connect` and `close`; none is proposed here, since the change removes the rule instead of
  teaching it.
- The counts of §1 come from regular expressions over `let` bindings; a handle bound by a `match` arm is not
  counted, and "an exit before the first `close`" was read in four places, not in all. The draft's counts of
  thinking paragraphs had no script behind them and are gone.
- p6 holds both ends of each connection in one process. A client alone uses one descriptor a round.
- Linux and x86-64: every probe ran on macOS arm64 only. On macOS 100,000 rounds of connect, accept and close ran
  under 64 descriptors in 4 s with no port left waiting (review, e2); whether Linux keeps ports back after a close
  and so lowers the round count of H1 bar 1 is not known.
- A drop inside a parallel region or a `Shared` step: argued by the review to be unable to hold a last copy, not
  run.
- H3 has no design yet. Two candidates are known from reading `compiler/threads.zt`: the ending task does the
  owner's held-back closes, or the owner does them at its next call that opens or closes a descriptor; the second
  leaves the last peer of an idle accept loop waiting.

## Sources read and not opened

Read: this repository (SPEC §3, §9 and §11; direction §6.4, §6.5, §8 and §9; the README's table of standard
modules; `docs/concurrency.md`, `docs/bytes.md` on `File` and streams, `docs/tls.md` on `close` and the hooks,
`docs/notes/d1-threads.md` on descriptors; `lib/doc/std.net.md`, `std.fs.md`, `std.process.md`, `http-client.md`;
`lib/std/net.zt`, `lib/std/process.zt`, `lib/std/tls.zt`; in `lib/runtime.zt` `file_dropped`, `file_close_result`,
`closed_connection`, `close_listener_socket`, `udp_close_socket`, `start_tls_result`, `connect_tls_result`,
`serve_one`, the child state, `started_child` and `child_stop_now`; `gen_drop`, `close_file` and
`drop_keeping_code` in `compiler/codegen.zt`; the pass list of `compiler/zontan.zt` and its optional roots;
`infer_borrowed_params` in `compiler/rc.zt`; `emit_close_owned` and the callers of `rt.settle_closes` in
`compiler/threads.zt`; the hidden-field filter and E0247 texts of `compiler/body.zt`; the handle lists of
`compiler/program.zt`; `inline_words` in `compiler/ir.zt`; `compiler/children.zt`) and `bench/results/*.jsonl`.
Part of this list was read by the review and not by the author; its line references were not all re-read.
The counts were made by `handles.py` and `handles_repo.py`, the probes are `handle-probes/p1` to `p9`, and the
review's probes are `handle-probes/review/` (`c1`, `c2`, `d1` to `d5`, `e2`, `e6` to `e8`, `k1`, `k2`, `t1` to
`t3`); all are kept outside the repository with the scripts of the other two notes and are not part of the tree.
For this revision d1 to d4, t1 to t3 and c1 were run again and both count scripts re-run. Everything was built with
the compiler of c0815ae2 and ran on macOS arm64.
Rust is the model the user named. That its socket and file types close their descriptor when the value is dropped,
that a value is dropped at the end of its scope, and that dropping its child-process handle neither kills nor waits
for the child are used from general knowledge of the language; no page of its documentation was opened for this
note. Two differences are deliberate: the point of the drop is Zontan's (after the last use), and no user type gets
a drop action.
Not opened, by the author or by the review: the source of rustc, of the Rust standard library, or of any other
compiler, runtime or library, and no copy of one on disk. No web search was made.

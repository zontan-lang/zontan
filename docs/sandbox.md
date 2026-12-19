# OS sandbox: the second layer under a run policy

Stage 5 of [capabilities](capabilities.md). The run policy (stages 1-3) binds the Zontan program through the std
runtime's checked wrappers. It cannot bind a program started through `--allow-run`, and it depends on the trusted base
(compiler, runtime) having no memory-safety bug. This document settles a second layer, enforced by the kernel, under
every run policy: Landlock and a seccomp filter on Linux, a Seatbelt profile applied with `sandbox_init` on macOS.

Decided 2026-11-22 (design session). Stage 5a done 2026-11-22 (search-only walk opens; `scoped_reads` in the
Linux arm64 container: no policy 50.7 ms, `--allow-read=./orders` 54.5 ms (1.07x), `--allow-read=.` 54.7 ms (1.08x)).
Stage 5b done 2026-11-22 (Linux layer; pure builders and their tests in the internal std body `std.sandbox`; cases
`tests/capabilities/kernel_*`; measurements in §9). Stage 5c done 2026-11-22 (macOS Seatbelt layer: `seatbelt_profile`
in `std.sandbox`, `seatbelt_rules` in the runtime; the `kernel_*` cases now run on macOS too, plus `kernel_mac_*`;
measurements in §9). Stage 5d done 2026-11-22 (capabilities.md, `zontan doc tooling`, process.md, goals.md). The flags, the manifest and the denial values of
capabilities §4-§6 do not change; one denial is added (§5).

## Decisions at a glance

| Question | Decision |
|---|---|
| What it adds | defence in depth for the program; the only bound on `--allow-run` programs and everything they start |
| When | under every run policy (`--sandbox` or any `--allow-*`), applied at the end of `policy_start`, before `main` or the first test; inherited by tasks, `serve` workers and children; never removed |
| Linux | `PR_SET_NO_NEW_PRIVS`, then a Landlock ruleset built from the grants (every right the kernel's ABI reports: files from ABI 1, TCP ports from ABI 4, signal and abstract-socket scopes from ABI 6), then a seccomp filter (socket families, `io_uring_setup`, `TIOCSTI`/`TIOCLINUX`) |
| macOS | one in-process call to libSystem's `sandbox_init` with an SBPL profile generated from the grants, `(deny default)` |
| Rules | read grants, write grants and run grants map to rules (§3); a fixed system set (programs, libraries, `/etc`, `/dev/null`) is added only when the policy grants `--allow-run`; the runtime's own needs (resolver files) only with `--allow-net` |
| Not-yet-existing grants | macOS: exact (paths match as text). Linux: rounded up to the deepest existing ancestor, since Landlock rules attach to inodes |
| Unavailable | the program still runs, bound by the runtime layer; granted programs are not started: `run` returns its `Err` with the reason and the `zontan: denied` line, plus one start line when the policy grants `--allow-run`. No new flag; an explicit opt-out can be added later without breaking anyone |
| "Available" means | Linux: `landlock_restrict_self` and the seccomp filter both succeeded; macOS: `sandbox_init` returned 0. Missing Landlock extras (TCP ports, scopes) are best effort |
| Stage 2 walk | every component that is not the final open is opened search-only (`O_PATH` on Linux, `O_SEARCH` on macOS): the kernel layers refuse a plain directory open outside the grants |
| No policy | nothing changes: the layer is built only from `policy_start`, which codegen emits only under a policy |
| wasm | unchanged: policies are a usage error there |

## 1. What it binds

The runtime layer stays the precise one for the program: host names, environment variables, the program list, file
scopes with Go `os.Root` semantics, denials that name the flag. The kernel layer is coarser and binds every process of
the tree:

| | Program, runtime layer | Whole tree, kernel layer: Linux | Whole tree, kernel layer: macOS |
|---|---|---|---|
| Read files | read grants | read grants, plus the system set when run is granted | same |
| Write files | write grants | write grants; a missing grant counts as its deepest existing ancestor | write grants, exact |
| Execute | run grants only, through `run` | read grants, run grants, system set | same |
| File metadata (`stat`) | only beneath grants | everywhere (Landlock has no right for it) | everywhere (`file-read-metadata`, needed by dyld and `realpath`) |
| TCP | granted hosts and ports | no `--allow-net`: none; with it: granted ports on any host (ABI 4, every grant names a port), else any | no `--allow-net`: none; with it: granted ports, `localhost` or any host |
| UDP, UNIX sockets, other families | UDP to granted hosts and ports; UNIX stream sockets on `unix:<path>` grants | UDP only with `--allow-net` (Landlock has no UDP rights; seccomp allows `AF_INET`/`AF_INET6`, and `AF_UNIX` streams only under a unix grant); `bind` of a UNIX socket only in the parent directory of a unix grant (`MAKE_SOCK`); `connect` to any UNIX socket the file modes allow once `AF_UNIX` is let through, so no `--allow-run` program starts under a unix grant | UDP port 53 with a granted name, any UDP with a bare `--allow-net`, the UDP twins of the TCP port rules; each unix grant's socket (connect, bind, and `file-write*` on its path); the `mDNSResponder` socket when run is also granted; no other UNIX socket |
| Signals, `ptrace` | own tasks | `ptrace` within the domain (ABI 1); signals within the domain (ABI 6, Linux 6.12) | own sandbox (`signal (target same-sandbox)`) |
| Terminal injection | none | `TIOCSTI`, `TIOCLINUX` refused (seccomp) | `file-ioctl` denied by default, except `TIOCSETA` on a pseudo-terminal (`/dev/ttys*`) for `raw_mode` |
| SysV IPC, kernel keyrings, Mach services | none | refused (seccomp): both are shared with the user's other processes | denied by default; Mach services as §3.3 lists |
| setuid programs | none | do not gain privileges (`no_new_privs`) | unchanged |

Host names, environment variables and the program list cannot be enforced by either kernel; they stay runtime-only.
With any `--allow-net` grant a child can reach any host on the granted ports (on Linux any UDP destination too): the
policy bounds the program's endpoints, the kernel only ports.

Measured facts this design relies on (2026-11-22):
- Docker in the Colima VM (Ubuntu 24.04, kernel 6.8.0-100, arm64, Docker's default seccomp profile): Landlock ABI 4;
  file and TCP-connect rules apply and a child (`cat`) inherits them; UDP `sendto` and `connect` to a pathname UNIX
  socket outside the rules both succeed under Landlock alone; a seccomp filter installs and refuses
  `socket(AF_UNIX, ...)`. A plain `open(dir, O_RDONLY|O_DIRECTORY)` outside the rules is `EACCES`; `O_PATH` succeeds,
  and `fstatat(fd, ".")`, `openat(fd, "..")` work on `O_PATH` descriptors.
- The amd64 container of the same VM runs through qemu-user: `landlock_create_ruleset` is `ENOSYS` and
  `seccomp(SECCOMP_SET_MODE_FILTER)` is `EINVAL`. The x86-64 golden run is an unavailable system.
- macOS 26.7.3 (arm64): `sandbox_init(profile, 0, &err)` takes 4.3 ms for a ten-rule profile, applies to the process and
  to children (a child `cat` outside the rules fails with `EPERM`); a second `sandbox_init` in the sandboxed process is
  `EPERM`; dyld in a `(deny default)` profile needs `file-read*` on the literal `/` besides `/usr`, `/System`, `/bin`;
  `open(dir, O_RDONLY|O_DIRECTORY)` outside the rules is `EPERM` while `O_SEARCH` succeeds; a signal to a process outside
  the sandbox is `EPERM`; a UNIX socket connect to `/var/run/mDNSResponder` is refused by `(deny default)`; `sh`, `ls`,
  `cat`, `perl` run with the system set of §3.3; the `git` and `python3` shims of `/usr/bin` (xcrun) fail under it
  (settled in §3.3: not supported, grant the developer directory's program).

## 2. Mechanisms considered

| Option | Verdict |
|---|---|
| Landlock + seccomp, applied by the program itself at start (chosen, Linux) | unprivileged, works in Docker's default profile, inherited across `fork` and `execve`, stacks under an outer Landlock domain; the runtime already owns every system call it needs |
| Namespaces (bubblewrap style: private mounts, `/proc`, network) | stronger isolation, but unprivileged user namespaces are disabled or restricted on common hosts (Ubuntu 24.04 AppArmor rule, many containers), and it would mean mount plumbing in the runtime; rejected |
| seccomp alone | cannot see paths or socket addresses (pointer arguments); only the socket-family filter is kept |
| `sandbox_init` in-process (chosen, macOS) | the runtime already calls libSystem through import shims (`compiler/rt.zt` `darwin_symbol`); one more import, no extra process, works for `zontan run` and for built binaries alike |
| Re-exec through `/usr/bin/sandbox-exec -p` | an extra `exec` per start, a marker to stop loops, and a dependency on a deprecated command-line tool; rejected. `sandbox_init` is also deprecated but public (`<sandbox.h>`), and is what `sandbox-exec` calls |
| `sandbox_init_with_parameters` | not in the public header (SDK of macOS 26); the profile embeds escaped path strings instead (§3.4) |

## 3. Rules

### 3.1 From the grants

The parsed `Policy` (`lib/runtime.zt`) already holds what the rules need: stage 2 opens each scoped grant's root at
start (`Root.dir`, with `tail` for a not-yet-existing grant and `exact` for a file grant), and `RunGrant.path` is the
program resolved in the start `PATH`.

| Grant | Linux Landlock rule (`LANDLOCK_RULE_PATH_BENEATH`) | macOS SBPL |
|---|---|---|
| `--allow-read=<dir>` | root: `READ_FILE READ_DIR EXECUTE` | `file-read*`, `process-exec`, `file-map-executable` on `(subpath dir)` |
| `--allow-read=<file>` | the file (opened `O_PATH` beneath its root): `READ_FILE EXECUTE` | the same operations on `(literal file)` |
| `--allow-write=<dir>` | root: `WRITE_FILE TRUNCATE MAKE_REG MAKE_DIR MAKE_SYM REMOVE_FILE REMOVE_DIR REFER` | `file-write*` on `(subpath dir)` |
| `--allow-write=<file>` | the file: `WRITE_FILE TRUNCATE` (file rules take file rights only; a directory right there is `EINVAL`) | `file-write*` on `(literal file)` |
| not-yet-existing grant | the root, which is the deepest existing ancestor, with the kind's directory rights | the full path text (ancestor path + tail), `subpath` |
| bare `--allow-read` / `--allow-write` | `/` with the kind's directory rights | `(subpath "/")` |
| `--allow-run=<program>` | `RunGrant.path`: `READ_FILE EXECUTE` (missing: no rule) | `file-read*`, `process-exec`, `file-map-executable` on `(literal path)` |
| bare `--allow-run` | each absolute directory of the start `PATH`: `READ_FILE READ_DIR EXECUTE` | `(subpath dir)` for each |
| any `--allow-run` | the system set (§3.3) | the system set (§3.3) |
| `--allow-net` | §3.5 | §3.5 |

- macOS: `process-exec` and `file-map-executable` are added only when the policy grants `--allow-run` (§3.4).
- Rights are masked by what the kernel's ABI handles: `REFER` from ABI 2, `TRUNCATE` from ABI 3. The handled set is
  every filesystem right of the reported ABI (`IOCTL_DEV` too from ABI 5), so a right no rule grants is denied.
- Linux, an exact write-file grant: `remove_file` of that file (and creating it again after removing it) is refused by
  the kernel, since `REMOVE_FILE` and `MAKE_REG` are rights of the parent directory. The program then gets
  `PermissionDenied` without a `zontan: denied` line. Accepted: rounding the grant to its parent would let children write
  every sibling. macOS matches paths and has no such gap.
- Linux, rounding: `--allow-write=./out` with no `out` lets the tree write all of `.` at the kernel layer (the program
  itself is still limited to `out` by the runtime). Runners that want the tight bound create output directories before
  the run. Upgrade path if tasks show it matters: each `run` child adds a second Landlock layer from the grants as they
  exist at that moment (layers only narrow).
- macOS paths are canonical: each root's path comes from `fcntl(fd, F_GETPATH)` on its descriptor (so `/tmp` grants
  become `/private/tmp/...`, firmlinked `/Users/...` stays as the kernel reports it); a symlinked file such as
  `/etc/resolv.conf` gets a rule for the link and for its target.

### 3.2 The runtime's own needs

Always, under any policy, in addition to the grants:
- with any `--allow-net` grant: `/etc/hosts` and `/etc/resolv.conf` (read; Linux follows symlinks when opening the rule
  descriptor; macOS adds link and target), read by the resolver;
- with any `--allow-net` grant: the CA bundle a TLS handshake may load ([tls](tls.md) §1), read: the file
  `SSL_CERT_FILE` names when it is set, else every system bundle path that exists
  (`/etc/ssl/certs/ca-certificates.crt`, `/etc/pki/tls/certs/ca-bundle.crt`, `/etc/ssl/ca-bundle.pem`,
  `/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem`, `/etc/ssl/cert.pem`; [sources](sources.md) §9). A program
  with embedded roots reads none of them.

Descriptors open before the layer applies are not checked again, so the program keeps its stdin, stdout, stderr, the
roots of stage 2 and the descriptors it inherited (close-on-exec since stage 1). Measured on macOS: after
`sandbox_init` with no file rule, reading stdin from a file and writing stdout to a file both work; Landlock checks at
open time by design.

### 3.3 System set (only when `--allow-run` grants something)

What a granted program needs to load and run, and no user data. Each entry is added only if it exists.

| | Linux (`READ_FILE READ_DIR EXECUTE`) | macOS (`file-read*`, `process-exec`, `file-map-executable`) |
|---|---|---|
| Programs, libraries | `/usr`, `/bin`, `/sbin`, `/lib`, `/lib32`, `/lib64`, `/libx32`, `/opt`, `/nix/store` | literal `/`, `/usr`, `/bin`, `/sbin`, `/System`, `/opt/homebrew`, `/Library/Developer/CommandLineTools`, the active developer directory (target of `/private/var/db/xcode_select_link`, which is also added) |
| Configuration | `/etc` (`ld.so.cache`, `passwd`, `hosts`, `ssl`, `localtime`) | `/private/etc`, `/private/var/db/timezone`, `/private/var/select` (`/bin/sh` reads it to pick a shell) |
| Devices | `/dev/null` (`READ_FILE WRITE_FILE TRUNCATE`: `sh` opens `> /dev/null` with `O_TRUNC`), `/dev/zero`, `/dev/random`, `/dev/urandom` (`READ_FILE`) | the same four; `/dev/null` also `file-write*` |
| Services | none | `mach-lookup` of `com.apple.system.opendirectoryd.libinfo` (user and group lookups: without it `id -un` prints `501`); with `--allow-net`: `com.apple.TrustEvaluationAgent` (without it `/usr/bin/curl https://example.com` fails with `unable to get local issuer certificate`) and the `mDNSResponder` socket (without it curl cannot resolve a name). `configd`, `trustd` and `trustd.agent`, listed by the design session, are left out: curl works without them. Every further entry is added only with the program that fails without it, named in this table |
| Process | nothing to add | `process-fork`, `signal (target same-sandbox)`, `sysctl-read` |

macOS `git` and `python3` in `/usr/bin` are xcrun shims: under the system set `confstr(DARWIN_USER_TEMP_DIR)` fails, the
xcrun cache in `/tmp` or `$TMPDIR` is refused, and with Xcode.app selected it runs `xcodebuild`, which wants
`Contents/SharedFrameworks` and the Xcode license preferences. Not supported. Remedy for runners: grant the developer
directory's program directly (`--allow-run=$(xcrun -f git)`, for example
`/Applications/Xcode.app/Contents/Developer/usr/bin/git`) and set `HOME` to a granted or nonexistent directory (or
`GIT_CONFIG_GLOBAL=/dev/null`) in `Command.env`: git treats `EPERM` on `~/.gitconfig` as fatal and `ENOENT` as fine.
The `kernel_mac_git` case runs `git init`, `--version` and `status --short` this way.

Left out on purpose: `/proc` (every process's command line is world-readable there; `readlink("/proc/self/exe")` needs
no right), `/sys`, `/tmp` and the per-user temporary directories (a runner that wants children to have one grants a
directory and passes `TMPDIR` in `Command.env`), `/dev/tty` and `/dev/pts` (children cannot prompt), `$HOME`, and on
macOS all of `/private/var/folders`, `/Library` outside the developer tools, IOKit (one user client in a window
program, §3.6) and every other Mach service.

### 3.4 macOS profile shape

```
(version 1)
(deny default)
(allow process-fork)
(allow signal (target same-sandbox))
(allow sysctl-read)
(allow file-read-metadata)
(allow file-ioctl (require-all (regex #"^/dev/ttys[0-9]+$") (ioctl-command TIOCSETA)))
(allow file-read* <read grants> <run grants> <system set> <runtime needs>)
(allow process-exec <read grants> <run grants> <system set>)
(allow file-map-executable <read grants> <run grants> <system set>)
(allow mach-lookup <services>)
(allow file-write* (literal "/dev/null") <write grants>)
<network rules, 3.5>
```

Path strings are SBPL (Scheme) string literals: `\` and `"` are escaped. Without `--allow-run` the system set, the
services, `process-exec` and `file-map-executable` are left out; the runtime itself needs none of them after start,
since dyld has loaded everything before `policy_start` runs. An `allow` whose filter list would be empty is left out
(SBPL reads `(allow file-read*)` with no filter as every path). The builder is `seatbelt_profile` in `std.sandbox`;
the runtime's `seatbelt_rules` collects the paths: roots through `F_GETPATH` on their descriptors, and every other
path (run grants, `PATH` directories, the system set, devices, resolver files) as written plus its canonical form
when they differ, only if it opens (`O_RDONLY | O_NONBLOCK`).

### 3.5 Network

Linux:
- Landlock (ABI 4 and later): when `--allow-net` is absent, or every grant names a port, the ruleset handles
  `BIND_TCP` and `CONNECT_TCP` and adds one `LANDLOCK_RULE_NET_PORT` rule with both rights per distinct granted port.
  A bare `--allow-net` or any grant without a port leaves TCP unhandled.
- Scopes (ABI 6 and later): `LANDLOCK_SCOPE_SIGNAL` and `LANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET`. The runtime signals only
  its own tasks and children, which are inside the domain.
- seccomp, the whole filter (classic BPF over `seccomp_data`, `SECCOMP_RET_ERRNO | EACCES` for every refusal):
  1. `arch` must be the target's audit architecture, else refuse;
  2. x86-64: `nr` with bit 30 set (x32 ABI) is refused;
  3. `socket`: allowed only when the policy has an `--allow-net` grant and the low 32 bits of `args[0]` are `AF_INET`
     or `AF_INET6`, or the policy has a `unix:` grant, `args[0]` is `AF_UNIX` and `args[1]` is `SOCK_STREAM`
     or `SOCK_STREAM | SOCK_CLOEXEC`; everything else is refused (`socketpair` stays allowed: it has no address);
  4. `ioctl` whose low 32 bits of `args[1]` are `TIOCSTI` or `TIOCLINUX` is refused;
  5. `io_uring_setup` is refused (`IORING_OP_SOCKET` would create sockets past the filter);
  6. SysV IPC (`msgget`, `msgctl`, `msgrcv`, `msgsnd`, `semget`, `semctl`, `semop`, `semtimedop`, `shmget`, `shmctl`,
     `shmat`, `shmdt`) and kernel keyrings (`add_key`, `request_key`, `keyctl`) are refused: the IPC namespace and the
     user keyring are shared with the user's other processes, and Landlock covers neither;
  7. everything else is allowed.
  Comparisons on arguments use the low 32-bit word only, as the kernel truncates those arguments to `int`.

macOS:
- No `--allow-net`: no network rule at all (`(deny default)` covers TCP, UDP and UNIX sockets).
- Per grant with a port `p`: `(allow network-outbound (remote tcp "H:p"))` and
  `(allow network-bind network-inbound (local tcp "H:p"))`, where `H` is `localhost` for the loopback key and `*`
  otherwise (SBPL accepts no other host). A grant without a port uses `*` as the port; a bare `--allow-net` is
  `(allow network-outbound (remote ip "*:*"))` and `(allow network-bind network-inbound (local ip "*:*"))`, not
  `(allow network*)`, which would also open every UNIX socket (`docker.sock`, for one).
- Per net grant, the UDP twins of the TCP rules: `(remote udp "H:p")` and `(local udp "H:p")`.
- Per unix grant `P` (and its canonical spelling when a symlink differs, `/tmp` -> `/private/tmp`):
  `(allow network-outbound (remote unix-socket (path-literal "P")))`,
  `(allow network-bind network-inbound (local unix-socket (path-literal "P")))` and `(allow file-write* (literal "P"))`:
  `bind` creates the socket node, which Seatbelt checks as a file write (without it `bind` is `EPERM`).
- With a granted name or a bare `--allow-net` (the resolver must ask DNS): `(allow network-outbound (remote udp "*:53"))`;
  with `--allow-run` as well: `(allow network-outbound (remote unix-socket (path-literal "/private/var/run/mDNSResponder")))`.

### 3.6 Desktop and keys

`--allow-desktop` and `--allow-keys` add no rule on the reference session (`--session`), which needs no system
service. A real `macos-arm64` build that reaches a desktop function applies `seatbelt_desktop_profile` instead (the
runtime root `desktop_policy_start`): the window-server and `tccd.system` services measured in
[desktop-shell](notes/desktop-shell.md) §11.12 are allowed and everything else stays `(deny default)`. A build that
reaches `open_window` applies `seatbelt_window_profile` through `window_policy_start` instead: the same rules and
WebKit's and the surface client's, below. The executable
carries the `com.apple.security.network.client` entitlement that WebKit needs to start.

The kernel layer does not close the window's network: WebKit's networking process runs under WebKit's own sandbox,
not this profile, and fetched a loopback address while the program was `(deny default)` (§11.12 of that note). That
holds for a binary that declares SDK 26.0 or lower, as Zontan's writer does; one that declares 27 had the page's TCP
and UDP closed by the profile, a research item (16.6). For a window program "no network without `--allow-net`" rests
on the runtime's userland layers, measured on macOS 26.7.3 (16.6). All of them together were run with a window and
the declaration 11.0/26.0, plain and sandboxed; single layers were run without a window, and the empty host set alone
only with the toolchain's default declaration, unsandboxed:

| Layer | Carries |
|---|---|
| Navigation delegate (the first load only) | navigations and external schemes |
| Content security policy `default-src 'none'` | subresources and forms |
| Content rule list blocking every load | http loads, `preconnect`, `dns-prefetch` |
| Empty allowed-host set (private switch) | every http and ws load, a link click's preconnect |
| WebRTC switch off (private) | `RTCPeerConnection` |
| Emptied context menu | the menu's downloads |

Rest on one layer: WebRTC on its switch; the link click's query and connection on the host set; the `dns-prefetch`
query on the rule list; an external scheme, unsandboxed, on the delegate; every context menu entry on the emptied
menu. What was measured is the channels of 16.6 over IPv4; a `.local` name's resolver query could not be observed. Not
tried: a file input, a file dropped in or dragged out, a `download` link with an http address, `rel=icon`,
`manifest`, `modulepreload`, the unpressed context menu entries. A missing private switch makes `open_window` an `Err`, as does a macOS below 26. `std.desktop` has no network
function, and the program's own sockets stay denied by the kernel layer.

A program that reaches `open_window` gets three rules more (`seatbelt_window_profile`, started by the runtime root
`window_policy_start`). The first two are WebKit's: `mach-lookup` of the XPC services `com.apple.WebKit.GPU`,
`com.apple.WebKit.Networking` and `com.apple.WebKit.WebContent`, and `generic-issue-extension` for the class
`com.apple.webkit.mach-bootstrap`, which Accessibility needs to see the page (probed, 16.6). Keys-only and menu
programs never load WebKit and get neither, so a `run` child of theirs cannot use them to start WebKit's networking
process, which runs outside this profile (a route argued by the second step 8 review, not tested). The third is
`iokit-open-user-client` for the class `IOSurfaceRootUserClient` alone. Without it the window
shows its title bar over an empty page while the page runs (16.6, step 8; the GPU's own client
`AGXDeviceUserClient` was not needed). Keys-only and menu programs keep no IOKit at all. What the rule opens, measured
by the step 8 review on macOS 26.7.3 with a C probe under a profile of this shape: native code under it can look up
another process's surface by id and read it when that surface was made global (`IOSurfaceIsGlobal`); a surface that
is not global stays out of reach, with or without the rule; writing was not tried. Surface ids are small numbers, so
they can be scanned, and two programs under the profile can share memory this way. A Zontan program has no route to
IOKit of its own; code reached through a memory-safety hole in the runtime would have one. A `run` child
(`--allow-run`) inherits the profile and needs no native code of its own: the second step 8 review ran `/bin/sh`
starting the developer directory's `python3` by its path with a ten-line `ctypes` script under a profile of the window's shape, and it opened
the client (under the desktop shape the same script was refused; the `/usr/bin/python3` shim itself is not
supported under the run system set, §3.3). So a window program granted any program that can
be steered into starting an interpreter gives the whole child tree this reach, and with it WebKit's three service
lookups and the `mach-bootstrap` extension: a child that loads WebKit could reach the networking process, which runs
outside the profile, without `--allow-net`, since the userland layers above bind only the program's own web view
(argued, not tested). The profile belongs to the process
tree, not to the binary: a sandboxed program's `run` child keeps its parent's profile (its own `sandbox_init` fails
with `EPERM`), so a window program started by a sandboxed menu program has none of the window's rules (no surface client,
no WebKit service; whether `open_window` then fails or shows a blank page was not run), and a program without a window started by a window program has one. The build picks the
profile from whether `main` reaches `open_window`, also through a branch never taken, and `zontan effects` prints
`--allow-desktop` for both: the split keeps the rules out of programs that never reach the window, not out of a
program that wants it. The filter matches the class name exactly (a longer name was not opened). The
window case of `tests/desktop_real` captures the program's window and requires the color of a block the page draws;
it is skipped without Screen Recording for the terminal. AutoFill is turned
off by two private AppKit defaults set in the process, measured as the end of a retry flood under the profile for a
plain text field. A sandboxed window prints WebKit's own lines on stderr (28 with one key typed, in the window case
of `tests/desktop_real`).

The runtime sends `finishLaunching` and adds the workspace observer before the program thread applies the profile, so
those connections are opened before it and used after it; the profile needed no rule for them (tested plain and
sandboxed in the cases of `tests/desktop_real`, again after WebKit's rules left the keys-only and menu profile).

### 3.7 SMC

A `macos-arm64` binary that reaches the SMC call of `std.smc` and whose policy holds an `--allow-smc` grant gets one
rule appended to whichever profile it runs under (the plain one, the desktop one or the window one):
`(allow iokit-open-user-client (iokit-user-client-class "AppleSMCClient"))` (`SeatbeltRules.smc`, set by the runtime
from the grant and from whether the build reaches the call). Opening needed nothing else under `(deny default)`:
matching the service and the struct call went through with this rule alone ([smc-charge](notes/smc-charge.md) §11).
Every other binary keeps the profile it had; a sandboxed binary that reaches the call without a grant opens nothing
(its check refuses first, and the kernel layer would refuse too). `tests/smc_real` runs a C probe under a profile with
and without the rule: without it the open fails (`0xe00002e2`), with it the open succeeds.

What the rule cannot filter: the kernel layer bounds which IOKit client the process may open, not which key it asks
for. The key list is the runtime's check alone (capabilities §4.8). A Zontan program has no native code of its own;
code reached through a memory-safety hole in the runtime could read or, as root, write every key. A `run` child would
inherit the rule with no key list, so `--allow-smc` with `--allow-run` is a usage error. A child of a sandboxed
program started some other way keeps its parent's profile, without the rule, and its SMC calls are
`SystemRefused`. Linux has no SMC and no rule.

## 4. When and where it is applied

`policy_start` keeps its order and gains a last step:
1. mark inherited descriptors close-on-exec;
2. parse the policy (opens `cwd`, `/` and the roots), resolve run grants in the start `PATH`;
3. build and apply the kernel layer: Linux `prctl(PR_SET_NO_NEW_PRIVS)`, `landlock_create_ruleset` (ABI query first,
   ruleset size by ABI: 8, 16 or 24 bytes), one `landlock_add_rule` per rule, `landlock_restrict_self`, then
   `seccomp(SECCOMP_SET_MODE_FILTER)`; macOS `sandbox_init(profile, 0, &err)`. The rule descriptors opened only for
   this step are closed after it;
4. record `os_layer` (applied fully or not) and `os_reason` (`<function>: <errno name>`, for example
   `landlock_create_ruleset: ENOSYS`, `seccomp: EINVAL`, `sandbox_init: EPERM`) in the `Policy`.

The runtime has one thread at start (tasks are processes), so Landlock's and seccomp's per-thread enforcement covers
the whole program. Tasks, `serve` workers and test forks are forked afterwards and inherit everything; a `run` child
inherits through `fork` and `execve`. Built binaries (`build --allow-*`) apply it at every start, from the manifest, so
`zontan effects` still shows what is enforced, except which of the two desktop profiles a binary applies (§3.6). The layer applies in the started image, never while the compiler runs.

## 5. When it is unavailable

Unavailable means: Linux, Landlock is missing (`ENOSYS` before 5.13, under qemu-user and gVisor, or blocked by a seccomp
profile), disabled at boot (`EOPNOTSUPP`), or the seccomp filter failed; macOS, `sandbox_init` failed (`EPERM` inside
another restrictive Seatbelt sandbox; `EINVAL` for a profile libsandbox rejects, which returns -1 with errno 0, so the
import shims map an unset errno to `EINVAL`). Whatever part did apply stays applied. libsandbox always prints
`sandbox initialization failed: <reason>` to stderr when it fails, so on macOS the unavailable case shows that one
line before the `zontan:` lines.

Decision: the program runs, bound by the runtime layer as in stages 1-4, and silently (no line) unless the policy
grants `--allow-run`; granted programs are not started:

| Call | Value | stderr line |
|---|---|---|
| start, policy with `--allow-run=git,make`, layer unavailable | none | `zontan: --allow-run=git,make: will not start, no OS sandbox here (landlock_create_ruleset: ENOSYS)` |
| `run("git", [...])` then | `Err("git: not started: no OS sandbox here to bind --allow-run programs (landlock_create_ruleset: ENOSYS)")` | `zontan: denied ` and the same text |

Why:
1. After stage 5 the documentation says a granted program is bound. A runner that grants `git` relies on it; running
   `git` unbound would break the promise exactly where the runner cannot see it (a warning line goes to a stderr the
   harness may not read). Fail closed where the promise depends on the kernel.
2. The program's own bound holds everywhere through the runtime layer, so refusing whole runs would take policies away
   from qemu-user, old kernels, gVisor and nested macOS sandboxes for no gain in what is promised. For that part the
   kernel layer is defence in depth, and Landlock's own documentation recommends best effort for it.
3. Reversibility: an explicit opt-out (a flag that runs granted programs unbound) can be added later without breaking
   anyone; loosening by default now and tightening later would break runners that rely on unbound children.
4. Agents see the refusal through the channel they already handle (the `Err` value and the `zontan: denied` line of
   capabilities §6): no abort, no new flag, a reason that names the missing mechanism.
5. A runner that trusts a program enough to let its children run unbound can run it without a policy, which is
   exactly that authority.

Missing Landlock extras (TCP rules before ABI 4, scopes before ABI 6) do not count as unavailable: §1's table states
what each kernel binds.

A `unix:` grant on Linux takes the unavailable path for `--allow-run` only, with the reason `Landlock cannot limit
connect on a unix-socket path, so a child could reach any socket`: once seccomp lets `AF_UNIX` through, a child bound
by the kernel layer alone could connect to any socket. The program itself keeps its runtime check of each path. To
lift when a verify host's Landlock reports a right for `connect` on a pathname socket ([os-primitives](notes/os-primitives.md) §3.5 item 3).

## 6. Interaction with the stage 2 walk

Under the kernel layer a plain directory open of a component outside the grants fails (§1, measured), and the walk
opens every component from `/` or from the start directory's ancestors. Change, independent of the rest and first in
the stage plan: every walk step that is not the final operation opens the directory search-only, Linux
`O_PATH | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC` (`O_PATH` is `0x200000` on arm64 and x86-64), macOS
`O_SEARCH | O_NOFOLLOW | O_CLOEXEC` (`O_SEARCH` is `0x40100000`, `O_EXEC | O_DIRECTORY`). `fstatat(fd, ".")`,
`readlinkat`, `openat(fd, "..")` and further `openat` calls work on such descriptors (measured on both). The final open
keeps its flags (`list_dir` needs a readable directory). Roots and the start climbs happen before the layer applies,
but use the same search-only opens so one rule covers the walk. The `openat2(RESOLVE_BENEATH)` fast path is unchanged.

## 7. No-policy path

`policy_start` and everything it calls exist in an image only when codegen emits the policy start hook, which happens
only under a policy (`compiler/codegen.zt`, `OptionalRoot` `policy_start` in `compiler/zontan.zt`). The new intrinsics
are reachable only from it, and the walk is reachable only from the checked wrappers, so a program built without flags
gets none of this code.

## 8. Tests

Adversarial programs run as children, since a Zontan program cannot reach a system call around the runtime. The child
is `escape.zt`, built in the case's `.cmd` without any flag (no policy of its own, so only the kernel binds it) and
granted with `--allow-run={work}/escape`; the main program runs it with one attack per argument and prints its normalized
outcome (`ok` or `refused`, since Linux says `EACCES` and macOS `EPERM`).

| Case | Expected with the layer (linux-arm64 container, macOS) |
|---|---|
| child reads a file inside a read grant, then `tree/secret` outside it, then lists the parent of the grant | ok, refused, refused |
| child writes inside a write grant, then beside it | ok, refused |
| child reads a file it may only write | refused |
| `sh -c 'cat tree/secret'` (grandchild) | refused |
| child executes a program outside the read grants and the system set | refused |
| child connects to `127.0.0.1` on a granted port, then on another port (`--allow-net=127.0.0.1:<port>`) | ok, refused |
| child with no `--allow-net`: connect to `127.0.0.1`, resolve a name | refused, refused |
| child connects to a UNIX socket the test created (Linux: a busybox applet or a static helper; macOS: `/usr/bin/nc -U /var/run/mDNSResponder`, judged by its exit status since `nc` prints nothing; with `--allow-net` added it connects) | refused |
| a task started by the program runs the child | the same refusals |
| macOS: child signals the test's parent shell | refused |
| `true`, `env`, `sh -c`, `cat`, `ls` granted; macOS also `git --version` and `git status` in a granted repository | run normally |
| the existing `tests/capabilities` and `tests/net` cases | unchanged output: the layer is silent and must not refuse what the runtime allows |

Unit tests (pure functions, every target including the x86-64 golden run):
- the seccomp program for both architectures, with and without a net grant, through a small classic-BPF evaluator
  (loads, `jeq`, `jge`, `jgt`, `ret`) over a decision table: wrong architecture, x32 number, `socket` with `AF_UNIX`,
  `AF_INET`, `AF_INET6`, `AF_NETLINK`, `ioctl` with `TIOCSTI`, `TIOCLINUX` and `TCGETS`, `io_uring_setup`, the first
  and last SysV IPC numbers and one beside each range, `keyctl`, `read`;
- the Landlock rule list and the SBPL text built from sample grants (directory, file, missing, bare, run, net with and
  without ports), including SBPL escaping of `"` and `\` in a path.

Platform expectations: the linux-arm64 container (Landlock ABI 4, seccomp) and macOS run the cases above. The x86-64
golden run (qemu-user: no Landlock, no seccomp) exercises §5: every case with `--allow-run` gets an
`expected/<case>.x64.stdout` and `.x64.stderr` with the start line and the refusals, and `zt-x64-golden` prefers
those files when they exist. Known gap: the x86-64 kernel path (syscall numbers, `AUDIT_ARCH_X86_64`, the x32 check)
runs only under the unit tests until an x86-64 Linux host with Landlock is available. Kernel 6.8 has no signal scope,
so the Linux signal case and `TIOCSTI` (which needs a controlling terminal) are checked by hand with `script` and
recorded in the stage notes.

## 9. Targets and measurement

| Target | Measured by |
|---|---|
| Every case of §8 as expected on linux-arm64 and macOS; §5 on x86-64 | `tests/capabilities/` in golden, `zt-x64-golden` |
| No policy: no overhead | `zt-ab-batch` against the stage 4 build: all within noise |
| Start under a policy: Linux at most 0.2 ms added, macOS at most 8 ms added (`sandbox_init` alone: 4.3 ms) | hyperfine, `--sandbox` hello, against the stage 4 build |
| Policy with scoped reads: file opens at most 1.10x of no policy on `bench/perf/scoped_reads` (stage 2: 1.05x); copy with scoped grants within noise | the same bench with the layer on |
| `run` under a policy with `--allow-run`: `run_loop` at most 1.15x of the stage 4 policy run on Linux; macOS measured and recorded (sandboxed `exec` cost unknown, aim 1.3x) | `bench/perf/run_loop` |
| macOS: the `git` shim works under the system set, or the doc names what it lacks and the runner's remedy (grant the developer directory's `git` directly) | the `git` case of §8 (settled: not supported, remedy in §3.3) |
| No token regression: SPEC core unchanged; `zontan doc tooling` gains at most three lines (what children can reach, the unavailable refusal) | token count of the doc topic |

Measured for 5b (2026-11-22, Linux arm64 container, kernel 6.8, Landlock ABI 4; old = the stage 3 seed):

| Target | Result |
|---|---|
| §8 cases | `kernel_read`, `kernel_write`, `kernel_exec` (grandchild `sh -c cat` too), `kernel_net`, `kernel_no_net`, `kernel_task`, `kernel_programs` as expected; the existing cases unchanged. Not run on Linux: the UNIX socket case (busybox `nc` has no `-U`; the seccomp unit test covers `AF_UNIX`), the signal case (no signal scope before ABI 6) and `TIOCSTI` (needs a controlling terminal; unit test only) |
| x86-64 (qemu-user) | `landlock_create_ruleset: ENOSYS`: start line and `run` refusals in `expected/<case>.x64.*` for `run_rules`, `scope_dir`, `exec_refused`, `gate_main_granted`; x64 golden 552/552 |
| No policy | `zt-ab-batch`, 15 benches: 0.98x-1.03x, within noise |
| Start, `--sandbox` hello | 90 µs -> 130 µs (+40 µs; target 0.2 ms met) |
| `run_loop`, `--allow-run=true`, 2000 runs | 302.7 ms -> 305.7 ms (1.01x; target 1.15x met) |
| `scoped_reads`, `--allow-read=./orders` and `.` | 57.7 ms and 57.6 ms against 50.7 ms without a policy: 1.14x, target 1.10x missed. seccomp alone: 1.06x, the same as 5a (the kernel's constant-action cache skips the filter for calls that read no argument). Landlock alone: 1.13x, about 0.18 µs per open: since ABI 3 every open also asks for the optional `TRUNCATE` right, which no read rule grants, so the kernel walks from the file up to `/` instead of stopping at the rule. Granting `TRUNCATE` with reads would let children truncate read-only files; accepted as the kernel's price |

Measured for 5c (2026-11-22, macOS 26 arm64; old = the 5b build 939d177, which applies no layer on
macOS; median of interleaved runs, macOS process start is noisy):

| Target | Result |
|---|---|
| §8 cases | the seven `kernel_*` cases pass on macOS with the Linux expected files; `kernel_mac_unix` (`nc -U /var/run/mDNSResponder` refused, connects once `--allow-net` adds the socket), `kernel_mac_signal` (`kill -0` of its own shell ok, of the test's shell refused), `kernel_mac_git` (`git init` into a not-yet-existing grant, `--version`, `status --short` with `HOME` unset to a missing directory) as expected; the existing cases unchanged (`verify.sh --mac` 362/362) |
| Services | `curl https://example.com` under `--allow-net --allow-run=curl` and `--allow-net=example.com:443`: 200 (§3.3) |
| Unavailable | inside `sandbox-exec` with a restrictive profile: libsandbox's line, then the start line and the `run` refusal with `sandbox_init: EPERM` (§5) |
| Start, `--sandbox` hello | 4.6 ms -> 8.6 ms (+4.1 ms, `sandbox_init` and the profile; target 8 ms met) |
| `scoped_reads`, `--allow-read=./orders` and `.` | 316.9 ms and 355.0 ms against 308.2 ms without a policy: 1.03x (target met) and 1.15x (old 1.01x and 1.11x: the walk from `.` was already over 1.10x on macOS; the layer adds 1-3%) |
| `run_loop`, `--allow-run=true`, 500 runs | 591.0 ms -> 606.3 ms (1.03x; aim 1.3x met) |

## 10. Stage plan

| Stage | Content | Model, effort |
|---|---|---|
| 5a | §6: search-only opens for walk steps, both platforms; full verify, `--mac`, x64 golden; `scoped_reads` within noise of stage 2 | large, high |
| 5b | Linux layer: intrinsics `sys_prctl`, `sys_landlock_create_ruleset`, `sys_landlock_add_rule`, `sys_landlock_restrict_self`, `sys_seccomp_filter` (linux-arm64, linux-x86-64); rule builder from `Policy`; system set; resolver files; seccomp program builder and its evaluator test; `os_layer`/`os_reason`; the §5 start line and `run` refusal; §8 cases for Linux; `.x64` expectations and the `zt-x64-golden` change; §9 Linux measurements | large, high |
| 5c | macOS layer: `_sandbox_init` import through a shim, `F_GETPATH` intrinsic, SBPL builder with escaping, system set including the developer directory, Mach services list (each entry justified in §3.3), §8 cases on `--mac`, §9 macOS measurements | large, high |
| 5d | capabilities.md (status, §1 out of scope, §4.6 last bullet, §6 new row, §8 row 5), `zontan doc tooling`, process.md §2 note, goals.md row | mid, medium |

## Appendix: constants

Linux values checked 2026-11-22 against the UAPI headers of Alpine's `linux-headers` for arm64 and x86-64
(`asm/unistd_64.h` on x86-64); macOS values against the macOS 26 SDK.

| Name | Value |
|---|---|
| `landlock_create_ruleset`, `landlock_add_rule`, `landlock_restrict_self` | 444, 445, 446 on arm64 and x86-64 |
| `LANDLOCK_CREATE_RULESET_VERSION` | 1 (flags argument; attr NULL, size 0) |
| filesystem rights | `EXECUTE` 1<<0, `WRITE_FILE` 1<<1, `READ_FILE` 1<<2, `READ_DIR` 1<<3, `REMOVE_DIR` 1<<4, `REMOVE_FILE` 1<<5, `MAKE_CHAR` 1<<6, `MAKE_DIR` 1<<7, `MAKE_REG` 1<<8, `MAKE_SOCK` 1<<9, `MAKE_FIFO` 1<<10, `MAKE_BLOCK` 1<<11, `MAKE_SYM` 1<<12, `REFER` 1<<13 (ABI 2), `TRUNCATE` 1<<14 (ABI 3), `IOCTL_DEV` 1<<15 (ABI 5) |
| net rights (ABI 4) | `BIND_TCP` 1<<0, `CONNECT_TCP` 1<<1 |
| scopes (ABI 6) | `ABSTRACT_UNIX_SOCKET` 1<<0, `SIGNAL` 1<<1 |
| rule types | `PATH_BENEATH` 1 (attr: u64 allowed, s32 parent fd, packed, 12 bytes), `NET_PORT` 2 (u64 allowed, u64 port) |
| `prctl`, `PR_SET_NO_NEW_PRIVS` | arm64 167, x86-64 157; option 38 |
| `seccomp`, `SECCOMP_SET_MODE_FILTER` | arm64 277, x86-64 317; operation 1; `sock_fprog` = u16 count, padding, pointer |
| `seccomp_data` | `nr` u32 at 0, `arch` u32 at 4, `args[i]` u64 at 16 + 8i (low word first) |
| audit architectures | `AUDIT_ARCH_AARCH64` 0xC00000B7, `AUDIT_ARCH_X86_64` 0xC000003E; x32 bit 0x40000000 |
| filtered numbers | `socket` arm64 198, x86-64 41; `ioctl` arm64 29, x86-64 16; `io_uring_setup` 425 on both |
| SysV IPC numbers | arm64 186-197 (`msgget` .. `shmdt`, contiguous); x86-64 29-31 (`shmget`, `shmat`, `shmctl`), 64-71 (`semget` .. `msgctl`), 220 (`semtimedop`) |
| keyring numbers | arm64 217-219, x86-64 248-250 (`add_key`, `request_key`, `keyctl`) |
| values | `AF_UNIX` 1, `AF_INET` 2, `AF_INET6` 10, `AF_NETLINK` 16; `TIOCSTI` 0x5412, `TIOCLINUX` 0x541C, `TCGETS` 0x5401; `EACCES` 13 |
| BPF | `SECCOMP_RET_ALLOW` 0x7FFF0000, `SECCOMP_RET_ERRNO` 0x00050000 (errno in the low 16 bits) |
| macOS | `sandbox_init(const char *profile, uint64_t flags, char **errorbuf)`, flags 0 = profile text; `F_GETPATH` 50 (buffer of 1024); `O_SEARCH` 0x40100000 |

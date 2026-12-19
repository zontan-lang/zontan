# Zattery as an application: how other people get it, keep it and remove it

Status: APPROVED by the user 2026-12-18 (all eight points of §7). Every outward step of §6 (the Zontan push, each
public repository, the release, the tap) still needs the user's yes when it is reached.

Why: the user, 2026-12-18: "mục tiêu sẽ publish zattery như một ứng dụng" (the goal is to publish Zattery as an
application). [smc-charge](smc-charge.md) §4.5 settled the first version for this Mac only: three binaries, one
`sudo zattery-setup install` from the directory that holds them, a LaunchDaemon, "no `SMAppService`, no bundle, no
installer package", and the label `zattery.helper`, cheap to change until the first install on another person's Mac.
This note decides what changes when other people install it.

Every point was decided for agents; the reason follows the pick. §7 lists what is expensive to reverse.

## Decisions at a glance

| Question | Decision |
|---|---|
| Distribution form | a Homebrew formula in a tap of the organisation, installing prebuilt binaries from a GitHub release; the same tarball by `curl` for people without Homebrew. No `.app`, `.pkg`, cask or `SMAppService` |
| Signing | ad hoc, as the Mach-O writer signs today; no paid Apple membership for the first release |
| Built how | prebuilt on the Mac by the compiler of a named public Zontan commit; anyone with that compiler gets the same bytes |
| Which Zontan | local main pushed first (it carries `std.smc`); a Zontan release is not waited for |
| Label | `io.github.zontan-lang.zattery.helper`; the helper keeps the file name `zattery-helper` |
| Hard-coded user paths | gone: owner from `SUDO_UID`/`SUDO_GID`, the check for one named product replaced by one that sees another program's band |
| Root boundary | root's copy of the helper; the Homebrew prefix the user owns is an accepted, stated risk; the tarball goes into a root-owned directory |
| Other Macs | Apple silicon, macOS 11 or later (what the binaries declare); install refuses where `zattery status` fails; release 0.1 is a pre-release verified on one model, with a table of models users report |
| The menu (Z3) | not in 0.1; it comes as 0.2 through the same formula |
| Public repositories | `zontan-lang/zattery` and `zontan-lang/homebrew-tap`, one root commit each, the public identity of the library repositories, Apache-2.0 WITH LLVM-exception |
| Update | `brew upgrade zattery`, then `sudo zattery-setup install` again; `zattery status` names a helper of another version |
| Removal | `sudo zattery-setup remove`, then `brew uninstall zattery` |

## Sources

Read, 2026-12-18, through web search results (the pages' own text was not fetched): the release notes of Homebrew
5.0.0 and 6.0.0 (`--no-quarantine` deprecated; casks of `homebrew/cask` that fail Gatekeeper's checks disabled from
September 2026); Apple's developer news on macOS 15 (the Control-click override of Gatekeeper is gone, "Open Anyway"
in System Settings > Privacy & Security remains); Apple's membership pages (Developer ID and notarization are in the
paid membership, 99 USD a membership year); an Apple developer forum answer on `SMAppService` (an ad hoc signed app
and helper fail registration; an Apple-issued identity is expected).

Read on this Mac: Homebrew 7.0.21's own source, the names of the files that mention quarantine (M5); the review of this
note read its `env_config.rb` and `trust.rb` (M6).

Not opened: the code or the packaging of any other charge limiter or SMC tool. The clean room of
[smc-charge](smc-charge.md) "Sources" holds for every step of this note and for every sub-agent prompt.

## 1. Measured on this Mac

Mac16,8, macOS 26.7.3, 2026-12-18; compiler local main 141abc3a, Zattery 6db4bf2.

| # | What | Result |
|---|---|---|
| M1 | Rebuild identity | `zattery` built twice from the same source, and the binary built at 20:46 for the install: one SHA-256 for all three (`f66e97b5…`). Another host, and the compiler built from a fresh clone, not measured |
| M2 | A Zontan binary re-signed by Apple's tool | `codesign -f -s - --options runtime --identifier io.github.zontan-lang.zattery` on a copy of `zattery`: accepted, `flags=0x10002(adhoc,runtime)`, `codesign --verify --strict` valid; 446,035 -> 461,568 bytes (16 KiB pages where the writer uses 4 KiB). The copy ran `status` and read the three keys. So the hardened runtime that notarization requires stops nothing Zattery does, and a Developer ID route needs no change in the compiler. Notarization itself was not tried |
| M3 | The writer's signature | every Zontan binary is signed ad hoc (`linker-signed`) with the identifier `zontan` |
| M4 | How macOS lists the helper | `sfltool dumpbtm`: a `legacy daemon` named `zattery-helper` (the executable's file name), no developer name, under the parent "Unknown Developer", disposition enabled, allowed, notified. `notified` is read as "the user was told at the install" (not seen); System Settings > General > Login Items lists it with a switch that stops it |
| M5 | Quarantine in Homebrew | in Homebrew 7.0.21 every file that sets quarantine is cask code (`cask/quarantine.rb`, `cask/download.rb`, `cask/installer.rb` and others) or a diagnostic; the formula path has none, and its downloads are made by `curl`, which sets no quarantine. To be confirmed by the first install of the formula (§6 R7) |
| M6 | Taps outside Homebrew's own | Homebrew 7.0.21 asks the user to trust such a tap (`brew trust`, `UntrustedTapError`; the variable that turned it off is deprecated). So the user's path has a trust step; its exact form is measured at R7 |
| M7 | Minimum macOS | `LC_BUILD_VERSION` of `zattery`: `minos 11.0`, `sdk 26.0` |
| M8 | `SUDO_COMMAND` (R2, 2026-12-18, the user typed them) | a command found on `PATH`: `sudo printenv SUDO_COMMAND` gives `/usr/bin/printenv SUDO_COMMAND`, the absolute path; `./`: a Zontan probe named `zattery-setup` gives `./zattery-setup install` (relative, the directory is the caller's, which sudo keeps); an absolute path: `<path>/zattery-setup remove` as typed. This sudo keeps the user's `PATH` (`/opt/homebrew/bin` in it). A copy of `/usr/bin/printenv` run from another directory is killed, so the `./` form was measured with the probe |

Not measured: an ad hoc Zontan binary on a second Mac; whether `tar` passes the quarantine of a downloaded archive
to the files it extracts; any macOS other than 26.7.3.

## 2. Who installs it

Owners of Apple silicon MacBooks who want a charge band and can paste a command into Terminal. System Settings'
own Charge Limit (80 to 100%, no lower bound) stays the answer for everyone else ([smc-charge](smc-charge.md) §2).
The menu of Z3 widens that circle; §3.5 places it.

## 3. The seven points

### 3.1 Distribution form: a Homebrew formula over a release tarball

| Option | What it costs a user | Verdict |
|---|---|---|
| A. Release tarball by `curl` | no quarantine; a browser download is quarantined, and a quarantined program needs "Open Anyway" in System Settings with the admin password (whether `tar` passes the mark on to the three files: not measured) | kept as the asset everything points to, and the path for people without Homebrew: Zontan's own compiler is published this way |
| B. Formula in our tap, prebuilt binaries | `brew install`, no quarantine (M5), `brew upgrade`, `brew uninstall`; the root step stays one `sudo` line | **chosen** as the path the README leads with |
| C. Formula that builds from source | needs a `zontan` formula, which does not exist | rejected; trigger: a `zontan` formula |
| D. `homebrew-core` | wants a source build, a `zontan` formula in core and a known project | rejected |
| E. Cask | casks are quarantined, so an unsigned program is blocked; `homebrew/cask` disables casks that fail Gatekeeper from September 2026 | rejected without Developer ID |
| F. `.app` bundle | a browser download is blocked as in A; a bundle gives a name and an icon only ([desktop-shell](desktop-shell.md) §4) | with the menu, and only with Developer ID |
| G. `.pkg` | runs as root with no `SUDO_USER`, so the installer must learn the user another way; an unsigned package is blocked; scripts are shell | rejected |
| H. `SMAppService` | an app bundle, the ServiceManagement framework at the macOS boundary ([direction](../direction.md) §6.1 grows again), an Apple-issued signature | rejected; trigger: Developer ID and an app bundle |
| I. Developer ID and notarization | 99 USD a year; the developer's name in Login Items instead of "Unknown Developer" (M4); browser downloads without "Open Anyway" | not for 0.1; the user's decision when a `.app` for people without a terminal is wanted. M2 shows the route is open |

The user's path:

```
brew install zontan-lang/tap/zattery        (after the trust step of M6)
sudo zattery-setup install
zattery hold 70 80
```

Without Homebrew, into a directory root owns, so nothing the user's processes can change is run as root (the
tarball holds the three programs, `README.md` and `LICENSE`):

```
curl -fLO https://github.com/zontan-lang/zattery/releases/download/v0.1.0/zattery-0.1.0-macos-arm64.tar.gz
curl -fLO https://github.com/zontan-lang/zattery/releases/download/v0.1.0/SHA256SUMS
shasum -a 256 -c SHA256SUMS
sudo mkdir -p /usr/local/zattery
sudo tar -xzf zattery-0.1.0-macos-arm64.tar.gz -C /usr/local/zattery --strip-components 1
sudo /usr/local/zattery/zattery-setup install
```

`zattery` is then `/usr/local/zattery/zattery`; the README shows the link into `/usr/local/bin` for the bare name.
The directory stays: `remove` runs `zattery off` from it.

- Release assets: `zattery-<version>-macos-arm64.tar.gz` and `SHA256SUMS`.
- The formula (`Formula/zattery.rb`): the tarball's URL and SHA-256, `depends_on arch: :arm64`, `depends_on :macos`,
  the three programs into `bin`, and `caveats` that print the root step and the order of removal. It is Ruby because
  Homebrew reads Ruby; it is data for Homebrew, not tooling of ours.
- No `brew services`: it would run the root daemon from the Homebrew prefix, which the user owns, so any process of
  the user could replace what root runs. `zattery-setup` copies the helper to `/Library/PrivilegedHelperTools`,
  which root owns ([smc-charge](smc-charge.md) §4.5).
- **Accepted risk of the Homebrew path.** `/opt/homebrew`, its `bin` and its `Cellar` belong to the user. So
  `sudo zattery-setup install` runs a program the user's processes can replace, copies a helper they can replace
  into root's place, and runs `zattery status` and `zattery off` as root, at every upgrade again. A process of the
  user that swaps the helper in the Cellar becomes a root daemon at the next install. Homebrew cannot close this
  (every tool it installs that the user runs with `sudo` has it), and such a process could as well wait for any
  other `sudo` the user types. The README says so in one paragraph and points to the tarball path above, where
  root owns every file it runs.

### 3.2 Prebuilt, from a public compiler

- The release binaries are built on the Mac from the tagged source by the compiler of a named public Zontan commit,
  itself built from a fresh clone (`bin/zontan`). The README gives the commit, the three build lines and each
  binary's SHA-256: with that compiler anyone gets the same bytes (M1; the README claims it for a Mac, the only host
  measured).
- `std.smc` is on local main only (141abc3a; main is 15 commits ahead of `origin/main`, all of them the smc note and
  stage 1). Main is pushed first, with the user's yes, and Zattery pins that commit. A Zontan release is not waited
  for: Zattery's users need no compiler, and those who rebuild clone the pinned commit. Once a Zontan release carries
  `std.smc`, the README says "zontan <that version> or later"; no Zattery release follows from it.
- The push makes [smc-charge](smc-charge.md) public, including its "Sources" paragraph, which names the project read
  outside the clean room, the paths of that project's copies on this Mac and the session that read it. That record
  is meant to be public (it is the provenance the clean room rests on); the user sees it before the push.
- No CI for 0.1: the tests run on the Mac before each release. Trigger: a second person sending changes. The pure
  tests would run on a Linux runner too (no SMC is needed), which costs the fewest minutes of the free plan.

### 3.3 Label and paths

- **Label `io.github.zontan-lang.zattery.helper`**, the file `/Library/LaunchDaemons/io.github.zontan-lang.zattery.helper.plist`.
  Reverse DNS of the address GitHub gives the organisation (`zontan-lang.github.io`): the organisation owns no domain,
  and a label must not claim one. The helper keeps the file name `/Library/PrivilegedHelperTools/zattery-helper`:
  Login Items shows the executable's file name (M4), and a short name reads better there and in Activity Monitor.
  The request directory stays `/Library/Application Support/Zattery`.
- **This Mac moves by hand**: `sudo ./zattery-setup remove` with today's build, then the release's install. No
  migration code. That remove is also when M4's entry is watched: whether Login Items drops it with the file.
- **Owner of `wanted`**: `chown <SUDO_UID>:<SUDO_GID>`, numbers sudo sets, in place of `<user>:staff`. No group
  name and no user name lookup.
- **The other-writer check** today names one product: its launch agent file under `/Users/<user>` (the only place a
  home path is written) and its label. Replaced by a rule on what the keys hold. At each full pass the helper sorts
  what it finds into three: the band it applied; cleared (switch off, or both bounds 0), which the firmware or an
  update may do (rows 6, 17) and which is re-applied every time, as [smc-charge](smc-charge.md) §4.4 says; or a
  **foreign band**, switch on with bounds Zattery did not write. The firmware does not write a band by itself, so a
  foreign band is another program's. The first is re-applied and noted in `applied`; the second under the same
  request stops the helper's re-applying, and `applied` and `zattery status` say "another program writes the
  charge keys; Zattery stopped re-applying: remove that program, then zattery hold again". Any change of `wanted`
  starts over. No time window, so a slow writer is caught as well as a fast one, and a Mac asleep counts nothing.
  This narrows §4.6's "Zattery wins" to cleared keys, and the user approves that with §7 point 8. The system's own
  Charge Limit writes none of the keys (§11 row 15, one slider move on 26.7.3), so it does not trip the rule.
  `zattery hold` may report success while another limiter runs, until that limiter's next write; install prints
  the band `status` shows and calls a band with no request possibly another limiter's. The rule is a pure function
  in `plan.zt`, tested.
- **The parent of the request directory.** [smc-charge](smc-charge.md) §4.3 took `/Library/Application Support` to
  be writable by the `admin` group; on this Mac it is `root:admin` 0755. Where it is group-writable, a process of an
  admin user could rename `Zattery` and plant a directory whose `applied` is a link, and the root helper would
  write through it (a file grant follows a final link, §6 Z2). Install refuses unless the parent is root's and
  writable by no group or other (`/usr/bin/stat -f`; `std.fs` reports no owner).
- **Where `zattery-setup` finds the other two programs**: beside the path sudo ran, read from `SUDO_COMMAND` (the
  command and its arguments), not the current directory. With Homebrew, `sudo zattery-setup install` then works from
  any directory: `bin` holds links to all three, and `require_built`, which today demands a regular file by `lstat`,
  takes a link to one. From the tarball path of 3.1 it gives `/usr/local/zattery`. It fails closed: the text must
  end in ` install` or ` remove` and both siblings must exist there, or install stops naming the directory it looked
  in. `sudo -s`, `sudo -i`, `sudo env ... zattery-setup` and a root shell give a text that fails this test.
  `SUDO_UID` and `SUDO_GID` must be digits and the uid not 0 (today `root` is refused by name only). Not measured,
  and measured at R2 before code relies on it: the form `SUDO_COMMAND` takes on macOS for a command found on `PATH`
  and for `./`, and whether this sudo keeps the user's `PATH` (bar 2 covers it). Rejected: an argument naming the
  directory (the caveats line would carry a Homebrew path), and the helper in `libexec` (the path in `bin` is a link
  to a link).
- **The helper on `PATH`** (it is in `bin` with the others) can be run by the user by mistake. It stops at once with
  a line naming `sudo zattery-setup install` when its first write of `applied` fails, instead of looping unseen.
- **Several users.** `wanted` belongs to the user who installed last; another admin's install takes it over, and
  the first user then asks with `sudo zattery`. Install says whose `wanted` it replaces ([smc-charge](smc-charge.md)
  §4.3 chose one asking user).

### 3.4 Other Macs

- Apple silicon only: the binaries are arm64, and Zontan has no x86-64 macOS target. The formula refuses other
  machines (`depends_on arch: :arm64`) and macOS before 11, which the binaries declare (M7). Only 26.7.3 was run;
  the README says so, and the install gate below covers a macOS whose firmware lacks the keys.
- The keys were seen on one Mac (Mac16,8, macOS 26.7.3). Where they are missing nothing is written: `hold`, `off` and
  the helper read all three keys before any write (`read_firmware` in `keys.zt`), and a missing key is `NoSuchKey`
  with the message "this Mac has no key ...: its firmware has no charge band Zattery knows".
- **Install gate**: `zattery-setup install` runs `zattery status` first and refuses when it exits non-zero, showing
  its message. No daemon is installed on a Mac where it can do nothing. No new exit code: `status` already fails
  when a key cannot be read.
- **0.1 is a pre-release.** The README says "verified on one Mac: Mac16,8, macOS 26.7.3" and keeps a table of
  models users report: model, macOS version, a link to the report, what held (the band, a night asleep, a restart).
  An issue form asks for `sysctl hw.model`, `sw_vers -productVersion`, `zattery status` before and after a `hold`,
  and `pmset -g batt` an hour later. 0.1 stays a pre-release until a second model is reported holding a band.
- **A second Mac before publishing**, if the user can borrow one: `zattery status` from the tarball, with no install
  and no write, tells in a minute whether its firmware has the keys. Recommended, not a gate: the install gate and
  the pre-release mark already bound what a Mac without the keys can suffer.
- Not built: other keys for other firmware ([smc-charge](smc-charge.md) §4.7). Trigger: a report from a Mac that
  lacks these keys and a way to measure that Mac.

### 3.5 The menu (Z3): not in 0.1

- 0.1 is the command and the helper. The menu is not built yet; the people who install with Homebrew use a
  terminal; and what 0.1 is for, reports from other Macs, does not depend on the menu.
- 0.2 brings it through the same formula and `zattery-setup` (a fourth binary and
  `/Library/LaunchAgents/io.github.zontan-lang.zattery.menu.plist`, as [smc-charge](smc-charge.md) §4.5 plans). It needs no signature: it
  asks for no permission the system remembers by code identity, unlike the input method of
  [desktop-shell](desktop-shell.md) §4.
- An `.app` with Developer ID (3.1 I) is the step after that, and only when the user wants people without a terminal
  as users.

### 3.6 Public repositories

- `zontan-lang/zattery`, the organisation of the language and its libraries. One root commit with the public identity
  of `zontan-csv`'s root commit; the four local commits carry the work identity and never leave this Mac. Default
  branch `main`. `LICENSE` as it is: Apache-2.0 WITH LLVM-exception with the user's copyright line, as Zontan and the
  libraries.
- Before the root commit the tree is searched for the work address, any mention of the tools that helped write it,
  the other limiter's names (they go with 3.3) and home paths; none may remain, in any file or commit of either
  repository.
- The README is rewritten for users: what it does, install, use, update, removal, the Macs reported, build from
  source, how it works. The design stays in Zontan's notes and is linked.
- `zontan-lang/homebrew-tap`: one root commit, `Formula/zattery.rb`, a short README, the same licence. Later
  formulae (a `zontan` one) go there too.

### 3.7 Update and removal

- **Version.** `plan.zt` gets `VERSION`. The helper starts each `applied` line with `helper <version>:`; `zattery
  status` compares it with its own and on a difference prints "the helper is <a> and this zattery <b>: run sudo
  zattery-setup install". The comparison is pure and tested.
- **Update**: `brew upgrade zattery`, then `sudo zattery-setup install`. Homebrew does not touch root's copy of the
  helper; install already stops it, puts the new one in place by a rename, restarts it and keeps `wanted`
  ([smc-charge](smc-charge.md) §6, Z2). The version line catches a forgotten second step; the caveats name it.
- **Removal**: `sudo zattery-setup remove`, then `brew uninstall zattery` and `brew untap zontan-lang/tap`. The order
  matters: remove runs `zattery off`, so no band stays in the firmware. For an install whose programs are gone
  (uninstalled first, a deleted directory), the README gives the lines by hand: `sudo launchctl bootout
  system/<label>`, then `sudo rm` of the launchd file, the helper and the request directory; the band stays in the
  firmware until a `zattery off`, and the README says so.
- **Login Items.** The user can switch `zattery-helper` off there (M4). What `launchctl bootstrap` returns then, and
  what the helper does, is measured at R5; `zattery status`'s "no word" message and a failed `bootstrap` in install
  name the switch, since "run sudo zattery-setup install" does not help a user who turned it off. Whether the entry
  leaves with the launchd file is watched at the same time; if it stays, the README says how it looks.

## 4. What changes in Zattery before 0.1

| # | Change | Test |
|---|---|---|
| 1 | Label and launchd file name (3.3) | the plist text test |
| 2 | `chown` with `SUDO_UID:SUDO_GID`, both checked as digits, the uid not 0 | pure check; the chown by hand at R5 |
| 3 | The foreign-band rule in the helper; the named check removed; install prints the band `status` shows and names a band with no request as possibly another limiter's | pure rule in `plan.zt`: ours, cleared and the first foreign band re-applied, the second foreign band stops, a new request resets |
| 4 | Siblings beside `SUDO_COMMAND`'s path, refused unless the text ends in ` install` or ` remove` and both siblings exist; `require_built` takes a link to a regular file (Homebrew's `bin`) | pure function on the variable's text; the refusals |
| 5 | The install gate on `zattery status` | by hand on this Mac (passes); the refusal path by a `status` that fails (`SmcUnavailable` on Linux) |
| 6 | Install refuses when `/Library/Application Support` is not root's or is writable by its group or others (`/usr/bin/stat -f`) | pure check of the `stat` text |
| 7 | Install says whose `wanted` it replaces when another user owned it | by hand |
| 8 | The helper stops when its first write of `applied` fails | by hand, run as the user |
| 9 | `VERSION`, the helper's line, `status`'s comparison; the "no word" message and a failed `bootstrap` name the Login Items switch | pure comparison; the switch by hand at R5 |
| 10 | The user README (with the by-hand removal and the accepted risk), the issue form | read before the root commit |

As built (zattery master 8d7bbdf, after the review of the branch): a switch value other than off (0) and on (2)
counts as a foreign band, not as cleared. When the read-back after the helper's own write differs from the target,
the helper keeps that state and leaves it alone, reported as "the firmware did not keep it", instead of counting it
as another program's band: §3.3's "the firmware does not write a band by itself" is not proven on every model. A
changed request stays pending until a pass reaches the decision, so a failed read does not lose the reset. The
count lives in the helper's memory: a restart of the helper (install, reboot, launchd) starts it over. The tarball
path extracts with `--no-same-owner`, since tar run by root keeps the archive's owner otherwise.

About 200 lines of Zontan with their tests. The helper's 5-second period (bar 4 of smc-charge) is settled by
its own sample, outside this list.

## 5. Bars of the release

| # | Bar |
|---|---|
| 1 | The release binaries are byte-identical to a build by the compiler of the pinned commit from a fresh clone |
| 2 | Files installed by the formula carry no `com.apple.quarantine` (M5 confirmed) and have the release's SHA-256 (Homebrew re-signs some kegs), and `sudo zattery-setup install` runs from the home directory |
| 3 | On this Mac, after the move of 3.3: `zattery status` says the band is held, the helper answers within 10 seconds, Login Items shows `zattery-helper` |
| 4 | The three binaries' sizes reported (bar 6 of smc-charge) |

R4 as built (2026-12-18): the compiler of a fresh clone of the private repository at 06348ec3, bootstrapped from
the seeds in 18 s, and this Mac's compiler build the same bytes from zattery master 647f31c, in two directories
(bar 1): `zattery` 446,163 bytes `2d981f0d…`, `zattery-helper` 446,435 bytes `77e7d05e…`, `zattery-setup` 342,579
bytes `82f5258f…` (bar 4). The tarball holds them with owner root:wheel, `README.md` and `LICENSE`. R3 as approved
read "Zontan main pushed" as public; `origin` is the private repository, and `zontan-lang/zontan` gets only replayed
releases (direction §9), so `std.smc` is public with the next Zontan release that may add a module (0.3, not 0.2.x).
Until then the README's compiler commit stays `@ZONTAN_COMMIT@`, and R6 waits.

R5 as built (2026-12-18, the user typed every `sudo`). The old build's `sudo ./zattery-setup remove` stopped the
helper, wrote `off` and removed the helper, the `zattery.helper` launchd file and the request directory; Login
Items showed `zattery-helper` before and dropped it with the files (M4: the entry leaves with the launchd file, so
the README needs no line for a leftover entry). The tarball path of 3.1 gave root:wheel files with no extended
attribute and the SHA-256 of R4; install started `io.github.zontan-lang.zattery.helper` and Login Items showed
`zattery-helper` again. `zattery hold 70 80` returned in 4.04 s with the band held, and `status` named helper 0.1.0
(bar 3). The Login Items switch (3.7): switched off, launchd unloads the job (no label in `launchctl print system`,
none in `print-disabled`), the files stay and the firmware keeps the band. `sudo zattery-setup install` with the
switch off succeeds: `bootstrap` returns no error and the helper runs and re-applies, while the switch still shows
off. Switching it on, with no dialog, restarts the job (a new pid, `runs` 1); install after it stops and starts the
helper as usual. So on macOS 26.7.3 a failed `bootstrap` never names the switch; the three-minute "no word" warning
of `status` is what tells a user who switched it off. The README says that switching on restarts the helper and that
an install while off runs it under a switch that shows off. Restart on power, 2026-12-19: a helper switched off in Login Items stays off after a shutdown and start (no process, `helper:` line still the old record), and the firmware then holds no band (all keys 0, battery charging), so a user who switches the helper off and restarts has no limit until the switch is on; switching on restored the band within a minute. Not measured: a helper started under a switch that shows off, across a restart.

## 6. Steps

Each **yes** is asked when the step is reached; each **write** changes or may change an SMC key and the user runs it.

| Step | Content | Needs |
|---|---|---|
| R1 | This note approved | the user |
| R2 | First the user runs two read-only lines: `sudo printenv SUDO_COMMAND`, and `sudo ./printenv SUDO_COMMAND` in a directory holding a copy of it (the forms of 3.3). Then §4 on a branch of the local `zattery` repository, tests; one review before anything leaves the Mac (a root path) | R1 |
| R3 | **yes**: Zontan main pushed (`std.smc` public, preview) | R2 |
| R4 | The release built by a fresh clone's compiler at the pushed commit; bar 1 | R3 |
| R5 | **write**, by the user: old `remove`, then the release's install from `/usr/local/zattery`; bar 3; the user turns the Login Items switch off and on once, and what `bootstrap` and `status` say is recorded (3.7) | R4 |
| R6 | **yes**: `zontan-lang/zattery` created, root commit pushed, tag `v0.1.0`, a pre-release with the tarball and `SHA256SUMS` | R5 |
| R7 | **yes**: `zontan-lang/homebrew-tap` created and pushed; on this Mac the trust step, `brew install`, `xattr` and SHA-256 of the three files, `sudo zattery-setup install` from the home directory (**write** by the user); bar 2 | R6 |
| R8 | A second model reported: the pre-release mark comes off | a user |

## 7. Expensive to reverse: for the user's approval

1. **A Homebrew formula in our tap, prebuilt binaries, as the way in**; the tarball by `curl` into a root-owned
   directory beside it; no `.app`, `.pkg`, cask or `SMAppService` for 0.1. The Homebrew path's root boundary starts
   at root's copy of the helper, an accepted and stated risk (3.1).
2. **No paid Apple membership for 0.1** (99 USD a year). Login Items shows "Unknown Developer"; a browser download
   needs "Open Anyway". Revisited with a `.app` for people without a terminal (3.1 I, 3.5).
3. **The label `io.github.zontan-lang.zattery.helper`**: fixed at the first install on another Mac (3.3).
4. **`zontan-lang/zattery` and `zontan-lang/homebrew-tap`**, root commits, the public identity, the licence (3.6).
5. **Zontan main pushed as the compiler Zattery pins**, with the smc note's "Sources" paragraph public (3.2).
6. **0.1 without the menu**, a pre-release verified on one model, refused at install where the keys are missing
   (3.4, 3.5).
7. **Update and removal** as two commands each, the version line as the guard, by-hand lines for a lost install,
   Login Items named when the helper is switched off (3.7).
8. **A band someone else wrote stops Zattery** after the second sighting under one request, where
   [smc-charge](smc-charge.md) §4.6 had "Zattery wins"; cleared keys are still re-applied every time (3.3).

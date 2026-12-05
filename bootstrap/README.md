# Bootstrap

Three seeds build the compiler from `compiler/`:

- `zontan-macos-arm64`: `compiler/zontan.zt` built as a native macOS arm64 executable. A Mac needs nothing else.
- `zontan-linux-arm64` and `zontan-linux-x86-64`: static ELF builds for Linux. Those hosts need nothing else.

Other hosts are unsupported: `bin/zontan` and `bootstrap.sh` print an error and exit non-zero.

```sh
bootstrap/bootstrap.sh                 # host target: macos on a Mac, linux elsewhere
bootstrap/bootstrap.sh --target linux  # on a Mac: Linux arm64 stages in Docker
```

1. The seed builds stage1 for the target (the Mac seed cross-builds a Linux stage1)
2. stage1 builds stage2, stage2 builds stage3, and the script fails unless stage2 == stage3
3. stage2 rebuilds the wasm seed (`--target wasm`, kept in the work directory: verify runs it through the engine) and the
   script reports whether the committed seeds are current
   (the macOS seed is compared with a macos stage2; the two Linux seeds are cross-built by stage2 and compared)

Stages run directly when the target is the host, and in `docker run --platform linux/arm64 alpine` for a Linux
target on another host. The work directory is `$ZONTAN_BOOTSTRAP_DIR` (default `~/.cache/zontan-native/bootstrap`,
under `$HOME` so Docker can mount it); the compiler ends up at `<work>/stage2`. A native Mac run takes about 18s.

The seeds are refreshed only when `compiler/` starts using something the old seeds cannot compile: the output of a
bootstrap depends on `compiler/`, not on the seed, so an older seed still ends in the same stage2. The script prints
the copy commands.

`bin/zontan` uses the seeds the same way: on first use after a change it builds `compiler/` in two stages (seed ->
stage1 -> compiler) into `$ZONTAN_CACHE` (default `~/.cache/zontan/<checksum of compiler/*.zt>`), natively on a Mac
(macOS seed) and on Linux arm64 and x86-64 (native Linux seeds), then runs it. On any other host it prints the
same error as `bootstrap.sh`.

## The seed chain

`bootstrap/chain.sh` checks that the committed seeds descend from the seeds before them. `chain/points.txt` lists the
seeds of release 0.1.0 and then every later commit that changed a seed, each with its bridge kind and the sha256 of
its linux-arm64 stage2. The script builds the last point with the previous point's compiler: it must reach a fixed
point (stage2 == stage3) and the listed hash, and its `--target macos-arm64` and `--target linux-x86-64` builds must
equal its committed seeds.

A point is `direct` when the previous compiler builds the commit's `compiler/`, and `patch` when the commit's
compiler uses a std item the same commit adds: the previous compiler then first builds the commit's source with
`chain/<commit>.patch` applied (a small diff that removes those uses), and that bridge builds the commit.

```sh
bootstrap/chain.sh   # the newest point, from the previous point's compiler, in Docker linux/arm64 (about 30 s)
```

The previous point's compiler comes from the last run (`<work>/kept/`) or from that commit's committed linux-arm64
seed, whose hash must be the listed one. A listed point whose commit is absent from the repository stands for the
root commit. The work directory is `$ZONTAN_CHAIN_DIR` (default `~/.cache/zontan-native/chain`); each run uses a new
subdirectory, because Docker Desktop's file sharing can show a stale view of a directory the host removed and made
again. The run needs Docker.

Refresh rule: every seed refresh is a chain point. Refresh the seeds from exactly the `compiler/` being
committed (bootstrap.sh's copy commands), never from a tree that differs from the commit. When the previous point's
compiler cannot build the new `compiler/` (it uses a std item the same change adds), put the bridge in
`bootstrap/chain/pending.patch` in the same change. `chain.sh` then replays the tree as a pending point: from the
last point's compiler to a stage2 equal to the tree's linux-arm64 seed, and cross builds equal to the other two
seeds. The commit id is known only after committing, so the next commit appends the line `chain.sh` prints to
`points.txt` (and renames `pending.patch` to `<commit>.patch`); until then `chain.sh` fails, naming the line.

Verify runs `chain.sh` when the tree's linux-arm64 seed is not the last point's or `bootstrap/chain*` differs from
main.

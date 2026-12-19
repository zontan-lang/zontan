# Note: S10 and the publication (gate 1)

Status: note APPROVED by the user 2026-12-02 (§5 answered). Scope from [sources](../sources.md) §10 row S10 and §10.4, and from the decisions of
2026-12-02 in [direction](../direction.md) §8: publication is from a new root commit, the full history stays private,
one rehearsal CI run on a staging repository comes first. Licence stays provisional; this note adds no `LICENSE`.

## 1. State on main 8187423

- `sh tools/third_party_check.sh --strict` fails on one file only: `THIRD_PARTY.md`. `compiler/stdlib.zt` and the three
  seeds no longer hold any licence marker; their allowlist lines are stale.
- `tools/upstream_sources.txt` has no `ported` row left (7 `vectors`, 3 `oracle`, 1 `not ported`).
- The seeds (last chain point 55d620a) embed the std sources of that commit through `compiler/stdlib.zt`, so they
  still carry the TLS port S9 deleted from the tree (its `hostname_in_sni` tests are visible in `strings`).
- `tools/verify.sh` fills the vectors cache from the `ci-vectors` release asset when `GH_TOKEN` is set (5a5b03f,
  2026-11-25: crt.sh failed from CI). `tools/tls_vectors.py` is the other path: sources at their pins, then
  `tests/tls/vectors.sha256`. Its signature and limbo files carry verdicts from `go run` with the local toolchain, so
  their hashes hold only with Go 1.26.5 (the pin in `upstream_sources.txt`); the CI runner's preinstalled Go is not that.
- `bootstrap/chain.sh` reads every point's `compiler/` and seeds with `git archive` / `git cat-file` by commit id.
- Tracked text names a host alias and a `user@hostname` in three notes.

## 2. Stage S10a: the tree (private repository, branch `s10`)

1. **Delete** `THIRD_PARTY.md` and `tools/third_party_files.txt`. `tools/third_party_check.sh` loses the allowlist and
   the `--strict` flag (strict is the only mode); its two self-exemptions (`tools/third_party_check.sh`,
   `docs/sources.md`) stay. Verify runs it outside the `vectors.sha256` block, on every run.
2. **Docs that point at `THIRD_PARTY.md`.** The "Temporary" paragraphs of `lib/doc/http-client.md`,
   `lib/doc/std.crypto.md`, `lib/doc/std.postgres.md` go (no third-party code is left in a binary). Direction §8
   gate 1 row, sources §10 row S10, §10.3 and §10.4 are updated to the outcome. Notes S4-S9 and tls.md keep their
   mentions: they are records of what was true then.
3. **Seeds.** Refresh all three from exactly the committed `compiler/` (bootstrap.sh's copy commands), as a chain
   point: `direct` if 55d620a's compiler builds today's `compiler/`, otherwise `pending.patch`. Then `strings` on each
   seed shows no `hostname_in_sni` and the check finds no marker. Allowed by sources §10 as the exception to the
   no-refresh rule.
4. **Vectors without the asset.** `tools/verify.sh` drops the `gh release download ci-vectors` branch; a cold cache is
   filled only by `tools/tls_vectors.py` (and `--limbo`) and accepted only by `--check`. `ci.yml` adds
   `actions/setup-go` with `go-version: 1.26.5` before verify, so the regenerated files hash as committed. The
   `actions/cache` step stays: the fetch then runs once per change of `vectors.sha256`. crt.sh keeps its retry loop.
5. **Chain without history.** In `chain.sh`, a listed point whose commit is absent from the repository resolves to
   the repository's root commit, and only for the last listed point; the existing stage2 and seed hash checks then
   decide. So in the public repository `--last` (and verify's "seed differs from the last point" test) works from
   the root's seeds, and the next refresh there becomes a normal point.
6. **`bootstrap/README.md`.** The chain section says that the public seeds are the starting point and that a listed
   point whose commit is absent stands for the root commit.
7. **Hygiene of the tree.** Replace the host alias and `user@hostname` in the three notes with "a second x86-64 host".
   Grep the tree for key and token shapes (`ghp_`, `github_pat_`, `AKIA`, `xox`, `-----BEGIN` outside `tests/tls` and
   the fixtures made by `make.go`) and for files `.git/info/exclude` hides being tracked; findings go to the user.
   Script names in notes (`zt-x64-golden/run.sh`, ...) are the author's local tools outside the repository; they record how a number was measured.
8. **Verify.** Seeds changed, so all three: Ubuntu `verify.sh --host`, Docker `verify.sh` (runs `chain.sh --last`),
   `verify.sh --mac`, one at a time. Plus `third_party_check.sh` on the tree and a cold-cache run of step 4 locally
   (`ZONTAN_VECTORS_CACHE` empty, Go 1.26.5): `--check` must pass. Merge into main; push only on the user's word.

After the merge, the `ci-vectors` release of the private repository is deleted (with the user's word: it holds the
converted third-party vectors, and nothing reads it any more).

## 3. Stage S10b: the root commit and the rehearsal

1. **Rehearsal root.** `git commit-tree main^{tree}` with no parent, on a local branch `public-rehearsal`; author and
   committer are the identity the user picks for publication (§5).
2. **Staging repository.** A new private repository (name proposed `zontan-staging`), root pushed as `main`. The push
   triggers `ci.yml`'s `linux-x86-64` job only (the full matrix is dispatch-only, and macOS minutes count tenfold on a
   private repository). Recent runs of that job took 30-55 min; with a cold vectors cache add the fetch. Read the
   month's Actions usage first; never a paid budget.
3. **Pass means:** vectors regenerated and `--check` ok without the asset, `chain.sh` not needed (tree seeds equal the
   last point's), golden and the strict check green. A crt.sh failure there stops the stage and comes back to the user
   with the log; no fallback source is added without a note. That note is [real-chains](real-chains.md): approved and
   done 2026-12-02, the real chains are committed and nothing fetches from crt.sh.
4. **Delete** the staging repository after the run.
5. **Publication root.** Made when the licence is final, so `LICENSE` is in it: `git commit-tree` from the tree of
   main at that time (S10a merged, licence commit on top). The public repository receives that one commit. Afterwards
   development continues on the public line; the private repository keeps the old history read-only under a tag
   `private-history`, and local clones run `git replace --graft <public root> <private main>` so `git log`, `blame`
   and the commit ids in notes and memory still resolve locally (replace refs are not pushed).

## 4. What this does not do

No change to std, compiler or runtime code beyond the refreshed seeds. No new fetch source for the real chains. No
history rewrite of the private repository. Gate 4 runs and the goal-4 release measurement are separate threads.

## 5. For the user

1. Approve the note (steps of §2 and §3). Approved 2026-12-02.
2. Publication identity: author and committer name and address of the root commit. Decided 2026-12-02: the user's personal address.
3. The two outward steps of §3, each asked again at its time: create and push to the private staging repository, then
   delete it; and delete the `ci-vectors` release after S10a merges.

## 6. Results

S10a, 2026-12-02, branch `s10`: 5a5079c (scripts, CI, docs), 79e8ff7 (seeds), 6656e02 (chain point).

- `third_party_check.sh` ok on the tree; no seed holds `hostname_in_sni` or a licence marker.
- Chain point 79e8ff7 is `direct`.
- In a repository holding only a root commit: `--last` passes with the last point absent and, after one more point,
  with the previous point absent. §2.5 said "only for the last listed point"; the previous
  point also resolves to the root, for its start compiler only, because the hash check guards it and otherwise
  `--last` stops working after the first public refresh.
- Verify: Ubuntu x86-64 ok (golden 643/0 native and no-opt, wasm 425/0), Docker arm64 ok (930/0, 930/0, 425/0,
  `chain.sh --last`), macOS ok (939/0, 930/0, 425/0). Docker and macOS ran at the same time.
- Cold vectors cache, Go 1.26.5: **not passed**. The 15 files that do not use crt.sh and `limbo.txt` regenerate with
  the committed hashes. `real/*.pem` was not rebuilt: crt.sh answered 404, 502 or 429, and one certificate
  (`7dc4d85c…`, github.com leaf) failed 15 tries over 5 minutes after having answered 200 earlier the same evening.
  The tool writes nothing unless every fetch succeeds. A cold CI run depends on crt.sh in the same way (§3 step 3).
- Tree hygiene, for the user: no token shapes. `bench/tasks/026-https-pages/certs/` holds test private keys made by
  its `make_certs.sh`. One line of `bench/results/run25-small-low-pysub-plain-classes.jsonl` holds a pytest traceback
  with a `/Users/<name>` path.
- Review fixes: the check now fails outside a git checkout (verify prints that it skipped it there, as on the Ubuntu
  recipe's copy, so the Ubuntu run above did not run it) and scans binary files, the seeds included.
- Open for S10b: `--last` in the public repository rebuilds the last point from the root's `compiler/`. If
  `compiler/` changes between 79e8ff7 and the publication root, the root needs its own seed refresh point first.
- Staging run 46924627086, 2026-12-02: attempt 1 failed on crt.sh (HTTP 502, 16:26 UTC). The rerun was still `queued`
  with no job at 16:48 UTC. The cold run of §3 step 3 is not passed; it waits for a new rehearsal root after
  [real-chains](real-chains.md).

S10b rehearsal, 2026-12-03: **passed** on the tree of main f581870, run 47055941814; the cold run of §3 step 3 is
green. Details and the deviation from a parentless commit: [real-chains](real-chains.md) §8. Left: delete the staging
repository (§3 step 4, asked separately) and the publication root (§3 step 5).

## Sources read and not opened

Read: this repository for the design (sources §10 and §10.3 to §10.4, direction §8, the scripts, CI file, seeds and
notes named in §1, and [real-chains](real-chains.md)). Outside names, with no record of anything read of them: Go 1.26.5
(the pinned toolchain whose `go run` gave the signature and limbo verdicts, §1, used as a black-box oracle), crt.sh (a
certificate fetch service whose failures are measurements, §6) and the GitHub Actions `setup-go` and `cache` actions (§2
step 4). The third-party material the note removes is named, not read: the earlier TLS port that the seeds still carry
(§1), the converted third-party vectors of the `ci-vectors` release (§2), and the `THIRD_PARTY.md` allowlists. No record
of what was not opened.
Section added 2026-12-10 from the note's text and its commit messages; the sessions that wrote the note kept no reading
list.

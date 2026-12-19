# Note: the real certificate chains at publication

Status: APPROVED by the user 2026-12-02 (option A); the push of §5.7 is asked separately. Opened by
[s10-publication](s10-publication.md) §3 step 3: "a crt.sh failure there stops the stage and comes back to the user
with the log; no fallback source is added without a note". This is that note.

## 1. State on main ad8fc3d

- Two tests of `lib/std/tls_cert.zt` ("real chains parse", "real chains verify ... at 2026-12-01") read
  `real/github.com.pem`, `real/letsencrypt.org.pem` and `real/roots.pem` from the vectors cache: nine certificates,
  11.8 KB. They are the only place where verify meets certificates a public CA issued; x509-limbo and
  `tests/tls/certs` are synthetic, and `tests/tls/live.zt` is not part of verify.
- `tools/tls_vectors.py` fetches each certificate from crt.sh by SHA-256 and writes nothing unless all nine arrive.
  `tests/tls/vectors.sha256` pins the three files; a missing file fails verify, it never skips ([sources](../sources.md) §8).
- crt.sh failed every cold fetch tried on 2026-12-02: locally (404, 502, 429; one certificate failed 15 tries over
  5 minutes) and on the rehearsal run 46924627086 of the staging repository, attempt 1 (HTTP 502 after the retries,
  6 minutes into the job). The run's attempt 2 was still queued when this note was written.
- CI on the private repository is green only through `actions/cache` (key = hash of `vectors.sha256`, evicted after
  7 days without use). The `ci-vectors` release that used to cover a cold cache is deleted.
- The three files exist on every development host's cache and in a local backup
  (`~/.cache/zontan-native/ci-vectors-backup/vectors.tar.gz`); their hashes equal the manifest's (checked today).

So today a fresh clone and a cold CI run of the public repository pass or fail with crt.sh.

## 2. What was found

**No source but Certificate Transparency data holds the two leaves for long.** Validity of the nine:

| File | Certificate | Valid until |
|---|---|---|
| github.com | leaf `7dc4d85c…` (Sectigo DV E36) | 2027-01-27 |
| | Sectigo DV E36, Sectigo Root E46 cross-signed by USERTrust ECC | 2036, 2038 |
| letsencrypt.org | leaf `bf23019b…` (Let's Encrypt YE2) | 2027-02-01 |
| | YE2, Root YE, ISRG Root X2 cross-signed by X1 | 2028, 2032, 2032 |
| roots | ISRG Root X1, USERTrust ECC | 2035, 2038 |

The seven CA certificates have durable homes (their issuers' repositories; both roots are also in the build host's CA
bundle, checked on macOS). The two leaves do not: their servers stop presenting them within two months, and after
that only CT data has them. crt.sh is the one service that serves CT data by certificate hash without an account. The
logs themselves serve by log index and are retired after their expiry window (retirement dates not looked up per
log). The test needs the leaves: names, SCT lists, policies and key usage of real issuance sit there.

**Both issuers permit copying their certificates.** Read today:

- ISRG CP/CPS v6.3 (2026-10-29, `letsencrypt.org/documents/isrg-cp-cps-v6.3/`) §9.5: "Certificate and revocation
  information are the property of ISRG. ISRG grants permission to reproduce and distribute certificates on a
  non-exclusive and royalty-free basis, provided that they are reproduced and distributed in full."
- Sectigo TLS CP/CPS v6.3.0 (effective 2026-11-30, `sectigo.com/uploads/legal/TLS-Combined-CP-CPS-v6.3.0.pdf`)
  §9.17.3: "Certificates are the property of Sectigo. Sectigo gives permission to reproduce and distribute
  Certificates on a nonexclusive, royalty-free basis, provided that they are reproduced and distributed in full."
  (USERTrust ECC is Sectigo's root.)

Neither asks for a notice, an attribution or a licence file. The one condition is "in full": whole certificates,
unmodified. This is a reading of the two texts, not a lawyer's opinion.

S1 took the certificates out of the tree as third-party data without reading these terms, and with crt.sh assumed
reachable. Both facts are new.

## 3. Options

| | Cold run needs | The real-chain gate | Rules of sources.md | Moving parts |
|---|---|---|---|---|
| A. Commit the three files under `tests/tls/real/` | nothing | unchanged, runs offline | §8, the end state and rule 0 gain one named exception | none; the crt.sh code goes |
| B. A mirror we own (a second public repository), fetched by hash | GitHub raw, which Wycheproof and x509-limbo already need | unchanged | text unchanged | one more repository to keep for as long as the tests exist |
| C. Other upstream sources | crt.sh still, for the two leaves (§2) | unchanged | unchanged | issuer URLs, host bundle, fallbacks |
| D. Skip the two tests when the files are missing | nothing | gone on every cold CI run, silently | breaks "never skips" | none |

- C does not reach the goal: it lowers nine crt.sh requests to two.
- D removes the gate exactly where nobody looks: a cold cache means absent files means a green run without the test.
- A and B are the same act in substance. In both, this project redistributes the nine certificates under their
  issuers' permission; B only moves them one repository away and pays for it with a network dependency and a second
  repository that must never disappear.

## 4. Decision (recommended): A, with the exception written down and machine-checked

The three files are committed as `tests/tls/real/github.com.pem`, `letsencrypt.org.pem` and `roots.pem`.

What stays true: no third-party code anywhere; no licence notice of any party (direction §8 gate 1 is "no third-party
code or licence notice" and holds as written); nothing third-party in the compiler binary or the seeds (the files are
outside `lib/` and are never embedded); every other vector is still fetched and never committed.

What changes: "no third-party data in the repository" becomes "none, except the nine certificates of
`tests/tls/real/`". Sources §8 says why they differ from every other corpus: their issuers permit reproduction in full
and ask for nothing in return, they are sent to every client of those servers and published in CT logs, and no
durable source serves them by hash.

The exception cannot grow by accident. `tools/third_party_check.sh` fails unless the files tracked under
`tests/tls/real/` are exactly the `real/` rows of `tests/tls/vectors.sha256` with those hashes, and
`tools/tls_vectors.py` fails unless every certificate in them hashes to an entry of `REAL_CHAINS` or `REAL_ROOTS`. The
hash check is also what keeps the issuers' condition: a certificate that still has its CT hash is whole and
unmodified. A new certificate there needs its issuer's terms read and recorded in sources §8 first.

The chains never need renewal: the tests verify at the fixed `REAL_CLOCK` (2026-12-01).

If the tree must stay free of third-party bytes without exception, the answer is B, not C or D.

## 5. Changes after approval (branch `real-chains`)

1. **Files.** Copy the three files from the cache into `tests/tls/real/`; their hashes must equal the manifest's.
2. **`tools/tls_vectors.py`.** `real_chains()` reads `tests/tls/real/`, checks each certificate's SHA-256 against
   `REAL_CHAINS` and `REAL_ROOTS`, and writes the cache copies as before. `crt_sh_pem`, `fetch_with_retries` and
   `CRT_SH` go. The std tests keep reading `$ZONTAN_TLS_VECTORS/real/`, so `lib/std`, `compiler/stdlib.zt`, the seeds,
   `vectors.sha256` and the CI cache key do not change, and S10b's "compiler changed, refresh the seeds at the root"
   case is not triggered by this.
3. **`tools/third_party_check.sh`.** The rule of §4, with a line in its usage text.
4. **`tools/upstream_sources.txt`.** The crt.sh row becomes: committed under `tests/tls/real/`, nine hashes, issuers'
   terms in sources §8 (it says seven today; the two roots were not counted).
5. **Docs.** Sources: decisions at a glance (rows "Test data" and "End state"), §8 (first bullet and "Real
   certificates", with the two quotes, versions and dates of §2), §10.1 (rule 0), §10.3 (the inventory row), §10.4.
   S10 note: §3 step 3 points here, §6 gets the rehearsal results. No README or direction wording changes.
6. **Verify.** A cold-cache run locally (`ZONTAN_VECTORS_CACHE` empty, Go 1.26.5): `--check` ok with no request to
   crt.sh. `third_party_check.sh` ok on the tree, and failing on a tampered or extra file under `tests/tls/real/`.
   Ubuntu `verify.sh --host`. No Docker or `--mac` run: nothing in std, compiler, runtime or seeds changes.
7. **Rehearsal.** After the merge, a new rehearsal root from main's tree, pushed to the staging repository, must give
   one green cold run (S10 note §3 step 3). The push is asked for at its time.

## 6. What this does not do

No change to std, compiler, runtime or seeds. No new fetch source. No other certificate, vector or corpus is
committed. The licence stays provisional. Deleting the staging repository stays a separate question.

## 7. For the user

1. Approve A (§4): nine certificates in the tree as a named, checked exception. Or choose B. Answered 2026-12-02:
   A.
2. The outward step of §5.7, asked again at its time: push a new rehearsal root to the staging repository.

## 8. Results

Steps 1-6, 2026-12-02, branch `real-chains`:

- The three files in `tests/tls/real/` have the manifest's hashes.
- Empty vectors cache, Go 1.26.5: `tls_vectors.py`, `--limbo` and `--check` ok (19 files), `vectors.sha256` unchanged.
  Nothing under `tools/`, `tests/`, `lib/` or `.github/` requests crt.sh; one pin row keeps its URL as provenance.
- `third_party_check.sh` ok on the tree; it fails on a changed, an extra and a removed file under `tests/tls/real/`
  (the three passed before the rule was written).
- Ubuntu x86-64 `verify.sh --host`: ok (golden 643/0 native and no-opt, wasm 425/0, fuzz seeds 1-5 with no mismatch);
  it skips the third-party check there, which was run by hand above.
- No Docker or `--mac` run. Step 7 (rehearsal push) is open.

Step 7, 2026-12-03: **passed.** Staging run 47055941814 (`linux-x86-64`, 40 m 46 s) on the tree of main f581870:
vectors cache not found, `third_party ok`, `vectors ok: 19 files`, golden 643/0 native and no-opt, wasm 425/0,
`verify: ok`, vectors cache saved.

- Deviation: the commit that ran (0e6e3a62) is not a root. It carries the f581870 tree with the old root c843b49 as its
  parent. Three force pushes between parentless roots (dae29bd on 2026-12-02; 2739919b and c843b49 on 2026-12-03)
  created no run and no check suite, with Actions enabled and the workflow active; the fast-forward did. The cause is
  presumed to be the `paths-ignore` filter with no common ancestor, not confirmed. The checkout has depth 1, so the job
  saw the same files as for a root.
- Not covered: main after f581870, including the run-limits changes under `compiler/`.

## Sources read and not opened

Read: ISRG CP/CPS v6.3 (2026-10-29) §9.5 and Sectigo TLS CP/CPS v6.3.0 (effective 2026-11-30) §9.17.3, quoted in §2
under "Read today"; sources.md §8 repeats the quotes. The nine certificates are third-party data fetched from crt.sh
by SHA-256 (§1) and committed under `tests/tls/real/` (§4); the crt.sh failures (404, 502, 429) and the Go 1.26.5
cold-cache run are measurements (§1, §8). Named with no record of a reading: Certificate Transparency logs
("retirement dates not looked up per log", §2), x509-limbo (§1), `actions/cache` and the staging repository's workflow
(§1, §8). The note names no implementation code of another project. §2 says the terms were not read before this note:
"S1 took the certificates out of the tree as third-party data without reading these terms". No record of what was not
opened.
Section added 2026-12-10 from the note's text and its commit messages.

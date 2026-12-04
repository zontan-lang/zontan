"""Regenerate the test vectors into the cache ($ZONTAN_VECTORS_CACHE, default ~/.cache/zontan-native/vectors) from their upstream sources at the pins in tools/upstream_sources.txt:
Wycheproof (C2SP/wycheproof testvectors_v1), the vectors_test.go files of golang.org/x/crypto and the RFC 8448 traces. One case per
line, fields separated by spaces, "-" for an empty field. Only 12-byte nonces: the std API takes no other size.
Signature files hold one "key" line per Wycheproof test group before its rows; each row's expected verdict is the
one Go's crypto/rsa or crypto/ecdsa gives (go run, local toolchain), so "acceptable" rows follow the port's source.

real/<host>.pem are the certificate chains of REAL_CHAINS and real/roots.pem the self-signed roots of REAL_ROOTS
that those chains lead to, copied from tests/tls/real/ after each certificate's SHA-256 is checked.

tests/tls/vectors.sha256 (committed) holds "<sha256>  <name>" per cache file; every run updates its own entries, and
--check verifies the whole cache against it without network.

--limbo instead downloads C2SP/x509-limbo's limbo.json at its pin and writes limbo.txt: per
case a line "case <id> <expected> <go verdict> <peer kind or -> <peer name or -> <validation time, Unix seconds>",
then "trusted", "intermediate" and "peer" lines, each followed by one certificate's PEM. A case without a validation
time gets LIMBO_DEFAULT_TIME (fixed, so the file is reproducible); Go's crypto/x509 Verify gives the verdict at the same time (SKIPPED for CRL,
client and max-chain-depth cases).

rfc8448.txt holds the values of RFC 8448 sections 3, 5 and 7 (text checked against its SHA-256 pin): one line
"<section> <step>/<field> <hex>" per value, the step and field names lowercased with "_" for other characters, and
"/2", "/3" after a label that repeats within a section.

go_client_tls13.txt and go_client_tls12.txt hold Go's recorded TLS 1.3 and TLS 1.2 client flows
(src/crypto/tls/testdata/Client-TLSv13-*, Client-TLSv12-*): one line "<test> <c|s> <hex>" per flow, c for client to
server, in the recorded order.

Usage: python3 tools/tls_vectors.py [--limbo | --check]
"""
import base64
import bz2
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get("ZONTAN_VECTORS_CACHE") or Path.home() / ".cache" / "zontan-native" / "vectors")
MANIFEST = ROOT / "tests" / "tls" / "vectors.sha256"
REAL_DIR = ROOT / "tests" / "tls" / "real"
LIMBO_DEFAULT_TIME = 1795335120
REAL_CHAINS = {
    "github.com": ["7dc4d85cf1e310971225bc9a9257679043a243d70a3cc2a91cc5d389892c2776",
                   "873f0ba80e3ac222656dfd04158cc15c2927d42d5d05f01dee4a47eb43a916df",
                   "ea6b89ed6907a209ff9188676fb164e7aced894b8996dfbe5ce5bbcc22de4ddd"],
    "letsencrypt.org": ["bf23019b282d3c79eaf5f0688479ec4561d390a827b61b44ce6d5dcb5b7d10f3",
                        "97658de8c68dfa98ace1e5028a63d54a1aae911b3e21471076c6850cd08cbab4",
                        "0fc0901cca2bae9e9fdbb02d50d02f1094f7b36672086991b9e897626dc485f0",
                        "ee5f7abd6981bb0255632cd8f49283451b4b18844d12040b44ee00f07b8fe2c6"],
}
REAL_ROOTS = ["96bcec06264976f37460779acf28c5a7cfe8a3c0aae11a8ffcee05c0bddf08c6",
              "4ff460d54b9c86dabfbcfc5712e0400d2bed3fbc4d4fbdaa86e06adcd2a9ad7a"]
WYCHEPROOF = "https://github.com/C2SP/wycheproof"
X_CRYPTO = "https://go.googlesource.com/crypto"
GO = "https://go.googlesource.com/go"
LIMBO = "https://github.com/C2SP/x509-limbo"
RFC8448 = "https://www.rfc-editor.org/rfc/rfc8448.txt"
RFC8448_SECTIONS = ("3", "5", "7")
NONCE_HEX_DIGITS = 24


def pin(url):
    for line in (ROOT / "tools" / "upstream_sources.txt").read_text().splitlines():
        fields = [field.strip() for field in line.split("|")]
        if len(fields) == 5 and fields[1] == url:
            return fields[3]
    raise SystemExit("no row for %s in tools/upstream_sources.txt" % url)


def fetch(url):
    with urllib.request.urlopen(url) as response:
        return response.read()


def wycheproof(name):
    url = "https://raw.githubusercontent.com/C2SP/wycheproof/%s/testvectors_v1/%s" % (pin(WYCHEPROOF), name)
    return json.loads(fetch(url))


def go_source(path):
    url = "%s/+/refs/tags/%s/%s?format=TEXT" % (X_CRYPTO, pin(X_CRYPTO), path)
    return base64.b64decode(fetch(url)).decode()


def line(fields):
    return " ".join(str(field) or "-" for field in fields)


def wycheproof_aead(name):
    return [line([test["tcId"]] + [test[key] for key in ("key", "iv", "aad", "msg", "ct", "tag")] + [test["result"]])
            for group in wycheproof(name)["testGroups"] if group["ivSize"] == 96 and group["tagSize"] == 128
            for test in group["tests"]]


def wycheproof_x25519():
    return [line([test["tcId"], test["public"], test["private"], test["shared"], test["result"]])
            for group in wycheproof("x25519_test.json")["testGroups"] for test in group["tests"]]


def wycheproof_ecdh_p256():
    return [line([test["tcId"], test["public"], test["private"], test["shared"], test["result"]])
            for group in wycheproof("ecdh_secp256r1_ecpoint_test.json")["testGroups"] for test in group["tests"]]


def go_literals(path):
    source = re.sub(r"//[^\n]*", "", go_source(path))
    entry = re.compile(r'(?:(\w+):\s*)?((?:"[0-9a-f]*"\s*\+?\s*)+)')
    cases = []
    for body in re.findall(r"\{([^{}]*)\}", source):
        found = entry.findall(body)
        if found:
            cases.append([(name, "".join(re.findall(r'"([0-9a-f]*)"', strings))) for name, strings in found])
    return cases


def go_named(path, names):
    return [[dict(case).get(name, "") for name in names] for case in go_literals(path)]


def go_chacha20_poly1305():
    return [line(value for _, value in case) for case in go_literals("chacha20poly1305/chacha20poly1305_vectors_test.go")
            if len(case[3][1]) == NONCE_HEX_DIGITS]


def go_chacha20():
    return [line(case) for case in go_named("chacha20/vectors_test.go", ["nonce", "key", "input", "output"])
            if len(case[0]) == NONCE_HEX_DIGITS]


def go_poly1305():
    return [line(case) for case in go_named("internal/poly1305/vectors_test.go", ["key", "in", "tag", "state"])]


GO_VERDICTS = r"""
package main

import (
	"bufio"
	"crypto"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rsa"
	_ "crypto/sha256"
	_ "crypto/sha512"
	"encoding/hex"
	"fmt"
	"math/big"
	"os"
	"strconv"
	"strings"
)

func decode(field string) []byte {
	if field == "-" {
		return nil
	}
	b, err := hex.DecodeString(field)
	if err != nil {
		panic(err)
	}
	return b
}

func main() {
	mode := os.Args[1]
	hashes := map[string]crypto.Hash{"sha256": crypto.SHA256, "sha384": crypto.SHA384, "sha512": crypto.SHA512}
	scanner := bufio.NewScanner(os.Stdin)
	scanner.Buffer(make([]byte, 1<<20), 1<<24)
	curves := map[string]elliptic.Curve{"p256": elliptic.P256(), "p384": elliptic.P384(), "p521": elliptic.P521()}
	var rsaKey *rsa.PublicKey
	var ecdsaKey *ecdsa.PublicKey
	var hash crypto.Hash
	for scanner.Scan() {
		fields := strings.Fields(scanner.Text())
		if fields[0] == "key" && (mode == "ecdsa" || mode == "ecdsa_asn1") {
			hash = hashes[fields[1]]
			key, err := ecdsa.ParseUncompressedPublicKey(curves[fields[2]], decode(fields[3]))
			if err != nil {
				panic(err)
			}
			ecdsaKey = key
			continue
		}
		if fields[0] == "key" {
			hash = hashes[fields[1]]
			n, _ := new(big.Int).SetString(fields[2], 16)
			e, _ := strconv.Atoi(fields[3])
			rsaKey = &rsa.PublicKey{N: n, E: e}
			continue
		}
		h := hash.New()
		h.Write(decode(fields[1]))
		digest := h.Sum(nil)
		sig := decode(fields[2])
		var err error
		switch mode {
		case "pkcs1v15":
			err = rsa.VerifyPKCS1v15(rsaKey, hash, digest, sig)
		case "pss":
			err = rsa.VerifyPSS(rsaKey, hash, digest, sig, &rsa.PSSOptions{SaltLength: rsa.PSSSaltLengthEqualsHash})
		case "ecdsa":
			size := (ecdsaKey.Curve.Params().N.BitLen() + 7) / 8
			err = fmt.Errorf("wrong signature length")
			if len(sig) == 2*size {
				r := new(big.Int).SetBytes(sig[:size])
				s := new(big.Int).SetBytes(sig[size:])
				if ecdsa.Verify(ecdsaKey, digest, r, s) {
					err = nil
				}
			}
		case "ecdsa_asn1":
			if !ecdsa.VerifyASN1(ecdsaKey, digest, sig) {
				err = fmt.Errorf("invalid")
			}
		}
		if err == nil {
			fmt.Println("valid")
		} else {
			fmt.Println("invalid")
		}
	}
}
"""


def go_verdicts(mode, lines):
    with tempfile.TemporaryDirectory() as work:
        source = Path(work) / "verdicts.go"
        source.write_text(GO_VERDICTS)
        found = subprocess.run(["go", "run", str(source), mode], input="\n".join(lines) + "\n", capture_output=True,
                               text=True, check=True).stdout.split()
    rows = [row for row in lines if not row.startswith("key ")]
    if len(found) != len(rows):
        raise SystemExit("go verdicts: %d rows, %d answers" % (len(rows), len(found)))
    return iter(found)


def hash_name(wycheproof_name):
    return wycheproof_name.replace("-", "").lower()


def with_go_verdicts(mode, groups):
    lines = [row for key, tests in groups for row in [key] + [line(test[:3]) for test in tests]]
    verdicts = go_verdicts(mode, lines)
    out = []
    for key, tests in groups:
        out.append(key)
        for test in tests:
            verdict = next(verdicts)
            if test[3] != "acceptable" and test[3] != verdict:
                raise SystemExit("%s: Wycheproof says %s, Go says %s" % (test[0], test[3], verdict))
            out.append(line(test[:3] + [verdict]))
    return out


def wycheproof_rsa(mode, names):
    groups = []
    for name in names:
        tag = name.replace("_test.json", "")
        for group in wycheproof(name)["testGroups"]:
            key = line(["key", hash_name(group["sha"]), group["publicKey"]["modulus"],
                        int(group["publicKey"]["publicExponent"], 16)])
            groups.append((key, [["%s:%d" % (tag, test["tcId"]), test["msg"], test["sig"], test["result"]]
                                 for test in group["tests"]]))
    return with_go_verdicts(mode, groups)


def wycheproof_ecdsa(names, mode="ecdsa"):
    curves = {"secp256r1": "p256", "secp384r1": "p384", "secp521r1": "p521"}
    groups = []
    for name in names:
        tag = name.replace("_test.json", "")
        for group in wycheproof(name)["testGroups"]:
            key = line(["key", hash_name(group["sha"]), curves[group["publicKey"]["curve"]],
                        group["publicKey"]["uncompressed"]])
            groups.append((key, [["%s:%d" % (tag, test["tcId"]), test["msg"], test["sig"], test["result"]]
                                 for test in group["tests"]]))
    return with_go_verdicts(mode, groups)


def go_sigver():
    url = "%s/+/refs/tags/%s/src/crypto/ecdsa/testdata/SigVer.rsp.bz2?format=TEXT" % (GO, pin(GO))
    text = bz2.decompress(base64.b64decode(fetch(url))).decode()
    sizes = {"P-256": ("p256", 32), "P-384": ("p384", 48), "P-521": ("p521", 66)}
    groups = []
    section = None
    case = {}
    count = 0
    for raw in text.splitlines():
        raw = raw.strip()
        header = re.fullmatch(r"\[(P-\d+),(SHA-\d+)\]", raw)
        if header:
            section = header.groups() if header.group(1) in sizes and header.group(2) in ("SHA-256", "SHA-384", "SHA-512") else None
            continue
        if section is None or " = " not in raw:
            continue
        field, value = raw.split(" = ", 1)
        case[field] = value
        if field != "Result":
            continue
        curve, size = sizes[section[0]]
        count += 1
        key = line(["key", hash_name(section[1]), curve, "04" + case["Qx"].zfill(2 * size) + case["Qy"].zfill(2 * size)])
        signature = case["R"].zfill(2 * size) + case["S"].zfill(2 * size)
        verdict = "valid" if value.startswith("P") else "invalid"
        groups.append((key, [["SigVer:%d" % count, case["Msg"], signature, verdict]]))
        case = {}
    return with_go_verdicts("ecdsa", groups)


ECDSA_P1363 = ["ecdsa_%s_p1363_test.json" % name for name in ("secp256r1_sha256", "secp256r1_sha512", "secp384r1_sha384",
                                                              "secp384r1_sha512", "secp521r1_sha512")]
ECDSA_DER = ["ecdsa_%s_test.json" % name for name in ("secp256r1_sha256", "secp256r1_sha512", "secp384r1_sha384",
                                                     "secp384r1_sha512", "secp521r1_sha512")]
RSA_PKCS1V15 = ["rsa_signature_%d_%s_test.json" % (bits, hash) for bits in (2048, 3072, 4096, 8192)
                for hash in ("sha256", "sha384", "sha512")]
RSA_PSS = ["rsa_pss_%s_test.json" % name for name in ("2048_sha256_mgf1_32", "2048_sha384_mgf1_48", "3072_sha256_mgf1_32",
                                                       "4096_sha256_mgf1_32", "4096_sha384_mgf1_48", "4096_sha512_mgf1_64")]


LIMBO_GO_VERDICTS = r"""
package main

import (
	"crypto/x509"
	"encoding/json"
	"encoding/pem"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"
)

type testCase struct {
	ID                     string            `json:"id"`
	Features               []string          `json:"features"`
	ValidationKind         string            `json:"validation_kind"`
	TrustedCerts           []string          `json:"trusted_certs"`
	UntrustedIntermediates []string          `json:"untrusted_intermediates"`
	PeerCertificate        string            `json:"peer_certificate"`
	ValidationTime         *string           `json:"validation_time"`
	SignatureAlgorithms    []string          `json:"signature_algorithms"`
	ExtendedKeyUsage       []string          `json:"extended_key_usage"`
	ExpectedPeerName       map[string]string `json:"expected_peer_name"`
}

func main() {
	var limbo struct{ Testcases []testCase }
	data, err := os.ReadFile(os.Args[1])
	if err != nil {
		panic(err)
	}
	if err := json.Unmarshal(data, &limbo); err != nil {
		panic(err)
	}
	written, _ := strconv.ParseInt(os.Args[2], 10, 64)
	for _, t := range limbo.Testcases {
		fmt.Printf("%s %s\n", t.ID, verdict(t, time.Unix(written, 0)))
	}
}

func verdict(t testCase, now time.Time) string {
	for _, feature := range t.Features {
		if feature == "has-crl" || feature == "max-chain-depth" {
			return "SKIPPED"
		}
	}
	if t.ValidationKind != "SERVER" || len(t.SignatureAlgorithms) != 0 {
		return "SKIPPED"
	}
	for _, usage := range t.ExtendedKeyUsage {
		if usage != "serverAuth" {
			return "SKIPPED"
		}
	}
	if t.ValidationTime != nil {
		now, _ = time.Parse(time.RFC3339, *t.ValidationTime)
	}
	roots, intermediates := x509.NewCertPool(), x509.NewCertPool()
	roots.AppendCertsFromPEM([]byte(strings.Join(t.TrustedCerts, "")))
	intermediates.AppendCertsFromPEM([]byte(strings.Join(t.UntrustedIntermediates, "")))
	block, _ := pem.Decode([]byte(t.PeerCertificate))
	if block == nil {
		return "FAILURE"
	}
	peer, err := x509.ParseCertificate(block.Bytes)
	if err != nil {
		return "FAILURE"
	}
	opts := x509.VerifyOptions{DNSName: t.ExpectedPeerName["value"], Intermediates: intermediates, Roots: roots, CurrentTime: now}
	if _, err := peer.Verify(opts); err != nil {
		return "FAILURE"
	}
	return "SUCCESS"
}
"""


def slug(text):
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def rfc8448_text():
    text = fetch(RFC8448)
    digest = hashlib.sha256(text).hexdigest()
    if digest != pin(RFC8448):
        raise SystemExit("rfc8448.txt has SHA-256 %s, not the pinned %s" % (digest, pin(RFC8448)))
    return text.decode()


def rfc8448_body_lines(text):
    for raw in text.replace("\f", "\n").splitlines():
        if raw.startswith("Thomson ") or raw.startswith("RFC 8448 "):
            continue
        yield raw.rstrip()


def rfc8448():
    rows = []
    seen = {}
    section = None
    step = None
    field = None
    pending_step = None
    for raw in rfc8448_body_lines(rfc8448_text()):
        heading = re.match(r"^(\d+)\.  ", raw)
        if heading:
            section = heading.group(1)
            step = field = pending_step = None
            continue
        if pending_step is not None and raw.startswith("             ") and raw.strip():
            pending_step += " " + raw.strip()
            if raw.endswith(":"):
                step, pending_step = pending_step[:-1], None
            continue
        pending_step = None
        opening = re.match(r"^   \{(client|server)\}  (.*)$", raw)
        if opening:
            field = step = None
            if opening.group(2).endswith(":"):
                step = opening.group(1) + " " + opening.group(2)[:-1]
            else:
                pending_step = opening.group(1) + " " + opening.group(2)
            continue
        value = re.match(r"^      (\S.*?) \((\d+) octets\):  ([0-9a-f ]+)$", raw)
        if value and step is not None and section in RFC8448_SECTIONS:
            label = "%s/%s" % (slug(step), slug(value.group(1)))
            seen[(section, label)] = seen.get((section, label), 0) + 1
            if seen[(section, label)] > 1:
                label = "%s/%d" % (label, seen[(section, label)])
            field = [section, label, int(value.group(2)), value.group(3).split()]
            rows.append(field)
            continue
        more = re.match(r"^         ([0-9a-f ]+)$", raw)
        if more and field is not None:
            field[3].extend(more.group(1).split())
            continue
        if raw.strip():
            field = None
    lines = []
    for section, label, size, octets in rows:
        if len(octets) != size:
            raise SystemExit("rfc8448 %s %s: %d octets, the text says %d" % (section, label, len(octets), size))
        lines.append(line([section, label, "".join(octets)]))
    return lines


GO_CLIENT_TLS13 = ("AES128-SHA256", "AES256-SHA384", "CHACHA20-SHA256", "ECDSA", "X25519-ECDHE", "KeyUpdate",
                   "HelloRetryRequest", "P256-ECDHE", "Ed25519")


GO_CLIENT_TLS12 = ("X25519-ECDHE", "ECDHE-ECDSA-AES-GCM", "ECDHE-ECDSA-AES256-GCM-SHA384", "ECDHE-ECDSA-CHACHA20-POLY1305",
                   "ECDHE-RSA-CHACHA20-POLY1305", "ExportKeyingMaterial", "RenegotiationRejected", "ECDHE-RSA-AES",
                   "ECDHE-ECDSA-AES", "AES128-GCM-SHA256", "RSA-RC4", "ALPN", "SCT", "ClientCert-RSA-RSA", "P256-ECDHE")


def go_client_flows(name, version="13"):
    url = "%s/+/refs/tags/%s/src/crypto/tls/testdata/Client-TLSv%s-%s?format=TEXT" % (GO, pin(GO), version, name)
    flows = []
    for raw in base64.b64decode(fetch(url)).decode().splitlines():
        heading = re.match(r"^>>> Flow \d+ \((client|server) to (?:client|server)\)$", raw)
        if heading:
            flows.append([heading.group(1)[0], ""])
            continue
        if raw.strip():
            flows[-1][1] += "".join(raw.split("|")[0].split()[1:])
    return [line([name, direction, data]) for direction, data in flows]


def go_client_tls13():
    return [row for name in GO_CLIENT_TLS13 for row in go_client_flows(name)]


def go_client_tls12():
    return [row for name in GO_CLIENT_TLS12 for row in go_client_flows(name, "12")]


def limbo_go_verdicts(limbo_path, written):
    with tempfile.TemporaryDirectory() as work:
        source = Path(work) / "limbo_verdicts.go"
        source.write_text(LIMBO_GO_VERDICTS)
        found = subprocess.run(["go", "run", str(source), str(limbo_path), str(written)], capture_output=True, text=True,
                               check=True).stdout
    return dict(row.split(" ") for row in found.splitlines())


def unix_seconds(rfc3339):
    return int(datetime.datetime.fromisoformat(rfc3339.replace("Z", "+00:00")).timestamp())


def limbo_block(case, go_verdict, written):
    peer = case.get("expected_peer_name") or {}
    moment = unix_seconds(case["validation_time"]) if case.get("validation_time") else written
    lines = [line(["case", case["id"], case["expected_result"], go_verdict, peer.get("kind", ""), peer.get("value", ""),
                   moment])]
    sections = [("trusted", case["trusted_certs"]), ("intermediate", case["untrusted_intermediates"]),
                ("peer", [case["peer_certificate"]])]
    for label, pems in sections:
        for pem in pems:
            lines.append(label)
            lines.append(pem.strip())
    return lines


def limbo():
    url = "https://raw.githubusercontent.com/C2SP/x509-limbo/%s/limbo.json" % pin(LIMBO)
    written = LIMBO_DEFAULT_TIME
    with tempfile.TemporaryDirectory() as work:
        limbo_path = Path(work) / "limbo.json"
        limbo_path.write_bytes(fetch(url))
        verdicts = limbo_go_verdicts(limbo_path, written)
        cases = json.loads(limbo_path.read_text())["testcases"]
    lines = [row for case in cases for row in limbo_block(case, verdicts[case["id"]], written)]
    write_cache("limbo.txt", lines)
    print("limbo.txt: %d cases" % len(cases))


def write_cache(name, lines):
    path = OUT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_manifest():
    if not MANIFEST.exists():
        return {}
    return {name: hexdigest for hexdigest, name in (row.split("  ", 1) for row in MANIFEST.read_text().splitlines())}


def record(names):
    entries = read_manifest()
    for name in names:
        entries[name] = digest(OUT / name)
    MANIFEST.write_text("".join("%s  %s\n" % (entries[name], name) for name in sorted(entries)))


def check():
    stale = [name for name, expected in read_manifest().items()
             if not (OUT / name).exists() or digest(OUT / name) != expected]
    for name in stale:
        print("FAIL vectors: %s missing or stale; run: python3 tools/tls_vectors.py && python3 tools/tls_vectors.py --limbo"
              % name)
    if stale:
        raise SystemExit(1)
    print("vectors ok: %d files" % len(read_manifest()))


def certificate_hashes(pem):
    bodies = re.findall(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----", pem, re.S)
    return [hashlib.sha256(base64.b64decode(body)).hexdigest() for body in bodies]


def committed_pem(name, expected):
    pem = (REAL_DIR / name).read_text()
    if certificate_hashes(pem) != expected:
        raise SystemExit("tests/tls/real/%s does not hold exactly the certificates listed for it" % name)
    return pem.splitlines()


def real_chains():
    chains = REAL_CHAINS | {"roots": REAL_ROOTS}
    return {"real/%s.pem" % name: committed_pem("%s.pem" % name, hashes) for name, hashes in chains.items()}


def main():
    if sys.argv[1:] == ["--check"]:
        check()
        return
    if sys.argv[1:] == ["--limbo"]:
        limbo()
        record(["limbo.txt"])
        return
    files = {
        "wycheproof_aes_gcm.txt": wycheproof_aead("aes_gcm_test.json"),
        "wycheproof_chacha20_poly1305.txt": wycheproof_aead("chacha20_poly1305_test.json"),
        "wycheproof_x25519.txt": wycheproof_x25519(),
        "wycheproof_ecdh_p256.txt": wycheproof_ecdh_p256(),
        "go_chacha20_poly1305.txt": go_chacha20_poly1305(),
        "go_chacha20.txt": go_chacha20(),
        "go_poly1305.txt": go_poly1305(),
        "wycheproof_rsa_pkcs1v15.txt": wycheproof_rsa("pkcs1v15", RSA_PKCS1V15),
        "wycheproof_rsa_pss.txt": wycheproof_rsa("pss", RSA_PSS),
        "wycheproof_ecdsa_p1363.txt": wycheproof_ecdsa(ECDSA_P1363),
        "go_ecdsa_sigver.txt": go_sigver(),
        "wycheproof_ecdsa_der.txt": wycheproof_ecdsa(ECDSA_DER, "ecdsa_asn1"),
        "rfc8448.txt": rfc8448(),
        "go_client_tls13.txt": go_client_tls13(),
        "go_client_tls12.txt": go_client_tls12(),
    }
    files.update(real_chains())
    for name, lines in files.items():
        write_cache(name, lines)
        print("%s: %d lines" % (name, len(lines)))
    record(list(files))


if __name__ == "__main__":
    main()

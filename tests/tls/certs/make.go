package main

import (
	"crypto"
	"crypto/ecdsa"
	"crypto/ed25519"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/rsa"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/asn1"
	"encoding/pem"
	"fmt"
	"math/big"
	"net"
	"os"
	"strings"
	"time"
)

var now = time.Date(2026, 6, 1, 0, 0, 0, 0, time.UTC)

var (
	validFrom  = time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
	validUntil = time.Date(2027, 1, 1, 0, 0, 0, 0, time.UTC)
	serial     = int64(1)
	files      = map[string][]byte{}
	cases      []string
)

type issued struct {
	cert *x509.Certificate
	key  crypto.Signer
}

func rsaKey(bits int) crypto.Signer {
	k, err := rsa.GenerateKey(rand.Reader, bits)
	check(err)
	return k
}

func ecKey(c elliptic.Curve) crypto.Signer {
	k, err := ecdsa.GenerateKey(c, rand.Reader)
	check(err)
	return k
}

func check(err error) {
	if err != nil {
		panic(err)
	}
}

func caTemplate(cn string) *x509.Certificate {
	return &x509.Certificate{
		Subject:               pkix.Name{CommonName: cn, Organization: []string{"Zontan Tests"}},
		NotBefore:             validFrom,
		NotAfter:              validUntil,
		KeyUsage:              x509.KeyUsageCertSign | x509.KeyUsageCRLSign,
		BasicConstraintsValid: true,
		IsCA:                  true,
		MaxPathLen:            -1,
	}
}

func leafTemplate(cn string, dns ...string) *x509.Certificate {
	return &x509.Certificate{
		Subject:     pkix.Name{CommonName: cn},
		NotBefore:   validFrom,
		NotAfter:    validUntil,
		KeyUsage:    x509.KeyUsageDigitalSignature,
		ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
		DNSNames:    dns,
	}
}

func issue(name string, tmpl *x509.Certificate, key crypto.Signer, parent *issued) *issued {
	tmpl.SerialNumber = big.NewInt(serial)
	serial++
	parentCert, parentKey := tmpl, key
	if parent != nil {
		parentCert, parentKey = parent.cert, parent.key
	}
	der, err := x509.CreateCertificate(rand.Reader, tmpl, parentCert, key.Public(), parentKey)
	check(err)
	cert, err := x509.ParseCertificate(der)
	check(err)
	writePEM(name+".pem", cert.Raw)
	files[name] = cert.Raw
	return &issued{cert, key}
}

func writePEM(file string, der []byte) {
	check(os.WriteFile(file, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der}), 0o644))
}

func corruptSignature(name, source string) {
	der := append([]byte(nil), files[source]...)
	der[len(der)-1] ^= 1
	writePEM(name+".pem", der)
	files[name] = der
}

func goVerdict(host string, roots, chain []string) string {
	pool := x509.NewCertPool()
	for _, r := range roots {
		pool.AddCert(parse(r))
	}
	inter := x509.NewCertPool()
	for _, c := range chain[1:] {
		inter.AddCert(parse(c))
	}
	_, err := parse(chain[0]).Verify(x509.VerifyOptions{DNSName: host, Roots: pool, Intermediates: inter, CurrentTime: now})
	if err != nil {
		return "fail"
	}
	return "ok"
}

func parse(name string) *x509.Certificate {
	c, err := x509.ParseCertificate(files[name])
	check(err)
	return c
}

func addCase(name, host string, roots []string, chain ...string) {
	verdict := goVerdict(host, roots, chain)
	cases = append(cases, fmt.Sprintf("%s %s %s %s %s", name, host, strings.Join(roots, ","), strings.Join(chain, ","), verdict))
}

func main() {
	rsaRoot := issue("rsa_root", caTemplate("Zontan Test Root RSA"), rsaKey(2048), nil)
	rsaInter := issue("rsa_inter", caTemplate("Zontan Test Intermediate RSA"), rsaKey(2048), rsaRoot)
	issue("rsa_leaf", leafTemplate("good.example", "good.example", "*.wild.example"), rsaKey(2048), rsaInter)

	ecRoot := issue("ec_root", caTemplate("Zontan Test Root P-256"), ecKey(elliptic.P256()), nil)
	ecInter := issue("ec_inter", caTemplate("Zontan Test Intermediate P-384"), ecKey(elliptic.P384()), ecRoot)
	issue("ec_leaf", leafTemplate("ec.example", "ec.example"), ecKey(elliptic.P256()), ecInter)

	expired := leafTemplate("old.example", "old.example")
	expired.NotAfter = time.Date(2026, 3, 1, 0, 0, 0, 0, time.UTC)
	issue("leaf_expired", expired, ecKey(elliptic.P256()), ecInter)
	future := leafTemplate("new.example", "new.example")
	future.NotBefore = time.Date(2026, 9, 1, 0, 0, 0, 0, time.UTC)
	issue("leaf_not_yet_valid", future, ecKey(elliptic.P256()), ecInter)

	interExpiredT := caTemplate("Zontan Test Expired Intermediate")
	interExpiredT.NotAfter = time.Date(2026, 2, 1, 0, 0, 0, 0, time.UTC)
	interExpired := issue("inter_expired", interExpiredT, ecKey(elliptic.P256()), ecRoot)
	issue("leaf_under_expired", leafTemplate("a.example", "a.example"), ecKey(elliptic.P256()), interExpired)
	interFutureT := caTemplate("Zontan Test Future Intermediate")
	interFutureT.NotBefore = time.Date(2026, 12, 1, 0, 0, 0, 0, time.UTC)
	interFuture := issue("inter_not_yet_valid", interFutureT, ecKey(elliptic.P256()), ecRoot)
	issue("leaf_under_future", leafTemplate("a.example", "a.example"), ecKey(elliptic.P256()), interFuture)

	rootExpiredT := caTemplate("Zontan Test Expired Root")
	rootExpiredT.NotAfter = time.Date(2026, 2, 1, 0, 0, 0, 0, time.UTC)
	rootExpired := issue("root_expired", rootExpiredT, ecKey(elliptic.P256()), nil)
	issue("leaf_under_expired_root", leafTemplate("a.example", "a.example"), ecKey(elliptic.P256()), rootExpired)

	issue("leaf_other_names", leafTemplate("other.net", "*.other.net", "other.net"), ecKey(elliptic.P256()), ecInter)
	ipLeaf := leafTemplate("ip")
	ipLeaf.IPAddresses = []net.IP{net.ParseIP("127.0.0.1"), net.ParseIP("::1")}
	issue("leaf_ip", ipLeaf, ecKey(elliptic.P256()), ecInter)
	issue("leaf_cn_only", leafTemplate("cn-only.example"), ecKey(elliptic.P256()), ecInter)

	notCAT := caTemplate("Zontan Test Not A CA")
	notCAT.IsCA = false
	notCAT.MaxPathLen = 0
	notCA := issue("inter_not_ca", notCAT, ecKey(elliptic.P256()), ecRoot)
	issue("leaf_under_not_ca", leafTemplate("a.example", "a.example"), ecKey(elliptic.P256()), notCA)

	pathT := caTemplate("Zontan Test Path Length Zero")
	pathT.MaxPathLen = 0
	pathT.MaxPathLenZero = true
	pathZero := issue("inter_pathlen0", pathT, ecKey(elliptic.P256()), ecRoot)
	below := issue("inter_below_pathlen0", caTemplate("Zontan Test Below Path Length Zero"), ecKey(elliptic.P256()), pathZero)
	issue("leaf_pathlen", leafTemplate("a.example", "a.example"), ecKey(elliptic.P256()), below)

	clientOnlyT := caTemplate("Zontan Test Client Only")
	clientOnlyT.ExtKeyUsage = []x509.ExtKeyUsage{x509.ExtKeyUsageClientAuth}
	clientOnly := issue("inter_client_only", clientOnlyT, ecKey(elliptic.P256()), ecRoot)
	issue("leaf_under_client_only", leafTemplate("a.example", "a.example"), ecKey(elliptic.P256()), clientOnly)

	permittedT := caTemplate("Zontan Test Permitted")
	permittedT.PermittedDNSDomains = []string{"example.com"}
	permittedT.PermittedDNSDomainsCritical = true
	permitted := issue("inter_permitted", permittedT, ecKey(elliptic.P256()), ecRoot)
	issue("leaf_permitted_ok", leafTemplate("api.example.com", "api.example.com"), ecKey(elliptic.P256()), permitted)
	issue("leaf_permitted_bad", leafTemplate("api.example.com", "api.example.com", "api.other.com"), ecKey(elliptic.P256()), permitted)
	excludedT := caTemplate("Zontan Test Excluded")
	excludedT.ExcludedDNSDomains = []string{"evil.example.com"}
	excludedT.ExcludedIPRanges = []*net.IPNet{{IP: net.IP{10, 9, 0, 0}, Mask: net.CIDRMask(16, 32)}}
	excluded := issue("inter_excluded", excludedT, ecKey(elliptic.P256()), ecRoot)
	issue("leaf_excluded_dns", leafTemplate("a.evil.example.com", "a.evil.example.com"), ecKey(elliptic.P256()), excluded)
	excludedIP := leafTemplate("ip")
	excludedIP.IPAddresses = []net.IP{net.ParseIP("10.9.1.1")}
	issue("leaf_excluded_ip", excludedIP, ecKey(elliptic.P256()), excluded)

	sha1Leaf := leafTemplate("sha1.example", "sha1.example")
	sha1Leaf.SignatureAlgorithm = x509.SHA1WithRSA
	issue("leaf_sha1", sha1Leaf, rsaKey(2048), rsaInter)

	weak := issue("inter_rsa1024", caTemplate("Zontan Test RSA 1024"), rsaKey(1024), rsaRoot)
	issue("leaf_under_rsa1024", leafTemplate("a.example", "a.example"), rsaKey(2048), weak)

	critical := leafTemplate("crit.example", "crit.example")
	critical.ExtraExtensions = []pkix.Extension{{Id: asn1.ObjectIdentifier{1, 3, 6, 1, 4, 1, 99999, 1}, Critical: true, Value: []byte{5, 0}}}
	issue("leaf_unknown_critical", critical, ecKey(elliptic.P256()), ecInter)
	interCriticalT := caTemplate("Zontan Test Critical Intermediate")
	interCriticalT.ExtraExtensions = critical.ExtraExtensions
	interCritical := issue("inter_unknown_critical", interCriticalT, ecKey(elliptic.P256()), ecRoot)
	issue("leaf_under_critical", leafTemplate("a.example", "a.example"), ecKey(elliptic.P256()), interCritical)

	newRootKey := ecKey(elliptic.P384())
	newRoot := issue("cross_new_root", caTemplate("Zontan Test New Root"), newRootKey, nil)
	oldRoot := issue("cross_old_root", caTemplate("Zontan Test Old Root"), ecKey(elliptic.P384()), nil)
	crossT := caTemplate("Zontan Test New Root")
	crossT.NotAfter = time.Date(2026, 2, 1, 0, 0, 0, 0, time.UTC)
	issue("cross_expired", crossT, newRootKey, oldRoot)
	crossInter := issue("cross_inter", caTemplate("Zontan Test Cross Intermediate"), ecKey(elliptic.P256()), newRoot)
	issue("cross_leaf", leafTemplate("cross.example", "cross.example"), ecKey(elliptic.P256()), crossInter)

	twinKey := ecKey(elliptic.P256())
	twinExpiredT := caTemplate("Zontan Test Twin Intermediate")
	twinExpiredT.NotAfter = time.Date(2026, 2, 1, 0, 0, 0, 0, time.UTC)
	issue("twin_expired", twinExpiredT, twinKey, ecRoot)
	twin := issue("twin_good", caTemplate("Zontan Test Twin Intermediate"), twinKey, ecRoot)
	issue("twin_leaf", leafTemplate("twin.example", "twin.example"), ecKey(elliptic.P256()), twin)

	selfT := leafTemplate("localhost", "localhost")
	issue("self_signed", selfT, ecKey(elliptic.P256()), nil)

	corruptSignature("leaf_bad_signature", "ec_leaf")

	_, edKey, err := ed25519.GenerateKey(rand.Reader)
	check(err)
	issue("leaf_ed25519", leafTemplate("ed.example", "ed.example"), edKey, ecInter)

	issue("other_root", caTemplate("Zontan Test Other Root"), ecKey(elliptic.P256()), nil)

	long := ecRoot
	var longChain []string
	for i := 0; i < 15; i++ {
		long = issue(fmt.Sprintf("long_%02d", i), caTemplate(fmt.Sprintf("Zontan Test Long %02d", i)), ecKey(elliptic.P256()), long)
		longChain = append([]string{fmt.Sprintf("long_%02d", i)}, longChain...)
	}
	issue("long_leaf", leafTemplate("long.example", "long.example"), ecKey(elliptic.P256()), long)

	branch := ecRoot
	var branchChain []string
	for level := 3; level >= 1; level-- {
		key := ecKey(elliptic.P256())
		var versions []*issued
		for version := 0; version < 5; version++ {
			name := fmt.Sprintf("branch_%d_%d", level, version)
			versions = append(versions, issue(name, caTemplate(fmt.Sprintf("Zontan Test Branch %d", level)), key, branch))
			branchChain = append(branchChain, name)
		}
		branch = versions[0]
	}
	issue("branch_leaf", leafTemplate("branch.example", "branch.example"), ecKey(elliptic.P256()), branch)

	rsaRoots := []string{"rsa_root"}
	ec := []string{"ec_root"}
	addCase("rsa_good", "good.example", rsaRoots, "rsa_leaf", "rsa_inter")
	addCase("rsa_wildcard", "api.wild.example", rsaRoots, "rsa_leaf", "rsa_inter")
	addCase("rsa_wildcard_depth", "a.b.wild.example", rsaRoots, "rsa_leaf", "rsa_inter")
	addCase("rsa_wildcard_bare", "wild.example", rsaRoots, "rsa_leaf", "rsa_inter")
	addCase("rsa_case_and_dot", "GOOD.Example.", rsaRoots, "rsa_leaf", "rsa_inter")
	addCase("ec_good", "ec.example", ec, "ec_leaf", "ec_inter")
	addCase("ec_untrusted", "ec.example", []string{"other_root"}, "ec_leaf", "ec_inter")
	addCase("ec_missing_intermediate", "ec.example", ec, "ec_leaf")
	addCase("leaf_expired", "old.example", ec, "leaf_expired", "ec_inter")
	addCase("leaf_not_yet_valid", "new.example", ec, "leaf_not_yet_valid", "ec_inter")
	addCase("inter_expired", "a.example", ec, "leaf_under_expired", "inter_expired")
	addCase("inter_not_yet_valid", "a.example", ec, "leaf_under_future", "inter_not_yet_valid")
	addCase("root_expired", "a.example", []string{"root_expired"}, "leaf_under_expired_root")
	addCase("wrong_name", "api.example.com", ec, "leaf_other_names", "ec_inter")
	addCase("cn_only", "cn-only.example", ec, "leaf_cn_only", "ec_inter")
	addCase("ip_v4", "127.0.0.1", ec, "leaf_ip", "ec_inter")
	addCase("ip_v6", "::1", ec, "leaf_ip", "ec_inter")
	addCase("ip_wrong", "10.0.0.1", ec, "leaf_ip", "ec_inter")
	addCase("ip_name_host", "localhost", ec, "leaf_ip", "ec_inter")
	addCase("not_ca", "a.example", ec, "leaf_under_not_ca", "inter_not_ca")
	addCase("path_length", "a.example", ec, "leaf_pathlen", "inter_below_pathlen0", "inter_pathlen0")
	addCase("eku_intermediate", "a.example", ec, "leaf_under_client_only", "inter_client_only")
	addCase("nc_permitted", "api.example.com", ec, "leaf_permitted_ok", "inter_permitted")
	addCase("nc_not_permitted", "api.example.com", ec, "leaf_permitted_bad", "inter_permitted")
	addCase("nc_excluded_dns", "a.evil.example.com", ec, "leaf_excluded_dns", "inter_excluded")
	addCase("nc_excluded_ip", "10.9.1.1", ec, "leaf_excluded_ip", "inter_excluded")
	addCase("sha1", "sha1.example", rsaRoots, "leaf_sha1", "rsa_inter")
	addCase("rsa1024", "a.example", rsaRoots, "leaf_under_rsa1024", "inter_rsa1024")
	addCase("leaf_unknown_critical", "crit.example", ec, "leaf_unknown_critical", "ec_inter")
	addCase("inter_unknown_critical", "a.example", ec, "leaf_under_critical", "inter_unknown_critical")
	addCase("cross_signed", "cross.example", []string{"cross_new_root"}, "cross_leaf", "cross_inter", "cross_expired")
	addCase("cross_old_root_only", "cross.example", []string{"cross_old_root"}, "cross_leaf", "cross_inter", "cross_expired")
	addCase("twin_backtrack", "twin.example", ec, "twin_leaf", "twin_expired", "twin_good")
	addCase("self_signed", "localhost", []string{"self_signed"}, "self_signed")
	addCase("self_signed_untrusted", "localhost", ec, "self_signed")
	addCase("bad_signature", "ec.example", ec, "leaf_bad_signature", "ec_inter")
	addCase("ed25519_leaf", "ed.example", ec, "leaf_ed25519", "ec_inter")
	addCase("out_of_order", "good.example", rsaRoots, "rsa_leaf", "ec_leaf", "rsa_root", "ec_inter", "rsa_inter")
	addCase("duplicates", "good.example", rsaRoots, "rsa_leaf", "rsa_inter", "rsa_inter")
	addCase("long_16", "long.example", ec, append([]string{"long_leaf"}, longChain...)...)
	addCase("long_17", "long.example", ec, append([]string{"long_leaf"}, append(longChain, "ec_inter")...)...)
	addCase("signature_limit", "branch.example", []string{"other_root"}, append([]string{"branch_leaf"}, branchChain...)...)
	addCase("two_roots", "ec.example", []string{"rsa_root", "ec_root"}, "ec_leaf", "ec_inter")

	bundle := "# test roots\r\n" + "Subject: CN=Zontan Test Root RSA\r\n" + strings.ReplaceAll(string(pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: files["rsa_root"]})), "\n", "\r\n") +
		"\n" + string(pem.EncodeToMemory(&pem.Block{Type: "EC PRIVATE KEY", Bytes: []byte{1, 2, 3}})) +
		"text between blocks\n" + string(pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: files["ec_root"]}))
	check(os.WriteFile("bundle.pem", []byte(bundle), 0o644))
	check(os.WriteFile("cases.txt", []byte(strings.Join(cases, "\n")+"\n"), 0o644))
	fmt.Println(len(files), "certificates,", len(cases), "cases, now =", now.Unix())
}

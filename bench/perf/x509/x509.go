package main

import (
	"crypto/x509"
	"encoding/pem"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"time"
)

type chain struct {
	name, host string
	at         time.Time
	roots      *x509.CertPool
	ders       [][]byte
}

func check(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func pemBlocks(path string) [][]byte {
	data, err := os.ReadFile(path)
	check(err)
	var out [][]byte
	for {
		var block *pem.Block
		block, data = pem.Decode(data)
		if block == nil {
			return out
		}
		out = append(out, block.Bytes)
	}
}

func load(dir, line string) chain {
	fields := strings.Fields(line)
	seconds, err := strconv.ParseInt(fields[2], 10, 64)
	check(err)
	roots := x509.NewCertPool()
	rootPEM, err := os.ReadFile(filepath.Join(dir, fields[3]))
	check(err)
	roots.AppendCertsFromPEM(rootPEM)
	var ders [][]byte
	for _, name := range strings.Split(fields[4], ",") {
		ders = append(ders, pemBlocks(filepath.Join(dir, name))...)
	}
	return chain{fields[0], fields[1], time.Unix(seconds, 0), roots, ders}
}

func parseAll(c chain) []*x509.Certificate {
	certs := make([]*x509.Certificate, len(c.ders))
	for i, der := range c.ders {
		cert, err := x509.ParseCertificate(der)
		check(err)
		certs[i] = cert
	}
	return certs
}

func verify(c chain) {
	certs := parseAll(c)
	_, err := certs[0].Verify(x509.VerifyOptions{DNSName: c.host, Roots: c.roots, Intermediates: pool(certs[1:]), CurrentTime: c.at})
	check(err)
}

func signatures(c chain) func() {
	certs := parseAll(c)
	chains, err := certs[0].Verify(x509.VerifyOptions{DNSName: c.host, Roots: c.roots, Intermediates: pool(certs[1:]), CurrentTime: c.at})
	check(err)
	path := chains[0]
	return func() {
		for i := 0; i+1 < len(path); i++ {
			check(path[i].CheckSignatureFrom(path[i+1]))
		}
	}
}

func pool(certs []*x509.Certificate) *x509.CertPool {
	p := x509.NewCertPool()
	for _, cert := range certs {
		p.AddCert(cert)
	}
	return p
}

func measure(n int, op func()) (float64, float64, float64) {
	op()
	var before, after runtime.MemStats
	runtime.GC()
	runtime.ReadMemStats(&before)
	start := time.Now()
	for i := 0; i < n; i++ {
		op()
	}
	elapsed := time.Since(start)
	runtime.ReadMemStats(&after)
	return float64(elapsed.Nanoseconds()) / float64(n) / 1000, float64(after.Mallocs-before.Mallocs) / float64(n), float64(after.TotalAlloc-before.TotalAlloc) / float64(n)
}

func main() {
	if len(os.Args) != 4 {
		fmt.Fprintln(os.Stderr, "usage: x509 <chains.txt> <cert dir> <n>")
		os.Exit(2)
	}
	spec, err := os.ReadFile(os.Args[1])
	check(err)
	n, err := strconv.Atoi(os.Args[3])
	check(err)
	for _, line := range strings.Split(strings.TrimSpace(string(spec)), "\n") {
		c := load(os.Args[2], line)
		parseUS, parseAllocs, parseBytes := measure(n, func() { parseAll(c) })
		verifyUS, verifyAllocs, verifyBytes := measure(n, func() { verify(c) })
		signatureUS, _, _ := measure(n, signatures(c))
		fmt.Printf("%s certs %d parse_us %.2f parse_allocs %.0f parse_bytes %.0f verify_us %.2f verify_allocs %.0f verify_bytes %.0f signatures_us %.2f\n",
			c.name, len(c.ders), parseUS, parseAllocs, parseBytes, verifyUS, verifyAllocs, verifyBytes, signatureUS)
	}
}

package main

import (
	"bufio"
	"crypto"
	"crypto/rsa"
	"crypto/sha256"
	"crypto/sha512"
	"encoding/hex"
	"fmt"
	"math/big"
	"os"
	"strconv"
	"strings"
	"time"
)

type sample struct {
	group     string
	pss       bool
	hash      crypto.Hash
	key       *rsa.PublicKey
	modulus   []byte
	digest    []byte
	signature []byte
}

func bytesOf(text string) []byte {
	if text == "-" {
		return nil
	}
	data, err := hex.DecodeString(text)
	if err != nil {
		panic(err)
	}
	return data
}

func digestOf(hash crypto.Hash, message []byte) []byte {
	switch hash {
	case crypto.SHA384:
		d := sha512.Sum384(message)
		return d[:]
	case crypto.SHA512:
		d := sha512.Sum512(message)
		return d[:]
	}
	d := sha256.Sum256(message)
	return d[:]
}

func hashOf(name string) crypto.Hash {
	switch name {
	case "sha384":
		return crypto.SHA384
	case "sha512":
		return crypto.SHA512
	}
	return crypto.SHA256
}

func firstValidPerGroup(path string, pss bool, wantedExponent int) []sample {
	file, err := os.Open(path)
	if err != nil {
		panic(err)
	}
	defer file.Close()
	var samples []sample
	seen := map[string]bool{}
	var hash crypto.Hash
	var modulus []byte
	exponent := 0
	scanner := bufio.NewScanner(file)
	scanner.Buffer(make([]byte, 1<<20), 1<<24)
	for scanner.Scan() {
		fields := strings.Fields(scanner.Text())
		if fields[0] == "key" {
			hash = hashOf(fields[1])
			modulus = bytesOf(fields[2])
			exponent, _ = strconv.Atoi(fields[3])
			continue
		}
		group := strings.SplitN(fields[0], ":", 2)[0]
		label := group
		if wantedExponent != 65537 {
			label = fmt.Sprintf("%s_e%d", group, wantedExponent)
		}
		if exponent != wantedExponent || fields[3] != "valid" || seen[label] {
			continue
		}
		seen[label] = true
		key := &rsa.PublicKey{N: new(big.Int).SetBytes(modulus), E: exponent}
		samples = append(samples, sample{label, pss, hash, key, modulus, digestOf(hash, bytesOf(fields[1])), bytesOf(fields[2])})
	}
	return samples
}

func verifies(s sample, key *rsa.PublicKey) bool {
	if s.pss {
		return rsa.VerifyPSS(key, s.hash, s.digest, s.signature, &rsa.PSSOptions{SaltLength: rsa.PSSSaltLengthEqualsHash}) == nil
	}
	return rsa.VerifyPKCS1v15(key, s.hash, s.digest, s.signature) == nil
}

func perOp(d time.Duration, n int) string {
	return fmt.Sprintf("%.1f", float64(d.Nanoseconds())/float64(n)/1000)
}

func main() {
	dir := os.Args[1]
	base, _ := strconv.Atoi(os.Args[2])
	rounds, _ := strconv.Atoi(os.Args[3])
	samples := firstValidPerGroup(dir+"/wycheproof_rsa_pkcs1v15.txt", false, 65537)
	samples = append(samples, firstValidPerGroup(dir+"/wycheproof_rsa_pss.txt", true, 65537)...)
	samples = append(samples, firstValidPerGroup(dir+"/wycheproof_rsa_pkcs1v15.txt", false, 3)...)
	for _, s := range samples {
		bits := s.key.N.BitLen()
		scale := (bits + 1023) / 1024
		n := base*4/(scale*scale) + 1
		best, bestFresh := time.Duration(0), time.Duration(0)
		ok := 0
		for round := 0; round < rounds; round++ {
			started := time.Now()
			for i := 0; i < n; i++ {
				if verifies(s, s.key) {
					ok++
				}
			}
			if took := time.Since(started); best == 0 || took < best {
				best = took
			}
			started = time.Now()
			for i := 0; i < n; i++ {
				fresh := &rsa.PublicKey{N: new(big.Int).SetBytes(s.modulus), E: s.key.E}
				if verifies(s, fresh) {
					ok++
				}
			}
			if took := time.Since(started); bestFresh == 0 || took < bestFresh {
				bestFresh = took
			}
		}
		fmt.Printf("%s bits %d e %d us %s fresh_key_us %s ok %d/%d\n", s.group, bits, s.key.E, perOp(best, n), perOp(bestFresh, n), ok, 2*n*rounds)
	}
}

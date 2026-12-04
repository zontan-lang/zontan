package main

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"fmt"
	"os"
	"time"

	"golang.org/x/crypto/chacha20poly1305"
)

const targetBytes = 268435456

var sizes = []int{1024, 65536, 16777216}
var aad = []byte("bench")
var key = []byte("a key of thirty-two bytes, fixed")

func fail(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}

func newAead(algorithm string) (seal func([]byte) []byte, open func([]byte) ([]byte, error)) {
	if algorithm == "aes" {
		block, err := aes.NewCipher(key)
		if err != nil {
			fail(err)
		}
		gcm, err := cipher.NewGCMWithRandomNonce(block)
		if err != nil {
			fail(err)
		}
		return func(plain []byte) []byte { return gcm.Seal(nil, nil, plain, aad) },
			func(sealed []byte) ([]byte, error) { return gcm.Open(nil, nil, sealed, aad) }
	}
	chacha, err := chacha20poly1305.New(key)
	if err != nil {
		fail(err)
	}
	nonceSize := chacha.NonceSize()
	return func(plain []byte) []byte {
			nonce := make([]byte, nonceSize, nonceSize+len(plain)+chacha.Overhead())
			if _, err := rand.Read(nonce); err != nil {
				fail(err)
			}
			return chacha.Seal(nonce, nonce, plain, aad)
		}, func(sealed []byte) ([]byte, error) {
			if len(sealed) < nonceSize {
				return nil, fmt.Errorf("short")
			}
			return chacha.Open(nil, sealed[:nonceSize], sealed[nonceSize:], aad)
		}
}

func main() {
	if len(os.Args) < 4 || (os.Args[1] != "aes" && os.Args[1] != "chacha") {
		fmt.Fprintln(os.Stderr, "usage: aead <aes|chacha> bench <file> | seal <in> <out> | open <in> <out>")
		os.Exit(1)
	}
	algorithm := os.Args[1]
	data, err := os.ReadFile(os.Args[3])
	if err != nil {
		fail(err)
	}
	seal, open := newAead(algorithm)
	switch os.Args[2] {
	case "bench":
		for _, size := range sizes {
			plain := data[:size]
			calls := targetBytes / size
			sealedOnce := seal(plain)
			check := 0
			started := time.Now()
			for i := 0; i < calls; i++ {
				check = (check + int(seal(plain)[size])) & 255
			}
			sealNs := time.Since(started).Nanoseconds() / int64(calls)
			started = time.Now()
			for i := 0; i < calls; i++ {
				opened, err := open(sealedOnce)
				if err != nil {
					fail(err)
				}
				check = (check + int(opened[size-1])) & 255
			}
			openNs := time.Since(started).Nanoseconds() / int64(calls)
			fmt.Printf("%s %d seal %d ns open %d ns (check %d)\n", algorithm, size, sealNs, openNs, check)
		}
	case "seal":
		if err := os.WriteFile(os.Args[4], seal(data), 0o644); err != nil {
			fail(err)
		}
	case "open":
		plain, err := open(data)
		if err != nil {
			fail(err)
		}
		if err := os.WriteFile(os.Args[4], plain, 0o644); err != nil {
			fail(err)
		}
	}
}

package main

import (
	"crypto/md5"
	"crypto/sha1"
	"crypto/sha256"
	"crypto/sha512"
	"encoding/hex"
	"fmt"
	"hash"
	"io"
	"os"
	"time"
)

const smallCalls = 1_000_000

func newHash(name string) hash.Hash {
	switch name {
	case "md5":
		return md5.New()
	case "sha1":
		return sha1.New()
	case "sha256":
		return sha256.New()
	case "sha384":
		return sha512.New384()
	case "sha512":
		return sha512.New()
	}
	return nil
}

func digestOf(name string, data []byte) []byte {
	h := newHash(name)
	h.Write(data)
	return h.Sum(nil)
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}

func main() {
	args := os.Args[1:]
	if len(args) < 2 || len(args) > 3 || (len(args) == 3 && args[2] != "--stream") || newHash(args[0]) == nil {
		fmt.Fprintln(os.Stderr, "usage: hash <md5|sha1|sha256|sha384|sha512> <file> [--stream]")
		os.Exit(1)
	}
	name := args[0]
	started := time.Now()
	var digest []byte
	if len(args) == 3 {
		file, err := os.Open(args[1])
		if err != nil {
			fail(err)
		}
		h := newHash(name)
		if _, err := io.Copy(h, file); err != nil {
			fail(err)
		}
		file.Close()
		digest = h.Sum(nil)
	} else {
		data, err := os.ReadFile(args[1])
		if err != nil {
			fail(err)
		}
		hashing := time.Now()
		digest = digestOf(name, data)
		fmt.Printf("%s %d ms\n", name, time.Since(hashing).Milliseconds())
	}
	fmt.Printf("%s with reading %d ms %s\n", name, time.Since(started).Milliseconds(), hex.EncodeToString(digest))
	message := append(digestOf(name, nil)[:8:8], []byte("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRST")...)
	small := time.Now()
	check := 0
	for i := 0; i < smallCalls; i++ {
		check = (check + int(digestOf(name, message)[0])) & 255
	}
	fmt.Printf("%s of %d bytes %d ns per call (check %d)\n", name, len(message), time.Since(small).Nanoseconds()/smallCalls, check)
}

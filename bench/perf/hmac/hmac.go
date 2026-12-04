package main

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"os"
	"time"
)

const smallCalls = 1_000_000

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: hmac <file>")
		os.Exit(1)
	}
	data, err := os.ReadFile(os.Args[1])
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	key := []byte("a key of thirty-two bytes, fixed")
	compute := func(message []byte) []byte {
		mac := hmac.New(sha256.New, key)
		mac.Write(message)
		return mac.Sum(nil)
	}
	started := time.Now()
	whole := compute(data)
	fmt.Printf("hmac_sha256 of %d bytes %d ms %s\n", len(data), time.Since(started).Milliseconds(), hex.EncodeToString(whole))
	message := data[:64]
	small := time.Now()
	check := 0
	for i := 0; i < smallCalls; i++ {
		check = (check + int(compute(message)[0])) & 255
	}
	fmt.Printf("hmac_sha256 of 64 bytes %d ns per call (check %d)\n", time.Since(small).Nanoseconds()/smallCalls, check)
}

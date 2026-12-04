package main

import (
	"bytes"
	"encoding/base64"
	"encoding/hex"
	"fmt"
	"os"
	"time"
)

func report(name string, started time.Time) {
	fmt.Printf("%s %d ms\n", name, time.Since(started).Milliseconds())
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: encode <file>")
		os.Exit(1)
	}
	data, err := os.ReadFile(os.Args[1])
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	started := time.Now()
	hexText := hex.EncodeToString(data)
	report("hex", started)
	started = time.Now()
	fromHex, err := hex.DecodeString(hexText)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	report("from_hex", started)
	started = time.Now()
	base64Text := base64.StdEncoding.EncodeToString(data)
	report("base64", started)
	started = time.Now()
	fromBase64, err := base64.StdEncoding.DecodeString(base64Text)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	report("from_base64", started)
	same := bytes.Equal(fromHex, data) && bytes.Equal(fromBase64, data)
	fmt.Printf("checked %d bytes: hex %d base64 %d round trips %t\n", len(data), len(hexText), len(base64Text), same)
}

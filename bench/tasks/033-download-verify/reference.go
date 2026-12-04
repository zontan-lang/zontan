package main

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
)

func download(url string) ([]byte, int, error) {
	response, err := http.Get(url)
	if err != nil {
		return nil, 0, err
	}
	defer response.Body.Close()
	body, err := io.ReadAll(response.Body)
	return body, response.StatusCode, err
}

func outcome(url, wanted, dir string) (string, bool) {
	name := url[strings.LastIndex(url, "/")+1:]
	body, status, err := download(url)
	if err != nil {
		return fmt.Sprintf("failed %s: %v", name, err), false
	}
	if status != 200 {
		return fmt.Sprintf("failed %s: status %d", name, status), false
	}
	digest := sha256.Sum256(body)
	if hex.EncodeToString(digest[:]) != strings.ToLower(wanted) {
		return "mismatch " + name, false
	}
	if err := os.WriteFile(filepath.Join(dir, name), body, 0o644); err != nil {
		return fmt.Sprintf("failed %s: %v", name, err), false
	}
	return fmt.Sprintf("ok %s %d", name, len(body)), true
}

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: getfiles <list> <dir>")
		os.Exit(2)
	}
	text, err := os.ReadFile(os.Args[1])
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}
	allOK := true
	for _, line := range strings.Split(string(text), "\n") {
		fields := strings.Fields(line)
		if len(fields) != 2 {
			continue
		}
		result, good := outcome(fields[0], fields[1], os.Args[2])
		fmt.Println(result)
		allOK = allOK && good
	}
	if !allOK {
		os.Exit(1)
	}
}

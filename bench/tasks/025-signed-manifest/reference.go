package main

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

const usage = "usage: manifest build <dir> | manifest check <dir> <manifest_file>"
const signaturePrefix = "signature: "

func fileDigest(path string) (string, error) {
	file, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer file.Close()
	digest := sha256.New()
	if _, err := io.Copy(digest, file); err != nil {
		return "", err
	}
	return hex.EncodeToString(digest.Sum(nil)), nil
}

func listFiles(root string) ([]string, error) {
	var found []string
	err := filepath.WalkDir(root, func(path string, entry fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if entry.Type().IsRegular() {
			relative, err := filepath.Rel(root, path)
			if err != nil {
				return err
			}
			found = append(found, filepath.ToSlash(relative))
		}
		return nil
	})
	sort.Strings(found)
	return found, err
}

func sign(key []byte, lines []string) []byte {
	mac := hmac.New(sha256.New, key)
	for _, line := range lines {
		mac.Write([]byte(line + "\n"))
	}
	return mac.Sum(nil)
}

func build(root string, key []byte) (int, error) {
	paths, err := listFiles(root)
	if err != nil {
		return 2, err
	}
	var lines []string
	for _, path := range paths {
		digest, err := fileDigest(filepath.Join(root, filepath.FromSlash(path)))
		if err != nil {
			return 2, err
		}
		lines = append(lines, digest+"  "+path)
	}
	for _, line := range lines {
		fmt.Println(line)
	}
	fmt.Println(signaturePrefix + base64.StdEncoding.EncodeToString(sign(key, lines)))
	return 0, nil
}

func decodeSignature(text string) ([]byte, bool) {
	text = strings.TrimRight(text, "=")
	decoded, err := base64.RawStdEncoding.DecodeString(text)
	return decoded, err == nil
}

func check(root, manifestPath string, key []byte) (int, error) {
	data, err := os.ReadFile(manifestPath)
	if err != nil {
		return 2, err
	}
	lines := strings.Split(strings.TrimSuffix(string(data), "\n"), "\n")
	last := lines[len(lines)-1]
	if !strings.HasPrefix(last, signaturePrefix) {
		fmt.Fprintln(os.Stderr, "bad signature")
		return 2, nil
	}
	claimed, valid := decodeSignature(strings.TrimPrefix(last, signaturePrefix))
	entries := lines[:len(lines)-1]
	if !valid || !hmac.Equal(claimed, sign(key, entries)) {
		fmt.Fprintln(os.Stderr, "bad signature")
		return 2, nil
	}
	listed := map[string]bool{}
	good, problems := 0, 0
	for _, line := range entries {
		digest, path, _ := strings.Cut(line, "  ")
		listed[path] = true
		actual, err := fileDigest(filepath.Join(root, filepath.FromSlash(path)))
		switch {
		case err != nil:
			fmt.Println("MISSING " + path)
			problems++
		case actual == digest:
			fmt.Println("OK " + path)
			good++
		default:
			fmt.Println("CHANGED " + path)
			problems++
		}
	}
	paths, err := listFiles(root)
	if err != nil {
		return 2, err
	}
	for _, path := range paths {
		if !listed[path] {
			fmt.Println("NEW " + path)
			problems++
		}
	}
	fmt.Printf("%d ok, %d problems\n", good, problems)
	if problems > 0 {
		return 1, nil
	}
	return 0, nil
}

func main() {
	args := os.Args[1:]
	key := []byte(os.Getenv("MANIFEST_KEY"))
	isBuild := len(args) == 2 && args[0] == "build"
	isCheck := len(args) == 3 && args[0] == "check"
	if !isBuild && !isCheck {
		fmt.Fprintln(os.Stderr, usage)
		os.Exit(2)
	}
	if len(key) == 0 {
		fmt.Fprintln(os.Stderr, usage+" (MANIFEST_KEY is not set)")
		os.Exit(2)
	}
	if info, err := os.Stat(args[1]); err != nil || !info.IsDir() {
		fmt.Fprintf(os.Stderr, "error: %s is not a directory\n", args[1])
		os.Exit(2)
	}
	var code int
	var err error
	if isBuild {
		code, err = build(args[1], key)
	} else {
		code, err = check(args[1], args[2], key)
	}
	if err != nil {
		fmt.Fprintf(os.Stderr, "error: %v\n", err)
	}
	os.Exit(code)
}
